#!/usr/bin/env python3
"""Bo cong cu PILOT NHO (do so vong bi tra lai va IoU 3D) tren CVAT local, voi cac canh demo nuScenes co loi chen san.

Y tuong: moi task = mot canh demo (data/demo_scene-*) da bi chen loi. Annotator SUA task nay trong CVAT, mot nhom KHONG dung tool (baseline),
mot nhom CO dung tool (extension QC). Reviewer TU DONG so voi gold (nhan goc truoc khi chen loi) va tra task ve neu con loi:
  - loi chen chua sua (IoU 3D co huong cua box < ACCEPT_INJECTED) hoac box ma / box trung chua xoa;
  - hoac lam hong box dung (IoU 3D co huong < ACCEPT_UNCHANGED).
Reviewer CHI noi con bao nhieu box sai, khong chi frame / doi tuong. Khong gioi han so lan nop: task chi xong khi duoc nhan;
task chua duoc nhan khong vao bang so sanh ma duoc liet ke rieng trong bao cao.
Loi chen gom ca loai 4 rule cua de KHONG kiem (dich box): bao cao dem rieng, de pilot khong thien vi tool.
So lan bi tra truoc khi duoc nhan = "so vong bi tra lai". IoU 3D lan nop DAU TIEN = "IoU truoc/sau" cua tung nhom (xem docs/PILOT_MINI.md).

  python -m cuboidqc.evaluation.pilot_kit plan   --annotators A1,A2 [--seed 1]    # data/pilot/plan.csv (can bang, ghep cap theo canh)
  python -m cuboidqc.evaluation.pilot_kit setup [--plan configs/pilot_plan.csv]   # tao task tren CVAT local (trong project cuboid-qc-demo)
  python -m cuboidqc.evaluation.pilot_kit start  --task <ten>                     # bam gio (tuy chon)
  python -m cuboidqc.evaluation.pilot_kit review --task <ten>                     # annotator bao 'nop': reviewer tu dong cham, ghi vong
  python -m cuboidqc.evaluation.pilot_kit reset  --task <ten>                     # dua task ve nhan ban dau (GHI DE nhan tren job), xoa gio + cac vong da cham
  python -m cuboidqc.evaluation.pilot_kit report [--plan ...]                     # pilot_log.csv + bang so sanh (pilot_metrics) + thoi gian label
  python -m cuboidqc.evaluation.pilot_kit qctime [--task <ten>]                   # do thoi gian chay QC (may) tren cac task da tao

Chia nhom da chot nam trong repo: configs/pilot_plan.csv (A1..A4 la nhan, doi thanh ten that khi lam). Thoi gian label = tu `start` toi lan nop dau
va toi luc xong; quen `start` thi task thieu thoi gian (report se canh bao).

GIOI HAN (phai noi ro khi bao cao): loi la loi CHEN, khong phai loi tu nhien; reviewer la tu dong; mau rat nho; moi canh duoc lam boi hai nguoi khac nhau.
"""
import argparse
import base64
import csv
import glob
import io
import json
import math
import os
import random
import time
import zipfile
import zlib
from collections import defaultdict

from cuboidqc import paths
from cuboidqc.core import qc
from cuboidqc.cvat import adapter as ca

PILOT_DIR = paths.DATA / "pilot"
ACCEPT_INJECTED = 0.7      # loi chen duoc coi la da sua khi IoU 3D co huong voi gold >= 0.7
ACCEPT_UNCHANGED = 0.5     # box dung khong duoc bi lam hong: IoU 3D co huong voi gold >= 0.5
PLAN_COLS = ["task", "scene", "annotator", "group"]
MISS_COLS = ["miss_rule", "miss_other", "damaged"]     # loi chen con sot (4 rule kiem / ngoai 4 rule), box dung bi lam hong
ROUND_COLS = ["task", "round", "accepted", "iou3d_mean", "iou_err", "unresolved"] + MISS_COLS + ["time"]
LOG_COLS = ["task_id", "group", "annotator_id", "rounds_returned", "iou3d_mean", "iou_final", "minutes", "minutes_total", "accepted"] + MISS_COLS
# kiem tra dang bat trong bo luat n2_04c: 4 rule cua de + tim box thieu (MISSING_BOX chi chay khi server co --detections;
# khong co loi chen nao thuoc loai nay nen khong doi cach phan loai loi bi sot)
PILOT_ISSUES = ("LOW_LIDAR_PTS", "BAD_SIZE", "OVERLAP", "HEADING_REVERSED", "MISSING_BOX")


# ------------------------------------------------------------------ ke hoach
def plan(scenes, annotators, seed=1, prefix="pilot"):
    """Moi canh duoc lam o CA HAI nhom (baseline / tool) boi HAI annotator khac nhau (ghep cap theo canh); luan phien de moi annotator
    co so task baseline va tool bang nhau (chinh xac khi so canh chia het cho 2 * so annotator, xap xi bang nhau trong truong hop khac).
    `seed` chi xao thu tu canh. Tra list dict(task, scene, annotator, group)."""
    if len(annotators) < 2:
        raise ValueError("Can it nhat 2 annotator de moi canh duoc lam o ca hai nhom")
    order = sorted(scenes)
    random.Random(seed).shuffle(order)
    n, rows = len(annotators), []
    for i, scene in enumerate(order):
        a, b = annotators[i % n], annotators[(i + 1) % n]
        baseline, tool = (a, b) if (i // n) % 2 == 0 else (b, a)
        for who, group in ((baseline, "baseline"), (tool, "tool")):
            rows.append({"task": "%s|%s|%s|%s" % (prefix, scene, who, group), "scene": scene, "annotator": who, "group": group})
    return rows


def plan_warnings(n_scenes, n_annotators):
    """Canh bao thiet ke truoc khi tao task. Phep hoan vi dau tren n cap co p hai phia nho nhat 2^(1-n)."""
    out = []
    if 2.0 ** (1 - n_scenes) >= 0.05:
        out.append("chi %d canh (cap): p nho nhat co the la %.3f, khong bao gio dat p<0,05; can it nhat 6 canh" % (n_scenes, 2.0 ** (1 - n_scenes)))
    if n_scenes % (2 * n_annotators):
        out.append("so task baseline / tool khong deu giua cac nguoi; dung boi so cua %d canh" % (2 * n_annotators))
    return out


def time_summary(log):
    """Theo nhom: so task, so task co bam gio, trung vi phut toi lan nop dau va toi luc xong."""
    import statistics
    out = {}
    for g in ("baseline", "tool"):
        rs = [r for r in log if r["group"] == g]
        first = [float(r["minutes"]) for r in rs if r["minutes"] not in ("", None)]
        total = [float(r["minutes_total"]) for r in rs if r["minutes_total"] not in ("", None)]
        out[g] = {"n": len(rs), "timed": len(first), "median_first": statistics.median(first) if first else None,
                  "median_total": statistics.median(total) if total else None}
    return out


def qc_time_summary(rows):
    """rows = [{task, boxes, frames, seconds}] -> thoi gian chay QC (may chay, khong gom thoi gian nguoi xem)."""
    import statistics
    secs = [r["seconds"] for r in rows]
    boxes = sum(r["boxes"] for r in rows)
    return {"n": len(rows), "median_s": statistics.median(secs) if secs else None, "max_s": max(secs) if secs else None,
            "s_per_100_boxes": 100.0 * sum(secs) / boxes if boxes else None}


def write_csv(path, cols, rows):
    with open(paths.ensure_parent(path), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# ------------------------------------------------------------------ gold va cham diem
def load_scene(scene_dir):
    with open(os.path.join(scene_dir, "annotations.json"), encoding="utf-8") as f:
        neutral = json.load(f)
    inj_path = os.path.join(scene_dir, "injected.json")
    key_path = os.path.join(scene_dir, "injected.key")
    injected = []
    if os.path.exists(inj_path):
        with open(inj_path, encoding="utf-8") as f:
            injected = json.load(f)
    elif os.path.exists(key_path):                           # goi cua thanh vien: dap an duoc lam roi (xem cmd_bundle)
        with open(key_path, "rb") as f:
            injected = json.loads(_unhide(f.read()))
    return neutral, injected


def _hide(data):
    """Lam roi so ghi loi chen de khong doc luot duoc. KHONG phai ma hoa: ai co y van giai duoc."""
    return base64.b64encode(zlib.compress(data, 9)[::-1])


def _unhide(blob):
    return zlib.decompress(base64.b64decode(blob)[::-1]).decode("utf-8")


def frame_prefix(scene):
    return scene + "_"


def merged_meta(scenes, demo_dir=None):
    """meta.json gop cho server QC: scenes = [(ten canh, thu muc canh)], ten frame them tien to canh (cac canh deu dat 000000.pcd...).
    demo_dir: them meta cua job demo cu (giu ten goc). Trung ten -> ValueError (se ap nham ego pose)."""
    frames = []
    for scene, d in list(scenes) + ([(None, demo_dir)] if demo_dir else []):
        with open(os.path.join(d, "meta.json"), encoding="utf-8") as f:
            for m in json.load(f)["frames"]:
                frames.append(dict(m, name=(frame_prefix(scene) if scene else "") + m["name"]))
    names = [f["name"] for f in frames]
    if len(set(names)) != len(names):
        raise ValueError("Trung ten frame trong meta gop: ego pose se bi ap nham canh")
    return {"frames": frames}


def write_meta(scenes):
    demo = paths.DATA / "demo_data"
    m = merged_meta([(s, scene_dir(s)) for s in sorted(set(scenes))], str(demo) if (demo / "meta.json").exists() and PILOT_DIR.parent == paths.DATA else None)
    out = str(PILOT_DIR / "meta.json")
    with open(paths.ensure_parent(out), "w", encoding="utf-8") as f:
        json.dump(m, f)
    return out


def gold_of(neutral, injected):
    """Tra (gold, bad_shape, remove_keys):
    gold       = {(track_key, frame): points} cua cac box DUNG (box bi chen loi kich thuoc / vi tri / huong thi lay lai points goc);
    bad_shape  = tap (track_key, frame) cua box bi chen loi (phai sua);
    remove_keys = cac track box ma / box trung (phai xoa)."""
    orig = {(i["track"], i["frame"]): i.get("original_points") for i in injected if i.get("original_points")}
    gold, bad_shape, remove = {}, set(), set()
    for t in neutral["tracks"]:
        if t["key"].startswith(("dup", "ghost")):
            remove.add(t["key"])
            continue
        for s in t["shapes"]:
            if s["outside"]:
                continue
            k = (t["key"], s["frame"])
            if k in orig:
                bad_shape.add(k)
                gold[k] = orig[k]
            else:
                gold[k] = s["points"]
    return gold, bad_shape, remove


def box_of(points):
    t, size, yaw = ca.points_to_box(points)
    return {"translation": t, "size": list(size), "rotation": ca.quat_from_yaw(yaw)}


def oriented_iou(gold_points, cur_points):
    """IoU 3D co huong: 0 neu yaw lech > 90 do (IoU thuan khong thay loi lat 180 do)."""
    g, c = box_of(gold_points), box_of(cur_points)
    if qc.angle_diff(qc.yaw_of(g["rotation"]), qc.yaw_of(c["rotation"])) > math.pi / 2:
        return 0.0
    return qc.overlap_3d(g, c)[0]


def match_tracks(neutral, annotations):
    """{track_key: track_id}: ghep track neutral voi track tra ve boi CVAT ngay sau khi tai nhan len (theo label + toan bo points)."""
    out, used = {}, set()
    for t in neutral["tracks"]:
        sig = [(s["frame"], [round(x, 4) for x in s["points"]]) for s in sorted(t["shapes"], key=lambda s: s["frame"])]
        for tr in annotations.get("tracks", []):
            if tr["id"] in used:
                continue
            got = [(s["frame"], [round(x, 4) for x in s["points"]]) for s in sorted(tr["shapes"], key=lambda s: s["frame"])]
            if got == sig:
                out[t["key"]] = tr["id"]
                used.add(tr["id"])
                break
    return out


def ui_ids(annotations):
    """ID nguoi dung thay trong CVAT cua tung track: 1 + vi tri trong [tags, shapes, tracks]."""
    base = len(annotations.get("tags", [])) + len(annotations.get("shapes", []))
    return {tr["id"]: base + i + 1 for i, tr in enumerate(annotations.get("tracks", []))}


def evaluate(neutral, injected, track_ids, annotations):
    """Reviewer tu dong. Tra dict(accepted, iou3d_mean, bad=[{key, frame, object_id, why}], missed={rule, other, damaged}, n_boxes)."""
    gold, bad_shape, remove = gold_of(neutral, injected)
    by_id = {tr["id"]: tr for tr in annotations.get("tracks", [])}
    ids = ui_ids(annotations)
    ious, ious_err, bad = [], [], []
    for (key, frame), gp in sorted(gold.items()):
        tr = by_id.get(track_ids.get(key))
        shape = None
        if tr:
            shape = next((s for s in tr["shapes"] if s["frame"] == frame and not s.get("outside")), None)
        iou = oriented_iou(gp, shape["points"]) if shape else 0.0
        ious.append(iou)
        if (key, frame) in bad_shape:
            ious_err.append(iou)
        need = ACCEPT_INJECTED if (key, frame) in bad_shape else ACCEPT_UNCHANGED
        if iou < need:
            bad.append({"key": key, "frame": frame, "object_id": ids.get(track_ids.get(key)),
                        "why": "box chua khop nhan dung" if (key, frame) in bad_shape else "box dung bi sua hong", "iou": iou})
    for key in sorted(remove):
        tid = track_ids.get(key)
        if tid in by_id and any(not s.get("outside") for s in by_id[tid]["shapes"]):
            first = min(s["frame"] for s in by_id[tid]["shapes"])
            bad.append({"key": key, "frame": first, "object_id": ids.get(tid), "why": "box thua (ma / trung) chua xoa", "iou": 0.0})
    issue = {(i["track"], i["frame"]): i["expect_issue"] for i in injected}
    issue_of_track = {i["track"]: i["expect_issue"] for i in injected}
    missed = {"rule": 0, "other": 0, "damaged": 0}
    for b in bad:
        found = issue_of_track.get(b["key"]) if b["key"] in remove else issue.get((b["key"], b["frame"]))
        missed["damaged" if found is None else "rule" if found in PILOT_ISSUES else "other"] += 1
    return {"missed": missed, "accepted": not bad, "iou3d_mean": sum(ious) / len(ious) if ious else 0.0,
            "iou_err_mean": sum(ious_err) / len(ious_err) if ious_err else 1.0, "bad": bad, "n_boxes": len(ious)}


# ------------------------------------------------------------------ nhat ky vong va bao cao
def log_rounds(rows):
    """rounds.csv -> {task: {rounds_returned, iou_first, iou_final, iou_err_first, accepted, done, t_first, miss_*}}.
    done = da duoc nhan (khong gioi han so lan nop). miss_* lay tu LAN NOP DAU TIEN.
    iou_* = IoU 3D tren MOI box; iou_err_* = chi tren cac box bi chen loi (nhay hon vi hau het box von dung)."""
    by = defaultdict(list)
    for r in rows:
        by[r["task"]].append(r)
    out = {}
    for task, rs in by.items():
        rs.sort(key=lambda r: int(r["round"]))
        first_ok = next((i for i, r in enumerate(rs) if r["accepted"] == "1"), None)
        miss = {k: int(rs[0].get(k) or 0) for k in MISS_COLS}
        out[task] = {"rounds_returned": first_ok if first_ok is not None else len(rs), "accepted": first_ok is not None,
                     "iou_first": float(rs[0]["iou3d_mean"]), "iou_final": float(rs[first_ok if first_ok is not None else -1]["iou3d_mean"]),
                     "iou_err_first": float(rs[0].get("iou_err") or rs[0]["iou3d_mean"]),
                     "iou_err_final": float(rs[first_ok if first_ok is not None else -1].get("iou_err") or rs[0]["iou3d_mean"]),
                     "t_first": float(rs[0]["time"]), "t_last": float(rs[first_ok if first_ok is not None else -1]["time"]), "done": first_ok is not None}
        out[task].update(miss)
    return out


def build_log(plan_rows, round_rows, started=None, on="all"):
    """pilot_log.csv cho pilot_metrics: lay task DA XONG (da duoc nhan; task chua nhan xem unfinished()). iou3d_mean = IoU cua LAN NOP DAU TIEN (truoc khi reviewer gop y);
    on="all": tren moi box; on="err": chi tren cac box bi chen loi."""
    stats = log_rounds(round_rows)
    started = started or {}
    out = []
    for p in plan_rows:
        s = stats.get(p["task"])
        if not s or not s["done"]:
            continue
        minutes = total = ""
        if p["task"] in started:
            t0 = float(started[p["task"]])
            minutes = round(max(0.0, (s["t_first"] - t0) / 60.0), 1)           # toi lan nop dau tien
            total = round(max(0.0, (s["t_last"] - t0) / 60.0), 1)              # toi khi duoc nhan
        out.append({"task_id": p["scene"], "group": p["group"], "annotator_id": p["annotator"], "rounds_returned": s["rounds_returned"],
                    "iou3d_mean": round(s["iou_err_first" if on == "err" else "iou_first"], 4),
                    "iou_final": round(s["iou_err_final" if on == "err" else "iou_final"], 4), "minutes": minutes, "minutes_total": total,
                    "accepted": int(s["accepted"]), **{k: s[k] for k in MISS_COLS}})
    return out


def unfinished(plan_rows, round_rows):
    """Task chua duoc nhan, theo thu tu ke hoach -> [(task, so lan da nop)]. Bao rieng: bo im lang se thien vi nhom lam cham."""
    stats = log_rounds(round_rows)
    return [(p["task"], stats[p["task"]]["rounds_returned"] if p["task"] in stats else 0)
            for p in plan_rows if not (p["task"] in stats and stats[p["task"]]["done"])]


# ------------------------------------------------------------------ CLI
def _scenes():
    return sorted(os.path.basename(d).replace("demo_scene-", "scene-") for d in glob.glob(str(paths.DATA / "demo_scene-*")) if os.path.isdir(d))


def scene_dir(scene):
    return str(paths.DATA / scene.replace("scene-", "demo_scene-", 1))


def _tasks_file():
    return str(PILOT_DIR / "tasks.json")


def load_tasks():
    if os.path.exists(_tasks_file()):
        with open(_tasks_file(), encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_tasks(d):
    with open(paths.ensure_parent(_tasks_file()), "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)


def plan_file(a):
    """File ke hoach: --plan (setup / report) hoac --out (plan), mac dinh data/pilot/plan.csv."""
    return getattr(a, "plan", None) or getattr(a, "out", None) or str(PILOT_DIR / "plan.csv")


def cmd_plan(a):
    scenes = a.scenes.split(",") if a.scenes else _scenes()
    rows = plan(scenes, [x.strip() for x in a.annotators.split(",")], a.seed, getattr(a, "prefix", "pilot"))
    write_csv(plan_file(a), PLAN_COLS, rows)
    for w in plan_warnings(len(scenes), len({r["annotator"] for r in rows})):
        print("CANH BAO:", w)
    print("Da ghi %s (%d task, %d canh)" % (plan_file(a), len(rows), len(scenes)))
    for who in sorted({r["annotator"] for r in rows}):
        mine = [r for r in rows if r["annotator"] == who]
        print("  %-6s %d task (%d baseline, %d tool)" % (who, len(mine), sum(r["group"] == "baseline" for r in mine), sum(r["group"] == "tool" for r in mine)))


def cmd_setup(a, client=None):
    """Tu tao cac task trong plan len CVAT (project cuboid-qc-demo). Can tai khoan CVAT trong .env.cvat (xem .env.cvat.example) hoac
    bien moi truong CVAT_USER + CVAT_PASS / CVAT_TOKEN. Chay lai an toan: task con nguyen thi bo qua, task da bi xoa tren CVAT thi tao lai."""
    from cuboidqc.cvat import setup as cs
    from cuboidqc.cvat.client import Client
    rows = read_csv(plan_file(a))
    if not rows:
        raise SystemExit("Chua co ke hoach (%s): chay `pilot_kit plan` hoac dung --plan configs/pilot_plan.csv" % plan_file(a))
    missing = sorted({r["scene"] for r in rows if not os.path.isdir(scene_dir(r["scene"]))})
    if missing:                                              # kiem tra truoc khi dung toi CVAT
        raise SystemExit("Thieu du lieu canh: %s. Tao bang: python -m cuboidqc.cvat.demo --dataroot <nuScenes> --scene scene-XXXX --out data/demo_scene-XXXX"
                         % ", ".join(missing))
    c = client or Client.from_env()
    project = c.find_project(cs.PROJECT_NAME)
    if not project:
        first = scene_dir(rows[0]["scene"])
        with open(os.path.join(first, "labels.json"), encoding="utf-8") as f:
            project = c.create_project(cs.PROJECT_NAME, json.load(f))
    label_ids, _ = cs.label_maps(c.labels(project_id=project["id"]))
    print("Ego pose cho server QC:", write_meta([r["scene"] for r in rows]))
    tasks = load_tasks()
    made = had = 0
    for r in rows:
        if r["task"] in tasks:
            if c.job_exists(tasks[r["task"]]["job_id"]):
                had += 1
                print("Bo qua (da co):", r["task"])
                continue
            print("Task da bi xoa tren CVAT, tao lai:", r["task"])
        d = scene_dir(r["scene"])
        neutral, _inj = load_scene(d)
        t = c.create_task(r["task"], project["id"])
        c.upload_task_data(t["id"], [("frames.zip", cs.make_zip(os.path.join(d, "frames"), frame_prefix(r["scene"])))])
        jid = c.task_jobs(t["id"])[0]["id"]
        c.put_annotations(jid, cs.build_payload(neutral, label_ids))
        tracks = match_tracks(neutral, c.get_annotations(jid))
        tasks[r["task"]] = {"task_id": t["id"], "job_id": jid, "scene": r["scene"], "tracks": tracks}
        save_tasks(tasks)
        made += 1
        print("Tao %-34s -> %s" % (r["task"], c.job_url(t["id"], jid)))
    print("Tao %d task, da co %d. Moi nguoi mo dung link cua minh:" % (made, had))
    for who in sorted({r["annotator"] for r in rows}):
        for r in rows:
            if r["annotator"] == who:
                t = tasks[r["task"]]
                print("  %-4s %-9s %-11s %s" % (who, r["group"], r["scene"], c.job_url(t["task_id"], t["job_id"])))
    return tasks


def cmd_reset(a, client=None):
    """Dua mot task ve trang thai ban dau de lam lai: ghi de nhan tren job bang nhan (co loi chen) cua canh, xoa gio bat dau va cac vong da cham.
    GHI DE NHAN dang co tren job: moi chinh sua cua nguoi lam se mat. Khong dung toi task khac."""
    from cuboidqc.cvat import setup as cs
    from cuboidqc.cvat.client import Client
    tasks = load_tasks()
    if a.task not in tasks:
        raise SystemExit("Khong co task %r (xem %s)" % (a.task, _tasks_file()))
    info = tasks[a.task]
    c = client or Client.from_env()
    if not c.job_exists(info["job_id"]):
        raise SystemExit("Job %s khong con tren CVAT: chay `setup` de tao lai task." % info["job_id"])
    project = c.find_project(cs.PROJECT_NAME)
    if not project:
        raise SystemExit("Khong thay project %s tren CVAT." % cs.PROJECT_NAME)
    label_ids, _ = cs.label_maps(c.labels(project_id=project["id"]))
    neutral, _inj = load_scene(scene_dir(info["scene"]))
    c.put_annotations(info["job_id"], cs.build_payload(neutral, label_ids))
    info["tracks"] = match_tracks(neutral, c.get_annotations(info["job_id"]))      # CVAT cap id track moi sau khi ghi de
    save_tasks(tasks)
    sp = str(PILOT_DIR / "started.json")
    if os.path.exists(sp):
        d = json.load(open(sp, encoding="utf-8"))
        if d.pop(a.task, None) is not None:
            with open(sp, "w", encoding="utf-8") as f:
                json.dump(d, f)
    rp = str(PILOT_DIR / "rounds.csv")
    rows = read_csv(rp)
    keep = [r for r in rows if r["task"] != a.task]
    if len(keep) != len(rows):
        write_csv(rp, ROUND_COLS, keep)
    print("Da reset %s (job %s): nhan ve ban dau, xoa gio bat dau va %d vong da cham." % (a.task, info["job_id"], len(rows) - len(keep)))


def cmd_start(a):
    path = str(PILOT_DIR / "started.json")
    d = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    if a.task in d:                                       # bam nham lan hai khong duoc lam mat gio bat dau that
        print("Task nay da bam gio luc %s: giu nguyen." % time.strftime("%H:%M:%S", time.localtime(d[a.task])))
        return
    d[a.task] = time.time()
    with open(paths.ensure_parent(path), "w", encoding="utf-8") as f:
        json.dump(d, f)
    print("Da bam gio cho", a.task)


def cmd_review(a, client=None):
    from cuboidqc.cvat.client import Client
    tasks = load_tasks()
    if a.task not in tasks:
        raise SystemExit("Khong co task %r (xem %s)" % (a.task, _tasks_file()))
    info = tasks[a.task]
    c = client or Client.from_env()
    neutral, injected = load_scene(scene_dir(info["scene"]))
    res = evaluate(neutral, injected, info["tracks"], c.get_annotations(info["job_id"]))
    sp = str(PILOT_DIR / "started.json")
    if not (os.path.exists(sp) and a.task in json.load(open(sp, encoding="utf-8"))):
        print("CANH BAO: chua bam gio (pilot_kit start --task \"%s\"): task nay se thieu thoi gian." % a.task)
    rounds_path = str(PILOT_DIR / "rounds.csv")
    rows = read_csv(rounds_path)
    mine = [r for r in rows if r["task"] == a.task]
    if any(r["accepted"] == "1" for r in mine):
        raise SystemExit("Task nay da duoc nhan o vong %d: khong cham them." % min(int(r["round"]) for r in mine if r["accepted"] == "1"))
    rows.append({"task": a.task, "round": len(mine) + 1, "accepted": int(res["accepted"]), "iou3d_mean": round(res["iou3d_mean"], 4),
                 "iou_err": round(res["iou_err_mean"], 4), "unresolved": len(res["bad"]), "time": time.time(),
                 "miss_rule": res["missed"]["rule"], "miss_other": res["missed"]["other"], "damaged": res["missed"]["damaged"]})
    write_csv(rounds_path, ROUND_COLS, rows)
    # chi in so luong: neu chi frame / doi tuong thi tu vong 2 ai cung sua duoc, so vong khong con y nghia
    if res["accepted"]:
        print("Vong %d: NHAN" % (len(mine) + 1))
    else:
        print("Vong %d: TRA LAI | con %d box sai | sua tiep, Ctrl+S roi nop lai" % (len(mine) + 1, len(res["bad"])))
    return res


def cmd_report(a):
    plan_rows = read_csv(plan_file(a))
    sp = str(PILOT_DIR / "started.json")
    started = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
    rounds = read_csv(str(PILOT_DIR / "rounds.csv"))
    from cuboidqc.evaluation import pilot_metrics
    import sys
    for on, name, title in (("all", "pilot_log.csv", "IoU 3D tren MOI box"), ("err", "pilot_log_err.csv", "IoU 3D chi tren cac box bi chen loi")):
        log = build_log(plan_rows, rounds, started, on)
        out = str(PILOT_DIR / name)
        write_csv(out, LOG_COLS, log)
        print("=== %s: %s (%d task da xong) ===" % (name, title, len(log)))
        if not log:
            print("Chua co task nao xong.")
            continue
        sys.argv = ["pilot_metrics", out, "--out", out.replace(".csv", "_result.md")]
        pilot_metrics.main()
    full = build_log(plan_rows, rounds, started)
    print_missed(full)
    print_time(full)
    left = unfinished(plan_rows, rounds)
    if left:
        print("CHUA XONG (khong vao bang so sanh, bao rieng): %d/%d task" % (len(left), len(plan_rows)))
        for task, n in left:
            print("  %-40s %s" % (task, "da nop %d lan, chua duoc nhan" % n if n else "chua nop"))


def print_time(log):
    """Thoi gian label theo nhom (trung vi); task khong bam gio bi bo ra khoi so nay va duoc dem rieng."""
    s = time_summary(log)
    f = lambda v: "-" if v is None else "%.1f ph" % v
    for g in ("baseline", "tool"):
        print("%-8s thoi gian label: trung vi %s toi lan nop dau, %s toi luc xong | co bam gio %d/%d task" %
              (g, f(s[g]["median_first"]), f(s[g]["median_total"]), s[g]["timed"], s[g]["n"]))
    if any(x["timed"] < x["n"] for x in s.values()):
        print("CANH BAO: co task khong bam gio, so thoi gian chi tinh tren cac task co bam gio.")


def print_missed(log):
    """Trung binh moi task, LAN NOP DAU TIEN, theo nhom: loi chen con sot va box dung bi lam hong."""
    for group in ("baseline", "tool"):
        rs = [r for r in log if r["group"] == group]
        if rs:
            avg = {k: sum(r[k] for r in rs) / len(rs) for k in MISS_COLS}
            print("%-8s lan nop dau: sot %.2f loi thuoc 4 rule, %.2f loi ngoai 4 rule, lam hong %.2f box dung | duoc nhan %d/%d task" %
                  (group, avg["miss_rule"], avg["miss_other"], avg["damaged"], sum(r["accepted"] for r in rs), len(rs)))


def cmd_qctime(a, client=None):
    """Do thoi gian chay QC that (doc nhan + point cloud tu CVAT + tinh) tren cac task da tao. Chi GET, khong ghi gi vao CVAT."""
    from cuboidqc.cvat import check_job
    from cuboidqc.cvat.client import Client
    tasks = load_tasks()
    names = [a.task] if getattr(a, "task", None) else sorted(tasks)
    if not names or any(n not in tasks for n in names):
        raise SystemExit("Khong co task (xem %s)" % _tasks_file())
    c = client or Client.from_env()
    mp = str(PILOT_DIR / "meta.json")
    meta = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else None
    rows = []
    for n in names:
        t0 = time.perf_counter()
        res = check_job.run(c, tasks[n]["job_id"], None, meta, preset="n2_04c")
        rows.append({"task": n, "boxes": res["summary"]["cuboids"], "flagged": res["summary"]["flagged"], "seconds": round(time.perf_counter() - t0, 2)})
        print("  %-34s %5d box, %3d co, %6.2f s" % (n, rows[-1]["boxes"], rows[-1]["flagged"], rows[-1]["seconds"]))
    write_csv(str(PILOT_DIR / "qc_time.csv"), ["task", "boxes", "flagged", "seconds"], rows)
    s = qc_time_summary(rows)
    print("QC (may chay, khong gom thoi gian nguoi xem): %d task, trung vi %.1f s, lon nhat %.1f s, %.2f s / 100 box" %
          (s["n"], s["median_s"], s["max_s"], s["s_per_100_boxes"]))
    return rows


def cmd_bundle(a):
    """Goi cho mot nguoi chay CVAT tren may minh: canh cua ho + ke hoach rieng (data/pilot_plan_<nguoi>.csv).
    So ghi loi chen duoc lam roi (injected.key) de khong lo vi tri loi khi mo thu muc. Giai nen vao thu muc goc repo."""
    rows = [r for r in read_csv(plan_file(a)) if r["annotator"] == a.annotator]
    if not rows:
        raise SystemExit("Khong co task nao cua %s trong %s" % (a.annotator, plan_file(a)))
    out_dir = a.out or str(paths.DATA / "bundles")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "pilot_%s.zip" % a.annotator)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=PLAN_COLS, lineterminator="\n")
    w.writeheader(); w.writerows({k: r[k] for k in PLAN_COLS} for r in rows)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("data/pilot_plan_%s.csv" % a.annotator, buf.getvalue())
        for scene in sorted({r["scene"] for r in rows}):
            src = scene_dir(scene)
            base = "data/" + scene.replace("scene-", "demo_scene-", 1)
            for dirpath, _dirs, files in os.walk(src):
                for name in sorted(files):
                    full = os.path.join(dirpath, name)
                    rel = os.path.relpath(full, src).replace(os.sep, "/")
                    if rel == "injected.json":
                        with open(full, "rb") as f:
                            z.writestr(base + "/injected.key", _hide(f.read()))
                    else:
                        z.write(full, base + "/" + rel)
    print("Da goi %s: %d task, %d canh -> %s" % (a.annotator, len(rows), len({r["scene"] for r in rows}), out))
    return out


RESULT_FILES = ("started.json", "rounds.csv")


def cmd_pack(a):
    """Goi ket qua tren may thanh vien (gio bat dau + cac lan nop) de gui cho nguoi chay pilot."""
    out = a.out or str(paths.DATA / "ketqua_pilot.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in RESULT_FILES:
            p = str(PILOT_DIR / name)
            if os.path.exists(p):
                z.write(p, name)
    print("Da goi ket qua ->", out)
    return out


def _read_result(src, name):
    if zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as z:
            return z.read(name).decode("utf-8-sig") if name in z.namelist() else None
    p = os.path.join(src, name)
    return open(p, encoding="utf-8-sig").read() if os.path.exists(p) else None


def cmd_merge(a):
    """Gop ket qua tu nhieu may (file zip cua `pack` hoac thu muc) vao PILOT_DIR. Chay lai an toan; mau thuan thi dung lai."""
    sp, rp = str(PILOT_DIR / "started.json"), str(PILOT_DIR / "rounds.csv")
    started = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
    rounds = {(r["task"], r["round"]): r for r in read_csv(rp)}
    for src in a.sources:
        txt = _read_result(src, "started.json")
        for task, t in (json.loads(txt) if txt else {}).items():
            if task in started and float(started[task]) != float(t):
                raise SystemExit("Mau thuan gio bat dau cua %s (%s): khong gop." % (task, src))
            started[task] = t
        txt = _read_result(src, "rounds.csv")
        for r in (csv.DictReader(io.StringIO(txt)) if txt else []):
            k = (r["task"], r["round"])
            if k in rounds and rounds[k] != r:
                raise SystemExit("Mau thuan vong %s cua %s (%s): khong gop." % (k[1], k[0], src))
            rounds[k] = r
    os.makedirs(str(PILOT_DIR), exist_ok=True)
    with open(sp, "w", encoding="utf-8") as f:
        json.dump(started, f, ensure_ascii=False, indent=1)
    write_csv(rp, ROUND_COLS, sorted(rounds.values(), key=lambda r: (r["task"], int(r["round"]))))
    print("Da gop %d nguon: %d task co gio bat dau, %d lan nop" % (len(a.sources), len(started), len(rounds)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--annotators", required=True, help="vd. A1,A2")
    p.add_argument("--scenes", help="vd. scene-0061,scene-0103 (mac dinh: moi data/demo_scene-*)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--prefix", default="pilot", help="tien to ten task (doi khi tao lai de khong lan voi task cu)")
    p.add_argument("--out", help="ghi ke hoach ra file nay (vd. configs/pilot_plan.csv de dua vao repo)")
    for name in ("setup", "report"):
        sub.add_parser(name).add_argument("--plan", help="file ke hoach (mac dinh data/pilot/plan.csv; da chot: configs/pilot_plan.csv)")
    for name in ("start", "review", "reset"):
        q = sub.add_parser(name)
        q.add_argument("--task", required=True)
    sub.add_parser("qctime").add_argument("--task", help="mot task (mac dinh: moi task trong tasks.json)")
    b = sub.add_parser("bundle", help="goi canh + ke hoach rieng cho mot nguoi (chay CVAT tren may ho)")
    b.add_argument("--annotator", required=True); b.add_argument("--plan"); b.add_argument("--out", help="thu muc (mac dinh data/bundles)")
    sub.add_parser("pack", help="goi ket qua tren may thanh vien de gui lai").add_argument("--out", help="mac dinh data/ketqua_pilot.zip")
    sub.add_parser("merge", help="gop ket qua tu cac may").add_argument("sources", nargs="+", help="file zip cua pack, hoac thu muc")
    a = ap.parse_args()
    {"plan": cmd_plan, "setup": cmd_setup, "start": cmd_start, "review": cmd_review, "reset": cmd_reset, "report": cmd_report, "qctime": cmd_qctime,
     "bundle": cmd_bundle, "pack": cmd_pack, "merge": cmd_merge}[a.cmd](a)


if __name__ == "__main__":
    main()
