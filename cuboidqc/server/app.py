#!/usr/bin/env python3
"""Server QC local cho extension CVAT (chi thu vien chuan + numpy).

Server KHONG can dang nhap CVAT: extension doc nhan / point cloud tu CVAT bang phien dang nhap cua nguoi dung,
gui sang day de tinh, roi tu ghi ket qua nguoc vao CVAT. Server chi tinh toan.

  python -m cuboidqc.server.app --profile profile.json [--config config.json] [--meta demo_data/meta.json] [--port 1836] [--token ...]

API (tat ca tru /health can header X-QC-Token; /rules: luat dang ap dung, chi doc):
  GET  /health                      -> {ok, version, auth, coords, ...}
  GET  /frames?job=KEY              -> {have: {"<idx>": so_byte_pcd}}      (frame da co trong cache)
  PUT  /frames/<idx>?job=KEY        body = file .pcd goc                    (nap point cloud)
  POST /qc                          body = JSON {job, annotations, labels, frame_names}
         -> {summary, items, warnings, missing_frames}   (chi doc: khong ghi gi vao CVAT)
"""
import argparse
import hmac
import json
import math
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
from cuboidqc.core import missing as missing
from cuboidqc.core import qc as qcrules
from cuboidqc.core import rules as rulemod

VERSION = "0.1"
MAX_BODY = 96 * 1024 * 1024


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
    def __init__(self, profile, meta=None, coords="ego", frame_dt=0.5, cache_bytes=1 << 30, rules_file=None, preset=None,
                 detections=None):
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
        # ket qua detector (cuboidqc.evaluation.run_detector) de tim box THIEU; noi voi frame cua job qua sample_token
        self.det_index, self.det_models = missing.load_dir(detections) if detections else ({}, [])

    def _apply_preset(self, pid):
        """Nap profile + config cua bo luat `pid` (config day du, ghi de moi tham so)."""
        if pid not in self.presets:
            raise ValueError("Bộ luật không tồn tại: %s" % pid)
        p = self.presets[pid]
        if p.get("config"):
            qcrules.apply_config(str(paths.CONFIGS / p["config"]))
        rulemod.reset_module_defaults()                     # tham so ngoai qc (tim box thieu) khong co trong file config
        for key, value in rulemod.validate(p.get("values") or {}, [])[0].items():      # nguong rieng cua bo luat, tren config dung chung
            rulemod.set_value(key, value)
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

        needed = self.needed_frames(annotations)
        missing = [i for i in needed if self.cache.get(job, i) is None]
        if missing and not req.get("allow_missing"):
            return {"missing_frames": missing}

        label_ids = {l["name"]: l["id"] for l in labels}
        id2label = {v: k for k, v in label_ids.items()}
        frames = self.build_frames(names)
        result = cq.analyze_job(annotations, id2label, frames, lambda i: self.cache.get(job, i), self.profile,
                                convention=self.convention())
        flagged = cq.summarize(result)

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
                item["fix"] = {"kind": fx["kind"], "text": fx["text"], "has_box": bool(fx.get("box"))}
            items.append(item)
        warnings = []
        n_missing = 0
        if self.det_models and "MISSING_BOX" not in qcrules.DISABLED_CHECKS:
            got = self._missing_items(job, annotations, id2label, names, frames)
            if got is None:
                warnings.append("Không có kết quả detector cho các frame của job này: bỏ qua kiểm tra thiếu box")
            else:
                items += got
                n_missing = len(got)
        items.sort(key=lambda it: (cq.SEV_ORDER[it["severity"]], it["frame"], it["token"]))

        if result["job"]["anns_global"] is None:
            warnings.append("Không có ego pose cho các frame (--meta / --coords global): bỏ qua HEADING_REVERSED")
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
        return {
            "summary": {"cuboids": len(result["job"]["anns"]), "flagged": len(items), "missing": n_missing,
                        "by_issue": dict(Counter(i for it in items for i in it["issues"])),
                        "by_severity": dict(Counter(it["severity"] for it in items))},
            "items": items, "warnings": warnings,
            "missing_frames": [],
        }


    def _missing_items(self, job, annotations, id2label, names, frames):
        """Muc MISSING_BOX (kind 'missing': chua co doi tuong CVAT). None neu khong frame nao cua job co ket qua detector."""
        tokens = [(self.meta.get(n) or {}).get("sample_token") for n in names]
        dets = missing.dets_for_job(self.det_index, self.det_models, tokens)
        if not any(dets[m] for m in self.det_models):
            return None
        boxes = missing.annotated_boxes(annotations.get("tracks", []), annotations.get("shapes", []), n_frames=len(names),
                                        convention=self.convention(), label_of=id2label.get)
        rows = missing.find_missing(dets, boxes=boxes, clouds=lambda i: self.cache.get(job, i), frames=frames)
        out = []
        for r in rows:
            x, y, z, l, w, h, yaw = r["box"]
            out.append({"token": "m%d:%d" % (r["group"], r["frame"]), "kind": "missing", "track_id": None, "shape_id": None,
                        "group": r["group"], "frame": r["frame"], "label": r["label"], "severity": r["severity"],
                        "issues": ["MISSING_BOX"], "notes": ["MISSING_BOX: " + r["detail"]],
                        "fix": {"kind": "add_box", "has_box": False,
                                "text": "Thêm box %s ở (%.1f; %.1f; %.1f), dài %.1f × rộng %.1f × cao %.1f m, hướng %d°"
                                        % (r["label"], x, y, z, l, w, h, round(math.degrees(yaw)))},
                        "box": [round(v, 2) for v in r["box"]], "votes": r["votes"], "models": r["models"],
                        "pos": [round(x, 1), round(y, 1), round(z, 1)], "dist": round(math.hypot(x, y), 1),
                        "job": job, "near": missing.near_boxes(boxes.get(r["frame"], []), x, y)})   # cho khung nhin cua panel
        return out

    def propose(self, req):
        """Track de xuat cho mot nhom thieu box + QC cua chinh track do khi gop vao nhan hien tai (chua ghi gi vao CVAT).
        req: {job, annotations, labels, frame_names, items: [{frame, box, label}]}. Tra {ok, track, issues} (ok = khong co
        muc ERROR o track moi) hoac {missing_frames} neu server chua co point cloud cua frame can xet."""
        items = req["items"]
        if not items:
            raise ValueError("Không có mục thiếu box nào để thêm")
        names = {it["label"] for it in items}
        ids = {l["name"]: l["id"] for l in req["labels"]}
        if len(names) != 1 or next(iter(names)) not in ids:
            raise ValueError("Label của box đề xuất không có trong job: %s" % ", ".join(sorted(names)))
        label = next(iter(names))
        track = missing.build_track(items, ids[label], len(req.get("frame_names") or []), self.convention())
        ann = req["annotations"]
        tid = max([t.get("id") or 0 for t in ann.get("tracks", [])] + [0]) + 1
        merged = dict(ann, tracks=list(ann.get("tracks", [])) + [dict(track, id=tid)])
        with self.ruleset.lock:
            # chot an toan: 4 kiem tra cua de luon xet o box sap ghi, ke ca khi dang tat trong the Luat (nguong van theo the Luat)
            user_off = set(qcrules.DISABLED_CHECKS)
            forced = sorted(user_off & set(PROPOSE_CHECKS))
            qcrules.DISABLED_CHECKS = user_off - set(PROPOSE_CHECKS)
            try:
                res = self.run(dict(req, annotations=merged))
            finally:
                qcrules.DISABLED_CHECKS = user_off
        if res.get("missing_frames"):
            return {"missing_frames": res["missing_frames"]}
        mine = [{"frame": it["frame"], "severity": it["severity"], "issues": it["issues"], "notes": it["notes"]}
                for it in res["items"] if it.get("kind") == "track" and it.get("track_id") == tid]
        return {"ok": not any(i["severity"] == "ERROR" for i in mine), "track": track, "label": label, "issues": mine,
                "forced": forced}

    def view(self, job, frame, x, y, r):
        """Diem LiDAR quanh (x, y) o `frame` cua `job` (point cloud da nap khi Chay QC) cho khung nhin cua panel.
        None neu server khong con point cloud cua frame do."""
        cloud = self.cache.get(job, frame)
        if cloud is None:
            return None
        pts, n = missing.view_points(cloud, x, y, r)
        return {"frame": frame, "x": x, "y": y, "r": r, "n": n,
                "points": [round(float(v), 2) for v in pts.reshape(-1)]}


# kiem tra luon chay o box sap them vao CVAT (nut "Them box"), du the Luat dang tat: 4 kiem tra cua de N2-04C
PROPOSE_CHECKS = ("LOW_LIDAR_PTS", "BAD_SIZE", "OVERLAP", "HEADING_REVERSED")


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
        ("LONG_OCCLUSION", "Che quá lâu", True, "Che liên tiếp > %d keyframe mà vẫn giữ cùng ID" % q.MAX_OCCLUDED_FRAMES,
         {"MAX_OCCLUDED_FRAMES": q.MAX_OCCLUDED_FRAMES}),
        ("BOX_GROUND", "Đáy box không chạm đất", True,
         "Đáy box cao / thấp hơn mặt đất cục bộ quá %g m (cảnh báo) hoặc %g m (lỗi); mặt đất ước lượng từ điểm LiDAR quanh box" % (q.GROUND_TOL_M, q.GROUND_ERR_M),
         {"GROUND_AUTO": q.GROUND_AUTO, "GROUND_TOL_M": q.GROUND_TOL_M, "GROUND_ERR_M": q.GROUND_ERR_M, "GROUND_Z": q.GROUND_Z}),
        ("OUT_OF_SCOPE", "Ngoài phạm vi gán nhãn", True, "Box xa hơn phạm vi của class (+%g m)" % q.SCOPE_MARGIN_M,
         {"SCOPE_M": guideline.SCOPE_M, "SCOPE_MARGIN_M": q.SCOPE_MARGIN_M}),
        ("MISSING_BOX", rulemod.CHECKS["MISSING_BOX"], bool(service.det_models),
         "%s (%s) cùng thấy một vật có ≥%d điểm mà chưa có box trong %g m (người, xe 2 bánh, rào: %g m); chỉ cảnh báo"
         % ("Mọi model" if missing.MIN_VOTES >= max(len(service.det_models), 1) else "≥%d model" % missing.MIN_VOTES,
            ", ".join(service.det_models) or "chưa nạp kết quả detector", missing.MIN_PTS,
            missing.COVER_DIST["large"], missing.COVER_DIST["small"]),
         {"MIN_VOTES": missing.MIN_VOTES, "SCORE_MIN": {m: missing.threshold(None, m) for m in service.det_models}, "MIN_PTS": missing.MIN_PTS,
          "MODELS": service.det_models}),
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
                    "experimental": i in rulemod.EXPERIMENTAL,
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

        def _view(self, q):
            """GET /view?job=&frame=&x=&y=&r= : diem LiDAR quanh mot vi tri (khung nhin box thieu). Chi doc."""
            def num(k, default=None):
                v = q.get(k, [default])[0]
                if v is None:
                    raise ValueError("thiếu tham số %s" % k)
                v = float(v)
                if not math.isfinite(v):
                    raise ValueError("%s không hợp lệ" % k)
                return v
            frame = int(q.get("frame", [""])[0])
            r = num("r", missing.VIEW_R)
            if frame < 0 or not 1.0 <= r <= 40.0:
                raise ValueError("frame phải ≥ 0 và r trong [1, 40] m")
            out = service.view(q.get("job", [""])[0], frame, num("x"), num("y"), r)
            if out is None:
                return self._send(404, {"error": "Server không còn point cloud của frame %d (khởi động lại hoặc job khác): bấm Chạy QC lại" % frame})
            return self._send(200, out)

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
            if url.path == "/view":
                return self._guard(lambda: self._view(parse_qs(url.query)))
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
            path = urlparse(self.path).path
            if path not in ("/qc", "/propose"):
                return self._send(404, {"error": "Không có đường dẫn %s" % self.path})

            def qc():
                req = json.loads(raw.decode("utf-8"))
                self._send(200, service.run(req) if path == "/qc" else service.propose(req))
            self._guard(qc)

    return Handler


def serve(service, token, host="127.0.0.1", port=1836, allow_origins=(), quiet=False, no_auth=False):
    return ThreadingHTTPServer((host, port), make_handler(service, token, set(allow_origins), quiet, no_auth))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--preset", default=None, help="bo luat dat ten trong configs/presets (mac dinh n2_04c); chon lai duoc trong extension")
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
    ap.add_argument("--detections", help="thu muc ket qua detector (data/detections) de tim box thieu (MISSING_BOX), tuy chon")
    args = ap.parse_args()

    if args.config:
        qcrules.apply_config(args.config)
    preset = None if (args.profile or args.config) else (args.preset or rulemod.DEFAULT_PRESET)
    profile_path = args.profile or (None if preset else str(paths.PROFILE))
    token = None if args.no_auth else (args.token or os.environ.get("QC_TOKEN") or load_or_create_token(args.token_file))
    meta = _load_json(args.meta) if args.meta else None
    rules_file = args.rules_file or os.path.join(os.path.dirname(os.path.abspath(args.token_file)), "rules.json")
    service = QcService(profile_path, meta, args.coords, args.frame_dt, args.cache_mb << 20, rules_file, preset=preset,
                        detections=args.detections)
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
