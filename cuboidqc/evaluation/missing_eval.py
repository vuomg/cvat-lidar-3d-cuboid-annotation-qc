#!/usr/bin/env python3
"""Do kha nang tim box THIEU (MISSING_BOX) bang bo phieu detector tren cac canh pilot (data/demo_scene-*).

Cach do (khong can xoa box that): voi MOI box GT, gia su nguoi gan bo sot dung box do -> tool co bao thieu o cho do
khong (leave-one-out). Bao dong nham = de xuat du phieu tren nhan GT day du (khong ai bo sot).
GT sach = annotations.json bo box chen (dup/ghost) va tra box bi sua ve ban goc (injected.json).

Can file detections cho tung canh: <det-dir>/<scene>/<model>.json (tao bang cuboidqc.evaluation.run_detector).
  python -m cuboidqc.evaluation.missing_eval --det-dir data/detections
LUU Y: weight nuScenes cong khai duoc train tren split train; trong 8 canh pilot chi scene-0103 va scene-0916 thuoc
split val -> so do tren 6 canh con lai la lac quan (model da thay canh do luc train).
"""
import argparse
import glob
import math
import os
from collections import defaultdict

from cuboidqc import paths
from cuboidqc.core import missing as ms
from cuboidqc.evaluation import pilot_kit

VAL_SCENES = ("scene-0103", "scene-0916")
PTS_BUCKETS = ((0, 0, "0 điểm"), (1, 4, "1–4 điểm"), (5, 19, "5–19 điểm"), (20, 10 ** 9, "≥20 điểm"))


def clean_gt(neutral, injected):
    """Track GT sach: bo box chen (trung/ma), tra box bi sua (huong, kich thuoc, lech) ve ban goc."""
    drop = {r["track"] for r in injected if r["kind"] in ("duplicate_box", "ghost_box")}
    orig = {(r["track"], r["frame"]): r["original_points"] for r in injected if r.get("original_points")}
    out = []
    for t in neutral["tracks"]:
        if t["key"] in drop:
            continue
        shapes = [dict(s, points=orig.get((t["key"], s["frame"]), s["points"])) for s in t["shapes"]]
        out.append(dict(t, shapes=shapes))
    return out


def _near(c, b):
    lim = ms.COVER_DIST[ms._size(b["label"])]
    return math.hypot(c["x"] - b["x"], c["y"] - b["y"]) <= lim or ms._inside_footprint(c["x"], c["y"], b)


def judge_frame(clusters, boxes):
    """clusters: vat du phieu (da loc diem). Tra (caught[i] cho moi box GT, so bao dong nham)."""
    caught = []
    for i, b in enumerate(boxes):
        others = boxes[:i] + boxes[i + 1:]
        caught.append(any(_near(c, b) and not ms.covered(c, others) for c in clusters))
    false_alarms = sum(1 for c in clusters if not ms.covered(c, boxes))
    return caught, false_alarms


def _bucket(n):
    return next(name for lo, hi, name in PTS_BUCKETS if lo <= n <= hi)


def configs(models):
    """Tung model mot minh (>=1 phieu) va bo phieu k = 1..n tren tat ca model."""
    out = [("chỉ " + m, [m], 1) for m in models]
    if len(models) > 1:
        out += [("bỏ phiếu ≥%d/%d" % (k, len(models)), list(models), k) for k in range(1, len(models) + 1)]
    return out


def eval_scene(scene_dir, det_paths, score_min=None, min_pts=ms.MIN_PTS):
    from cuboidqc.cvat import demo as cvat_demo
    neutral, injected = pilot_kit.load_scene(scene_dir)
    tracks = clean_gt(neutral, injected)
    boxes = ms.annotated_boxes(tracks)
    names = sorted(os.listdir(os.path.join(scene_dir, "frames")))
    clouds = [cvat_demo.read_pcd(os.path.join(scene_dir, "frames", n)) for n in names]
    dets = ms.load_detections(det_paths)
    models = sorted(dets)
    gt_pts = {(f, i): ms.count_points(clouds[f], b) for f, bs in boxes.items() for i, b in enumerate(bs)}
    res = {}
    for name, use, k in configs(models):
        sub = {m: dets[m] for m in use}
        stat = {"caught": 0, "total": 0, "fa": 0, "frames": len(clouds), "by": defaultdict(lambda: [0, 0])}
        for f in range(len(clouds)):
            bs = boxes.get(f, [])
            cl = [c for c in ms.vote(sub, f, score_min) if c["votes"] >= k]
            cl = [c for c in cl if ms.count_points(clouds[f], c) >= min_pts]
            caught, fa = judge_frame(cl, bs)
            stat["fa"] += fa
            for i, (b, ok) in enumerate(zip(bs, caught)):
                stat["total"] += 1
                stat["caught"] += ok
                for key in ("label:" + b["label"], "pts:" + _bucket(gt_pts[(f, i)])):
                    stat["by"][key][0] += ok
                    stat["by"][key][1] += 1
        res[name] = stat
    return {"scene": os.path.basename(scene_dir).replace("demo_", ""), "models": models, "configs": res}


def _pct(a, b):
    return ("%.1f%%" % (100.0 * a / b)).replace(".", ",") if b else "–"


def _merge(stats):
    m = {"caught": 0, "total": 0, "fa": 0, "frames": 0, "by": defaultdict(lambda: [0, 0])}
    for s in stats:
        for k in ("caught", "total", "fa", "frames"):
            m[k] += s[k]
        for k, (a, b) in s["by"].items():
            m["by"][k][0] += a
            m["by"][k][1] += b
    return m


def _visible(stat):
    """(bat, tong) tren box GT co tu 5 diem: muc tool co the thay (box it diem hon khong du bang chung)."""
    keys = ["pts:" + name for lo, _hi, name in PTS_BUCKETS if lo >= 5]
    return sum(stat["by"][k][0] for k in keys if k in stat["by"]), sum(stat["by"][k][1] for k in keys if k in stat["by"])


def render(results, score_min, min_pts):
    names = list(results[0]["configs"])
    groups = [("Cả %d cảnh" % len(results), results),
              ("Chỉ cảnh thuộc split val (%s)" % ", ".join(VAL_SCENES), [r for r in results if r["scene"] in VAL_SCENES])]
    L = ["# Tìm box thiếu bằng bỏ phiếu của detector", "",
         "Model: %s. Ngưỡng tin cậy %s, cần ≥%d điểm (bỏ lớp sát đất) trong box đề xuất." %
         (", ".join(results[0]["models"]),
          ", ".join("%s %s" % (m, ms.threshold(score_min, m)) for m in results[0]["models"]), min_pts), "",
         "- **Bắt được**: với mỗi box GT, giả sử người gán bỏ sót đúng box đó, tool có báo thiếu ở chỗ đó không.",
         "- **Báo nhầm**: đề xuất đủ phiếu trên nhãn GT đầy đủ (không ai bỏ sót), tính trên 100 frame.",
         "- Weight công khai train trên split train của nuScenes; chỉ %s thuộc split val. Số trên các cảnh train là lạc quan."
         % " và ".join(VAL_SCENES),
         "- **Server QC dùng**: %s, mức Cảnh báo (không chặn nộp)." %
         ("mọi model cùng thấy (dòng cuối mỗi bảng)" if ms.MIN_VOTES >= len(results[0]["models"])
          else "≥%d model" % ms.MIN_VOTES), ""]
    for title, rs in groups:
        if not rs:
            continue
        L += ["## " + title, "", "| Cấu hình | Bắt được: box ≥5 điểm | Bắt được: mọi box | Báo nhầm / 100 frame |",
              "|---|---|---|---|"]
        for n in names:
            m = _merge([r["configs"][n] for r in rs])
            a5, b5 = _visible(m)
            L.append("| %s | %d/%d (%s) | %d/%d (%s) | %s |" % (n, a5, b5, _pct(a5, b5), m["caught"], m["total"],
                                                              _pct(m["caught"], m["total"]),
                                                              ("%.1f" % (100.0 * m["fa"] / max(m["frames"], 1))).replace(".", ",")))
        L.append("")
    best = names[-1]
    m = _merge([r["configs"][best] for r in results])
    L += ["## Chi tiết theo nhóm (%s, cả %d cảnh)" % (best, len(results)), "", "| Nhóm | Bắt được |", "|---|---|"]
    for k in sorted(m["by"]):
        a, b = m["by"][k]
        L.append("| %s | %d/%d (%s) |" % (k.split(":", 1)[1], a, b, _pct(a, b)))
    L += ["", "## Theo cảnh (%s)" % best, "", "| Cảnh | Bắt được | Báo nhầm |", "|---|---|---|"]
    for r in results:
        s = r["configs"][best]
        L.append("| %s | %d/%d (%s) | %d |" % (r["scene"], s["caught"], s["total"], _pct(s["caught"], s["total"]), s["fa"]))
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenes", nargs="*", help="thu muc canh (mac dinh data/demo_scene-*)")
    ap.add_argument("--det-dir", default=os.path.join(paths.DATA, "detections"))
    ap.add_argument("--score-min", type=float, default=None, help="nguong chung cho moi model (mac dinh: missing.MODEL_SCORE_MIN)")
    ap.add_argument("--min-pts", type=int, default=ms.MIN_PTS)
    ap.add_argument("--out", default=os.path.join(paths.REPORTS, "missing_box.md"))
    args = ap.parse_args()
    scenes = args.scenes or sorted(glob.glob(os.path.join(paths.DATA, "demo_scene-*")))
    results = []
    for sd in scenes:
        scene = os.path.basename(sd).replace("demo_", "")
        det_paths = sorted(glob.glob(os.path.join(args.det_dir, scene, "*.json")))
        if not det_paths:
            print("bo qua %s: chua co detections trong %s" % (scene, os.path.join(args.det_dir, scene)))
            continue
        results.append(eval_scene(sd, det_paths, args.score_min, args.min_pts))
        print("xong", scene)
    if not results:
        raise SystemExit("khong co canh nao co detections; chay cuboidqc.evaluation.run_detector truoc")
    text = render(results, args.score_min, args.min_pts)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
