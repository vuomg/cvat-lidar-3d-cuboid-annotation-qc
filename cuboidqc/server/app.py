#!/usr/bin/env python3
"""Server QC local cho extension CVAT (chi thu vien chuan + numpy).

Server KHONG can dang nhap CVAT: extension doc nhan / point cloud tu CVAT bang phien dang nhap cua nguoi dung,
gui sang day de tinh, roi tu ghi ket qua nguoc vao CVAT. Server chi tinh toan.

  python -m cuboidqc.server.app --profile profile.json [--config config.json] [--meta demo_data/meta.json] [--port 1836] [--token ...]

API (tat ca tru /health can header X-QC-Token; /rules: luat dang ap dung, chi doc):
  GET  /health                      -> {ok, version, auth, coords, ...}
  GET  /frames?job=KEY              -> {have: {"<idx>": so_byte_pcd}}      (frame da co trong cache)
  PUT  /frames/<idx>?job=KEY        body = file .pcd goc                    (nap point cloud)
  POST /qc                          body = JSON {job, annotations, labels, frame_names, apply, apply_policy}
         -> {summary, items, plan, stats, warnings, can_write, missing_frames}
"""
import argparse
import hmac
import json
import os
import re
import secrets
import sys
import threading
from collections import Counter, OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from cuboidqc.cvat import adapter as ca
from cuboidqc.cvat import runner as cq
from cuboidqc import paths
from cuboidqc.core import guideline, pcdio as pcdio
from cuboidqc.core import qc as qcrules
from cuboidqc.core import rules as rulemod

VERSION = "0.1"
MAX_BODY = 96 * 1024 * 1024
REQUIRED_LABEL = "QC_SUGGESTION"
LABEL_ATTRS = ("qc_issue", "qc_note")
SUGGEST_ATTRS = ("issue", "target", "note")


class FrameCache:
    """Cache point cloud theo (job, frame), gioi han tong byte, bo cai cu nhat truoc (LRU)."""

    def __init__(self, max_bytes):
        self.max_bytes = max_bytes
        self.size = 0
        self.data = OrderedDict()          # (job, idx) -> (raw_nbytes, pts)
        self.lock = threading.Lock()

    def put(self, job, idx, raw_nbytes, pts):
        with self.lock:
            key = (job, idx)
            if key in self.data:
                self.size -= self.data.pop(key)[1].nbytes
            self.data[key] = (raw_nbytes, pts)
            self.size += pts.nbytes
            while self.size > self.max_bytes and len(self.data) > 1:
                _, (_, old) = self.data.popitem(last=False)
                self.size -= old.nbytes

    def get(self, job, idx):
        with self.lock:
            e = self.data.get((job, idx))
            if e is None:
                return None
            self.data.move_to_end((job, idx))
            return e[1]

    def status(self, job):
        with self.lock:
            return {str(i): e[0] for (j, i), e in self.data.items() if j == job}


class QcService:
    def __init__(self, profile, meta=None, coords="ego", frame_dt=0.5, cache_bytes=1 << 30, rules_file=None, preset=None):
        self.profile = profile if isinstance(profile, dict) else (_load_json(profile) if profile else {})
        self.profile_name = self.config_name = ""          # chi de hien thi (main dat)
        self.presets = rulemod.load_presets()
        self.preset_id = ""
        self.preset_disabled = []
        self.preset_frame = None
        self.frame_info = {}
        # bo luat dat ten (profile + config di cung nhau); da luu o rules_file thi uu tien lua chon cuoc truoc
        self.ruleset = rulemod.RuleSet(rules_file, autoload=False)
        saved = self.ruleset.peek()
        keep = saved.get("preset") if saved.get("preset") in self.presets else None
        pid = preset or (keep if not profile else None) or (rulemod.DEFAULT_PRESET if not profile else None)
        if pid:
            self._apply_preset(pid)
        self.ruleset.rebase_silent(self.preset_id, self.preset_disabled, self.preset_frame)    # mac dinh = trang thai sau khi ap bo luat
        self.ruleset.load_overrides(saved if saved.get("preset", "") == self.preset_id else {})
        self.meta = {f["name"]: f for f in meta["frames"]} if meta else {}
        self.coords = coords
        self.frame_dt = frame_dt
        self.cache = FrameCache(cache_bytes)

    def _apply_preset(self, pid):
        """Nap profile + config cua bo luat `pid` (config day du, ghi de moi tham so)."""
        if pid not in self.presets:
            raise ValueError("Bộ luật không tồn tại: %s" % pid)
        p = self.presets[pid]
        if p.get("config"):
            qcrules.apply_config(str(paths.CONFIGS / p["config"]))
        for key, value in rulemod.validate(p.get("values") or {}, [])[0].items():      # nguong rieng cua bo luat, tren config dung chung
            setattr(qcrules, key, value)
        self.profile = _load_json(str(paths.CONFIGS / p["profile"]))
        self.profile_name, self.config_name, self.preset_id = p["profile"], p.get("config", ""), pid
        self.preset_disabled = [c for c in p.get("disabled", []) if c in rulemod.CHECKS]
        self.preset_frame = {k: p["frame"][k] for k in rulemod.DEFAULT_FRAME if k in (p.get("frame") or {})} or None
        self.frame_info = {k: v for k, v in (p.get("frame") or {}).items() if k not in rulemod.DEFAULT_FRAME}   # mo ta: ten, goc, truc, ghi chu

    def convention(self):
        """Quy uoc cuboid CVAT kem chieu cua mui xe trong he cam bien (theo thiet lap "He toa do")."""
        return dict(ca.CONVENTION, frame_front_deg=rulemod.FRONT_ANGLE[self.ruleset.frame["front_axis"]])

    def select_preset(self, pid):
        with self.ruleset.lock:
            self._apply_preset(pid)
            self.ruleset.rebase(pid, self.preset_disabled, self.preset_frame)

    # ---- khung thoi gian / ego pose
    def build_frames(self, names):
        frames = []
        for i, name in enumerate(names):
            m = self.meta.get(name)
            if m:
                frames.append({"sample_token": m["sample_token"], "timestamp": m["timestamp"],
                               "ego_translation": m["ego_translation"], "ego_rotation": m["ego_rotation"]})
                continue
            f = {"sample_token": "frame%d" % i, "timestamp": int(i * self.frame_dt * 1e6)}
            if self.coords == "global":                      # nhan da o toa do global: ego = phep dong nhat
                f.update(ego_translation=[0.0, 0.0, 0.0], ego_rotation=[1.0, 0.0, 0.0, 0.0])
            frames.append(f)
        return frames

    @staticmethod
    def needed_frames(annotations):
        used = set()
        for s in annotations.get("shapes", []):
            if s.get("type") == "cuboid" and not s.get("outside"):
                used.add(s["frame"])
        for t in annotations.get("tracks", []):
            for s in t.get("shapes", []):
                if s.get("type") == "cuboid" and not s.get("outside"):
                    used.add(s["frame"])
        return sorted(used)

    @staticmethod
    def schema_problems(labels):
        """Cac label / attribute can co de GHI ket qua vao CVAT."""
        by_name = {l["name"]: l for l in labels}
        problems = []
        if REQUIRED_LABEL not in by_name:
            problems.append("Thiếu label %s (cần cho cuboid gợi ý)" % REQUIRED_LABEL)
        else:
            have = {a["name"] for a in by_name[REQUIRED_LABEL].get("attributes", [])}
            miss = [a for a in SUGGEST_ATTRS if a not in have]
            if miss:
                problems.append("Label %s thiếu thuộc tính: %s" % (REQUIRED_LABEL, ", ".join(miss)))
        groups = {}                                   # gom label cung thieu mot bo thuoc tinh thanh MOT thong bao
        for name, l in by_name.items():
            if name == REQUIRED_LABEL:
                continue
            have = {a["name"] for a in l.get("attributes", [])}
            miss = tuple(a for a in LABEL_ATTRS if a not in have)
            if miss:
                groups.setdefault(miss, []).append(name)
        for miss, names in groups.items():
            problems.append("Thiếu thuộc tính %s ở %d label: %s" % (", ".join(miss), len(names), ", ".join(names)))
        if problems:
            problems.append("Chưa ghi cờ vào job được (nút Ghi bị khóa) cho đến khi bổ sung label/thuộc tính trên; xem kết quả trong panel vẫn dùng được.")
        return problems

    # ---- chay QC
    def run(self, req):
        with self.ruleset.lock:                                    # luat (bien toan cuc cua qc) khong doi giua chung
            qcrules.GROUND_Z = self.ruleset.frame["ground_z"]      # do cao mat dat cua he toa do dang chon
            res = self._run(req)
        res["rules_id"] = self.ruleset.rules_id()
        res["preset"] = self.preset_id
        res["rules_modified"] = self.ruleset.modified
        return res

    def _run(self, req):
        job = str(req["job"])
        annotations = req["annotations"]
        labels = req["labels"]
        names = req.get("frame_names") or []
        policy = req.get("apply_policy", "conservative")
        if policy not in ("conservative", "all"):
            raise ValueError("apply_policy khong hop le: %r" % policy)

        needed = self.needed_frames(annotations)
        missing = [i for i in needed if self.cache.get(job, i) is None]
        if missing and not req.get("allow_missing"):
            return {"missing_frames": missing}

        label_ids = {l["name"]: l["id"] for l in labels}
        attr_ids = {(l["name"], a["name"]): a["id"] for l in labels for a in l.get("attributes", [])}
        id2label = {v: k for k, v in label_ids.items()}
        frames = self.build_frames(names)
        result = cq.analyze_job(annotations, id2label, frames, lambda i: self.cache.get(job, i), self.profile,
                                convention=self.convention())
        flagged = cq.summarize(result)
        apply = bool(req.get("apply"))
        plan = cq.plan_writeback(annotations, result, label_ids, attr_ids, apply=apply, apply_policy=policy,
                                 note_tag=" [luat %s:%s%s]" % (self.preset_id or "tuy-chinh", self.ruleset.rules_id(), "*" if self.ruleset.modified else ""))

        refs, sugg = result["job"]["refs"], result["sugg"]
        anns_by_tok = {a["token"]: a for a in result["job"]["anns"]}
        items = []
        for token, info in flagged.items():
            ref = refs[token]
            t = anns_by_tok[token]["translation"]          # toa do trong he cua point cloud (ego): giup dinh vi box
            fxs = [sugg[(token, i)] for i in info["issues"] if (token, i) in sugg]
            fx = next((f for f in fxs if f.get("box")), fxs[0] if fxs else None)
            item = {"token": token, "kind": ref["kind"], "track_id": ref["track_id"], "shape_id": ref["shape_id"],
                    "frame": ref["frame"], "label": ref["label"], "severity": info["severity"],
                    "issues": info["issues"], "notes": info["notes"], "fix": None,
                    "pos": [round(t[0], 1), round(t[1], 1), round(t[2], 1)],
                    "dist": round((t[0] ** 2 + t[1] ** 2) ** 0.5, 1)}
            if fx:
                item["fix"] = {"kind": fx["kind"], "text": fx["text"], "has_box": bool(fx.get("box")),
                               "auto": bool(fx.get("box")) and cq._fix_allowed(policy, fx, info)}
            items.append(item)
        items.sort(key=lambda it: (cq.SEV_ORDER[it["severity"]], it["frame"], it["token"]))

        warnings = []
        if result["job"]["anns_global"] is None:
            warnings.append("Không có ego pose cho các frame (--meta / --coords global): bỏ qua HEADING_REVERSED và IMPLAUSIBLE_MOTION")
        no_pts = [i for i in needed if self.cache.get(job, i) is None]
        if no_pts:
            warnings.append("Thiếu point cloud của %d frame: bỏ qua BOX_OFFSET / LOW_LIDAR_PTS ở đó" % len(no_pts))
        gs = result.get("ground_stats")
        total = (gs["checked"] + gs["skipped"]) if gs else 0
        if gs and total and gs["skipped"] / total > 0.5 and "BOX_GROUND" not in qcrules.DISABLED_CHECKS:
            warnings.append("Kiểm đáy box chạm đất bỏ qua %d/%d box (thiếu điểm mặt đất quanh box quanh z=%.2f m): kiểm tra "
                            "\"Độ cao mặt đất\" trong Hệ tọa độ" % (gs["skipped"], total, qcrules.GROUND_Z))
        if gs and gs.get("auto_z") and "BOX_GROUND" not in qcrules.DISABLED_CHECKS:
            zs = sorted(gs["auto_z"])
            zmed = zs[len(zs) // 2]
            if abs(zmed - qcrules.GROUND_Z) > 0.5:
                warnings.append("Mặt đất ước lượng từ điểm LiDAR ở z≈%.2f m, khác thiết lập %.2f m (hệ tọa độ): đang dùng giá trị ước lượng. "
                                "Nếu dữ liệu luôn như vậy, sửa \"Độ cao mặt đất\" trong Hệ tọa độ." % (zmed, qcrules.GROUND_Z))
        problems = self.schema_problems(labels)
        warnings += problems
        return {
            "summary": {"cuboids": len(result["job"]["anns"]), "flagged": len(items),
                        "by_issue": dict(Counter(i for it in items for i in it["issues"])),
                        "by_severity": dict(Counter(it["severity"] for it in items))},
            "items": items, "plan": plan, "stats": plan["stats"], "warnings": warnings,
            "can_write": not problems, "missing_frames": [],
        }


def describe_rules(service, profile_name="", config_name=""):
    """Luat dang ap dung cua server: nguon kich thuoc, tung checker + nguong, khoang kich thuoc tung class (chi doc)."""
    q = qcrules
    has_pose = bool(service.meta)
    src = q.SIZE_SOURCE
    pct = lambda v: "%g%%" % (v * 100)
    checks = [
        ("LOW_LIDAR_PTS", "Ít điểm LiDAR", True, "Dưới %s số điểm kỳ vọng của class ở khoảng cách đó (hoặc dưới MIN_PTS)" % pct(q.LOW_FRAC),
         {"LOW_FRAC": q.LOW_FRAC, "MIN_PTS": q.MIN_PTS}),
        ("BAD_SIZE", "Kích thước bất thường", True,
         "Ngoài khoảng kích thước của class (%s)" % ("bảng guideline 4.3 ± sai số" if src == "guideline" else "thống kê dữ liệu"),
         {"SIZE_SOURCE": src, "SIZE_TOL": guideline.SIZE_TOL}),
        ("OVERLAP", "Hai box chồng nhau", True, "IoU ≥ %g: cảnh báo, ≥ %g: lỗi" % (q.OVERLAP_WARN_IOU, q.OVERLAP_ERR_IOU),
         {"OVERLAP_WARN_IOU": q.OVERLAP_WARN_IOU, "OVERLAP_ERR_IOU": q.OVERLAP_ERR_IOU, "RIDER_INSIDE_BOX": q.RIDER_INSIDE_BOX}),
        ("BOX_OFFSET", "Box lệch khỏi điểm", True, "Dịch box ≥ %g m thì khớp điểm hơn: cảnh báo; ≥ %g m: lỗi" % (q.FIT_MIN_SHIFT, q.FIT_ERR_SHIFT),
         {"FIT_MIN_SHIFT": q.FIT_MIN_SHIFT, "FIT_ERR_SHIFT": q.FIT_ERR_SHIFT}),
        ("HEADING_REVERSED", "Hướng bị ngược", has_pose, "Lệch ≥ %d° so với hướng chạy, khi xe chạy ≥ %g m/s" % (q.HEADING_FLIP_DEG, q.MIN_SPEED),
         {"HEADING_FLIP_DEG": q.HEADING_FLIP_DEG, "MIN_SPEED": q.MIN_SPEED}),
        ("TRACK_SIZE_DRIFT", "Kích thước đổi trong track", True,
         "Lệch > %s so với keyframe dày điểm nhất: cảnh báo; > %s: lỗi" % (pct(q.TRACK_SIZE_TOL), pct(q.TRACK_SIZE_ERR)),
         {"TRACK_SIZE_TOL": q.TRACK_SIZE_TOL, "TRACK_SIZE_ERR": q.TRACK_SIZE_ERR}),
        ("YAW_JUMP", "Hướng nhảy đột ngột", True, "≥ %d° giữa hai keyframe: cảnh báo; ≥ %d°: lỗi" % (q.YAW_JUMP_DEG, q.YAW_JUMP_ERR_DEG),
         {"YAW_JUMP_DEG": q.YAW_JUMP_DEG, "YAW_JUMP_ERR_DEG": q.YAW_JUMP_ERR_DEG}),
        ("IMPLAUSIBLE_MOTION", "Chuyển động vô lý", has_pose, "Vận tốc suy ra vượt giới hạn của class",
         {"SPEED_LIMIT": q.SPEED_LIMIT}),
        ("LONG_OCCLUSION", "Che quá lâu", True, "Che liên tiếp > %d keyframe mà vẫn giữ cùng ID" % q.MAX_OCCLUDED_FRAMES,
         {"MAX_OCCLUDED_FRAMES": q.MAX_OCCLUDED_FRAMES}),
        ("BOX_GROUND", "Đáy box không chạm đất", True,
         "Đáy box cao / thấp hơn mặt đất cục bộ quá %g m (cảnh báo) hoặc %g m (lỗi); mặt đất ước lượng từ điểm LiDAR quanh box" % (q.GROUND_TOL_M, q.GROUND_ERR_M),
         {"GROUND_AUTO": q.GROUND_AUTO, "GROUND_TOL_M": q.GROUND_TOL_M, "GROUND_ERR_M": q.GROUND_ERR_M, "GROUND_Z": q.GROUND_Z}),
        ("OUT_OF_SCOPE", "Ngoài phạm vi gán nhãn", True, "Box xa hơn phạm vi của class (+%g m)" % q.SCOPE_MARGIN_M,
         {"SCOPE_M": guideline.SCOPE_M, "SCOPE_MARGIN_M": q.SCOPE_MARGIN_M}),
    ]
    return {
        "profile": profile_name, "config": config_name, "size_source": src, "rider_inside_box": q.RIDER_INSIDE_BOX,
        "has_ego_pose": has_pose, "coords": service.coords, "profile_meta": service.profile.get("meta", {}),
        "rules_id": service.ruleset.rules_id(), "modified": service.ruleset.modified,
        "frame": dict(service.frame_info, **service.ruleset.frame, defaults=service.ruleset.frame_defaults,
                      options=list(rulemod.FRONT_ANGLE), ground_range=list(rulemod.GROUND_Z_RANGE)),
        "preset": service.preset_id,
        "presets": [{"id": p["id"], "name": p["name"], "desc": p.get("desc", "")} for p in service.presets.values()],
        "values": rulemod.current_values(), "disabled": sorted(service.ruleset.disabled), "editable": service.ruleset.spec(),
        "guideline_file": "configs/guideline.json", "guideline_hash": guideline.GUIDELINE_HASH,
        "scope_m": guideline.SCOPE_M, "size_tol": guideline.SIZE_TOL,
        "checks": [{"id": i, "name": n, "enabled": e, "rule": r, "params": pr, "source": rulemod.CHECK_SOURCE[i],
                    "source_label": rulemod.SOURCE_LABEL[rulemod.CHECK_SOURCE[i]]} for i, n, e, r, pr in checks],
        "default_disabled": sorted(service.ruleset.default_disabled),
        "size_ranges": {c: v.get("dims") for c, v in sorted(service.profile.get("size_ranges", {}).items())},
    }


CLIENT_ID = "cuboid-qc-extension"        # header X-QC-Client cua extension (che do --no-auth)
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def _host_name(host):
    """'127.0.0.1:1836' -> '127.0.0.1'; '[::1]:1836' -> '[::1]'."""
    return host[:host.index("]") + 1] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0] if ":" in host else host


def local_client_ok(headers):
    """Che do khong token: chi nhan yeu cau co header rieng cua extension, gui toi dung dia chi loopback,
    va khong den tu trang web (Origin http/https). Chan trang web la + DNS rebinding; KHONG chan chuong trinh khac tren may."""
    if headers.get("X-QC-Client") != CLIENT_ID:           # header la => trinh duyet bat buoc preflight, trang web khong qua duoc
        return False
    if _host_name(headers.get("Host") or "") not in LOCAL_HOSTS:                           # chong DNS rebinding (ten mien doc hai tro ve 127.0.0.1)
        return False
    origin = headers.get("Origin")
    return origin is None or origin.startswith(("chrome-extension://", "moz-extension://"))


def make_handler(service, token, allow_origins, quiet=False, no_auth=False):
    class Handler(BaseHTTPRequestHandler):
        server_version = "cuboid-qc/" + VERSION

        def log_message(self, fmt, *args):
            if not quiet:
                sys.stderr.write("[qc] %s\n" % (fmt % args))

        # ---- tien ich
        def _cors(self):
            origin = self.headers.get("Origin")
            if origin and origin in allow_origins:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-QC-Token, X-QC-Client")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
                self.send_header("Vary", "Origin")

        def _send(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self):
            if no_auth:
                return local_client_ok(self.headers)
            given = self.headers.get("X-QC-Token", "")
            return bool(token) and hmac.compare_digest(given.encode(), token.encode())

        def _read_body(self):
            """Doc het than yeu cau TRUOC khi tra loi. Neu tra loi loi (401/404/400) khi con du lieu chua doc roi dong
            ket noi thi TCP co the gui RST va ben goi nhan loi mang thay vi ma loi (that su xay ra voi frame lon)."""
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                self.close_connection = True
                return None
            return self.rfile.read(n) if n else b""

        def _guard(self, fn):
            try:
                if not self._authorized():
                    return self._send(401, {"error": "Token không hợp lệ (header X-QC-Token)"})
                return fn()
            except (ValueError, KeyError, TypeError, NotImplementedError) as e:
                return self._send(400, {"error": "%s: %s" % (type(e).__name__, e)})
            except Exception as e:                                   # noqa: BLE001 - tra loi thay vi dong ket noi
                return self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})

        # ---- route
        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/health":
                return self._send(200, {"ok": True, "version": VERSION, "auth": not no_auth, "coords": service.coords,
                                        "meta_frames": len(service.meta), "classes": sorted(service.profile["size_ranges"])})
            if url.path == "/rules":
                return self._guard(lambda: self._send(200, describe_rules(service, service.profile_name, service.config_name)))
            if url.path == "/frames":
                job = parse_qs(url.query).get("job", [""])[0]
                return self._guard(lambda: self._send(200, {"have": service.cache.status(job)}))
            self._send(404, {"error": "Không có đường dẫn %s" % url.path})

        def do_PUT(self):
            url = urlparse(self.path)
            raw = self._read_body()
            if raw is None:
                return self._send(413, {"error": "Body qua lon (toi da %d byte)" % MAX_BODY})
            if url.path == "/rules":
                def put_rules():
                    req = json.loads(raw.decode("utf-8"))
                    try:
                        if req.get("preset") is not None:
                            service.select_preset(req["preset"])
                        elif req.get("reset"):
                            service.ruleset.reset()
                        else:
                            service.ruleset.set(req.get("values", {}), req.get("disabled", []), frame=req.get("frame"))
                    except ValueError as e:                      # loi nhap lieu: tra thong bao gon cho nguoi dung
                        return self._send(400, {"error": str(e)})
                    self._send(200, describe_rules(service, service.profile_name, service.config_name))
                return self._guard(put_rules)
            m = re.fullmatch(r"/frames/(\d+)", url.path)
            if not m:
                return self._send(404, {"error": "Không có đường dẫn %s" % url.path})

            def put():
                job = parse_qs(url.query).get("job", [""])[0]
                if not job or len(job) > 200:
                    raise ValueError("Thiếu / sai tham số job")
                pts = pcdio.parse_pcd(raw)
                service.cache.put(job, int(m.group(1)), len(raw), pts)
                self._send(200, {"ok": True, "points": int(len(pts))})
            self._guard(put)

        def do_POST(self):
            raw = self._read_body()
            if raw is None:
                return self._send(413, {"error": "Body qua lon (toi da %d byte)" % MAX_BODY})
            if urlparse(self.path).path != "/qc":
                return self._send(404, {"error": "Không có đường dẫn %s" % self.path})

            def qc():
                req = json.loads(raw.decode("utf-8"))
                self._send(200, service.run(req))
            self._guard(qc)

    return Handler


def serve(service, token, host="127.0.0.1", port=1836, allow_origins=(), quiet=False, no_auth=False):
    return ThreadingHTTPServer((host, port), make_handler(service, token, set(allow_origins), quiet, no_auth))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--preset", default=None, help="bo luat dat ten trong configs/presets (mac dinh guideline_v1); chon lai duoc trong extension")
    ap.add_argument("--profile", default=None, help="profile tham chieu (qcprofile.py); neu co thi bo qua --preset")
    ap.add_argument("--config", help="file JSON ghi de nguong (vd configs/config_nuscenes.json); mac dinh: nguong theo guideline")
    ap.add_argument("--meta", help="meta.json (ego pose theo ten frame) de kiem tra huong, tuy chon")
    ap.add_argument("--coords", choices=["ego", "global"], default="ego",
                    help="he toa do cua nhan khi khong co --meta: ego (bo qua kiem tra huong) hoac global")
    ap.add_argument("--frame-dt", type=float, default=0.5, help="giay giua hai frame (khi khong co --meta)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1836)
    ap.add_argument("--token", help="token xac thuc (mac dinh: bien QC_TOKEN, neu khong co thi doc/ tao file --token-file)")
    ap.add_argument("--no-auth", action="store_true",
                    help="khong dung token: chi nhan yeu cau tu extension toi loopback (chan trang web, khong chan chuong trinh khac tren may)")
    ap.add_argument("--token-file", default=str(paths.TOKEN_FILE),
                    help="file luu token on dinh giua cac lan chay (mac dinh .qc_token o thu muc goc)")
    ap.add_argument("--rules-file", help="file luu luat da chinh tu extension (mac dinh: rules.json canh file token)")
    ap.add_argument("--allow-origin", action="append", default=[],
                    help="CHI de thu nghiem: cho phep trang tu origin nay goi truc tiep (CORS). Extension khong can.")
    ap.add_argument("--cache-mb", type=int, default=1024)
    args = ap.parse_args()

    if args.config:
        qcrules.apply_config(args.config)
    preset = None if (args.profile or args.config) else (args.preset or rulemod.DEFAULT_PRESET)
    profile_path = args.profile or (None if preset else str(paths.PROFILE))
    token = None if args.no_auth else (args.token or os.environ.get("QC_TOKEN") or load_or_create_token(args.token_file))
    meta = _load_json(args.meta) if args.meta else None
    rules_file = args.rules_file or os.path.join(os.path.dirname(os.path.abspath(args.token_file)), "rules.json")
    service = QcService(profile_path, meta, args.coords, args.frame_dt, args.cache_mb << 20, rules_file, preset=preset)
    if profile_path:
        service.profile_name = os.path.basename(profile_path)
        service.config_name = os.path.basename(args.config) if args.config else "(mac dinh: guideline)"
    httpd = serve(service, token, args.host, args.port, args.allow_origin, no_auth=args.no_auth)
    print("QC server: http://%s:%d   (Ctrl+C de dung)" % (args.host, httpd.server_address[1]))
    print("Luat     : %s %s%s" % (service.preset_id or "tuy-chinh", service.ruleset.rules_id(), " (da chinh)" if service.ruleset.modified else ""))
    if args.no_auth:
        print("Xac thuc : KHONG dung token (--no-auth); chi nhan yeu cau tu extension toi 127.0.0.1")
    else:
        print("Token    : %s" % token)
        print("Dan token vao trang Tuy chon cua extension.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_or_create_token(path):
    """Token on dinh qua cac lan chay: doc tu file neu co, khong thi sinh ngau nhien va luu lai.
    (Nguoi dung chi phai dan token vao extension mot lan.)"""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            token = f.read().strip()
        if token:
            return token
    token = secrets.token_urlsafe(16)
    with open(path, "w", encoding="utf-8") as f:
        f.write(token)
    return token


if __name__ == "__main__":
    main()
