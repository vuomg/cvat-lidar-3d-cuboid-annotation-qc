#!/usr/bin/env python3
"""Bo cong cu PILOT NHO (do so vong bi tra lai va IoU 3D) tren CVAT local, voi cac canh demo nuScenes co loi chen san.

Y tuong: moi task = mot canh demo (data/demo_scene-*) da bi chen loi. Annotator SUA task nay trong CVAT, mot nhom KHONG dung tool (baseline),
mot nhom CO dung tool (extension QC). Reviewer TU DONG so voi gold (nhan goc truoc khi chen loi) va tra task ve neu con loi:
  - loi chen chua sua (IoU 3D co huong cua box < ACCEPT_INJECTED) hoac box ma / box trung chua xoa;
  - hoac lam hong box dung (IoU 3D co huong < ACCEPT_UNCHANGED).
So lan bi tra truoc khi duoc nhan = "so vong bi tra lai". IoU 3D lan nop DAU TIEN = "IoU truoc/sau" cua tung nhom (xem docs/PILOT.md).

  python -m cuboidqc.evaluation.pilot_kit plan   --annotators A1,A2 [--seed 1]    # data/pilot/plan.csv (can bang, ghep cap theo canh)
  python -m cuboidqc.evaluation.pilot_kit setup                                   # tao task tren CVAT local (trong project cuboid-qc-demo)
  python -m cuboidqc.evaluation.pilot_kit start  --task <ten>                     # bam gio (tuy chon)
  python -m cuboidqc.evaluation.pilot_kit review --task <ten>                     # annotator bao 'nop': reviewer tu dong cham, ghi vong
  python -m cuboidqc.evaluation.pilot_kit report                                  # pilot_log.csv + bang so sanh (pilot_metrics)

GIOI HAN (phai noi ro khi bao cao): loi la loi CHEN, khong phai loi tu nhien; reviewer la tu dong; mau rat nho; moi canh duoc lam boi hai nguoi khac nhau.
"""
import argparse
import csv
import glob
import json
import math
import os
import random
import time
from collections import defaultdict

from cuboidqc import paths
from cuboidqc.core import qc
from cuboidqc.cvat import adapter as ca

PILOT_DIR = paths.DATA / "pilot"
ACCEPT_INJECTED = 0.7      # loi chen duoc coi la da sua khi IoU 3D co huong voi gold >= 0.7
ACCEPT_UNCHANGED = 0.5     # box dung khong duoc bi lam hong: IoU 3D co huong voi gold >= 0.5
PLAN_COLS = ["task", "scene", "annotator", "group"]
ROUND_COLS = ["task", "round", "accepted", "iou3d_mean", "iou_err", "unresolved", "time"]
PILOT_ISSUES = ("LOW_LIDAR_PTS", "BAD_SIZE", "OVERLAP", "HEADING_REVERSED")      # 4 rule cua de (bo luat n2_04c)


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
    injected = []
    if os.path.exists(inj_path):
        with open(inj_path, encoding="utf-8") as f:
            injected = json.load(f)
    return restrict(neutral, injected)


def restrict(neutral, injected):
    """Bo cac loi chen ma 4 rule cua de khong kiem (vd. dich box): tra box ve points goc va xoa khoi so loi."""
    drop = [i for i in injected if i["expect_issue"] not in PILOT_ISSUES and i.get("original_points")]
    orig = {(i["track"], i["frame"]): i["original_points"] for i in drop}
    for t in neutral["tracks"]:
        for s in t["shapes"]:
            if (t["key"], s["frame"]) in orig:
                s["points"] = orig[(t["key"], s["frame"])]
    return neutral, [i for i in injected if i["expect_issue"] in PILOT_ISSUES]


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
    """Reviewer tu dong. Tra dict(accepted, iou3d_mean, bad=[{key, frame, object_id, why}], n_boxes)."""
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
    return {"accepted": not bad, "iou3d_mean": sum(ious) / len(ious) if ious else 0.0,
            "iou_err_mean": sum(ious_err) / len(ious_err) if ious_err else 1.0, "bad": bad, "n_boxes": len(ious)}


# ------------------------------------------------------------------ nhat ky vong va bao cao
def log_rounds(rows):
    """rounds.csv -> {task: {rounds_returned, iou_first, iou_final, iou_err_first, accepted, t_first}}.
    iou_* = IoU 3D tren MOI box; iou_err_* = chi tren cac box bi chen loi (nhay hon vi hau het box von dung)."""
    by = defaultdict(list)
    for r in rows:
        by[r["task"]].append(r)
    out = {}
    for task, rs in by.items():
        rs.sort(key=lambda r: int(r["round"]))
        first_ok = next((i for i, r in enumerate(rs) if r["accepted"] == "1"), None)
        out[task] = {"rounds_returned": first_ok if first_ok is not None else len(rs), "accepted": first_ok is not None,
                     "iou_first": float(rs[0]["iou3d_mean"]), "iou_final": float(rs[first_ok if first_ok is not None else -1]["iou3d_mean"]),
                     "iou_err_first": float(rs[0].get("iou_err") or rs[0]["iou3d_mean"]),
                     "iou_err_final": float(rs[first_ok if first_ok is not None else -1].get("iou_err") or rs[0]["iou3d_mean"]),
                     "t_first": float(rs[0]["time"])}
    return out


def build_log(plan_rows, round_rows, started=None, on="all"):
    """pilot_log.csv cho pilot_metrics: chi lay task DA DUOC NHAN. iou3d_mean = IoU cua LAN NOP DAU TIEN (truoc khi reviewer gop y);
    on="all": tren moi box; on="err": chi tren cac box bi chen loi."""
    stats = log_rounds(round_rows)
    started = started or {}
    out = []
    for p in plan_rows:
        s = stats.get(p["task"])
        if not s or not s["accepted"]:
            continue
        minutes = ""
        if p["task"] in started:
            minutes = round(max(0.0, (s["t_first"] - float(started[p["task"]])) / 60.0), 1)
        out.append({"task_id": p["scene"], "group": p["group"], "annotator_id": p["annotator"], "rounds_returned": s["rounds_returned"],
                    "iou3d_mean": round(s["iou_err_first" if on == "err" else "iou_first"], 4),
                    "iou_final": round(s["iou_err_final" if on == "err" else "iou_final"], 4), "minutes": minutes})
    return out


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


def cmd_plan(a):
    scenes = a.scenes.split(",") if a.scenes else _scenes()
    rows = plan(scenes, [x.strip() for x in a.annotators.split(",")], a.seed, getattr(a, "prefix", "pilot"))
    write_csv(str(PILOT_DIR / "plan.csv"), PLAN_COLS, rows)
    print("Da ghi %s (%d task, %d canh)" % (PILOT_DIR / "plan.csv", len(rows), len(scenes)))
    for who in sorted({r["annotator"] for r in rows}):
        mine = [r for r in rows if r["annotator"] == who]
        print("  %-6s %d task (%d baseline, %d tool)" % (who, len(mine), sum(r["group"] == "baseline" for r in mine), sum(r["group"] == "tool" for r in mine)))


def cmd_setup(a, client=None):
    from cuboidqc.cvat import setup as cs
    from cuboidqc.cvat.client import Client
    c = client or Client.from_env()
    rows = read_csv(str(PILOT_DIR / "plan.csv"))
    if not rows:
        raise SystemExit("Chua co plan.csv: chay `pilot_kit plan` truoc")
    project = c.find_project(cs.PROJECT_NAME)
    if not project:
        first = scene_dir(rows[0]["scene"])
        with open(os.path.join(first, "labels.json"), encoding="utf-8") as f:
            project = c.create_project(cs.PROJECT_NAME, json.load(f))
    label_ids, _ = cs.label_maps(c.labels(project_id=project["id"]))
    print("Ego pose cho server QC:", write_meta([r["scene"] for r in rows]))
    tasks = load_tasks()
    for r in rows:
        if r["task"] in tasks:
            print("Bo qua (da co):", r["task"])
            continue
        d = scene_dir(r["scene"])
        neutral, _inj = load_scene(d)
        t = c.create_task(r["task"], project["id"])
        c.upload_task_data(t["id"], [("frames.zip", cs.make_zip(os.path.join(d, "frames"), frame_prefix(r["scene"])))])
        jid = c.task_jobs(t["id"])[0]["id"]
        c.put_annotations(jid, cs.build_payload(neutral, label_ids))
        tracks = match_tracks(neutral, c.get_annotations(jid))
        tasks[r["task"]] = {"task_id": t["id"], "job_id": jid, "scene": r["scene"], "tracks": tracks}
        save_tasks(tasks)
        print("Tao %-34s -> %s" % (r["task"], c.job_url(t["id"], jid)))
    return tasks


def cmd_start(a):
    path = str(PILOT_DIR / "started.json")
    d = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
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
    rounds_path = str(PILOT_DIR / "rounds.csv")
    rows = read_csv(rounds_path)
    mine = [r for r in rows if r["task"] == a.task]
    if any(r["accepted"] == "1" for r in mine):
        raise SystemExit("Task nay da duoc nhan o vong %d: khong cham them." % min(int(r["round"]) for r in mine if r["accepted"] == "1"))
    rows.append({"task": a.task, "round": len(mine) + 1, "accepted": int(res["accepted"]), "iou3d_mean": round(res["iou3d_mean"], 4),
                 "iou_err": round(res["iou_err_mean"], 4), "unresolved": len(res["bad"]), "time": time.time()})
    write_csv(rounds_path, ROUND_COLS, rows)
    print("Vong %d: %s | IoU 3D TB %.3f (rieng box bi chen loi: %.3f) | %d box con loi" %
          (len(mine) + 1, "NHAN" if res["accepted"] else "TRA LAI", res["iou3d_mean"], res["iou_err_mean"], len(res["bad"])))
    for b in res["bad"]:
        print("   - frame %d, doi tuong #%s: %s" % (b["frame"], b["object_id"], b["why"]))
    return res


def cmd_report(a):
    plan_rows = read_csv(str(PILOT_DIR / "plan.csv"))
    sp = str(PILOT_DIR / "started.json")
    started = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
    rounds = read_csv(str(PILOT_DIR / "rounds.csv"))
    from cuboidqc.evaluation import pilot_metrics
    import sys
    for on, name, title in (("all", "pilot_log.csv", "IoU 3D tren MOI box"), ("err", "pilot_log_err.csv", "IoU 3D chi tren cac box bi chen loi")):
        log = build_log(plan_rows, rounds, started, on)
        out = str(PILOT_DIR / name)
        write_csv(out, ["task_id", "group", "annotator_id", "rounds_returned", "iou3d_mean", "iou_final", "minutes"], log)
        print("=== %s: %s (%d task da duoc nhan) ===" % (name, title, len(log)))
        if not log:
            print("Chua co task nao duoc nhan.")
            continue
        sys.argv = ["pilot_metrics", out, "--out", out.replace(".csv", "_result.md")]
        pilot_metrics.main()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--annotators", required=True, help="vd. A1,A2")
    p.add_argument("--scenes", help="vd. scene-0061,scene-0103 (mac dinh: moi data/demo_scene-*)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--prefix", default="pilot", help="tien to ten task (doi khi tao lai de khong lan voi task cu)")
    sub.add_parser("setup")
    for name in ("start", "review"):
        q = sub.add_parser(name)
        q.add_argument("--task", required=True)
    sub.add_parser("report")
    a = ap.parse_args()
    {"plan": cmd_plan, "setup": cmd_setup, "start": cmd_start, "review": cmd_review, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
