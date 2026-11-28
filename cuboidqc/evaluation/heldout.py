#!/usr/bin/env python3
"""Danh gia held-out: profile (khoang kich thuoc, so diem ky vong theo class/khoang cach) chi tinh tu scene TRAIN,
roi do tren scene TEST khong tham gia tinh profile (cross-validation theo scene).

Muc dich: cach danh gia truoc day tinh profile tu chinh du lieu duoc danh gia ("trong mau"), nen BAD_SIZE va
LOW_LIDAR_PTS co the lac quan. Bao cao nay so hai che do tren cung cac box test:
  - trong mau : profile tinh tu TAT CA scene (nhu cach cu)
  - held-out  : profile chi tu scene train
Chi hai checker phu thuoc profile (BAD_SIZE, LOW_LIDAR_PTS) bi anh huong; OVERLAP / HEADING_REVERSED /
BOX_OFFSET khong dung profile nen khong dua vao day.

  python -m cuboidqc.evaluation.heldout --dataroot V:\\data\\nuscenes --version v1.0-mini --k 5
"""
import argparse
import random
from collections import namedtuple

from cuboidqc import paths
from cuboidqc.core import qc as qc

Data = namedtuple("Data", "anns cats scenes vis dist")   # song song: anns[i] <-> cats[i] <-> scenes[i]

ISSUES = ("BAD_SIZE", "LOW_LIDAR_PTS")
SIZE_FACTORS = (1.0, 1.15, 1.3, 1.6, 2.0, 0.7, 0.5)      # 1.0 la doi chung: khong chen gi thi khong duoc bat
LIDAR_KEEP = (("giu 50% diem", 0.5), ("giu 25% diem", 0.25), ("0 diem", 0.0))
MAX_PER_LEVEL = 200


def make_folds(scenes, k):
    """Chia deterministic danh sach scene thanh k nhom (khong phu thuoc thu tu dau vao)."""
    scenes = sorted(set(scenes))
    if k < 2 or k > len(scenes):
        raise ValueError("k phai nam trong [2, so scene=%d], nhan %d" % (len(scenes), k))
    folds = [[] for _ in range(k)]
    for i, s in enumerate(scenes):
        folds[i % k].append(s)
    return folds


def fold_tables(data, train):
    """(ranges, expect) tinh CHI tu cac box thuoc scene trong `train`."""
    idx = [i for i, s in enumerate(data.scenes) if s in train]
    anns = [data.anns[i] for i in idx]
    cats = [data.cats[i] for i in idx]
    ranges = qc.build_size_ranges([(c, a["size"][0], a["size"][1], a["size"][2], a.get("instance_token", a["token"]))
                                    for c, a in zip(cats, anns)])
    expect = qc.build_pts_expect(anns, cats, data.dist, data.vis)
    return ranges, expect


def _size_flag(cat, size, ranges):
    return bool(qc.check_size(cat, size, ranges))


def _lidar_flag(a, cat, data, expect):
    res = qc.check_lidar(a, cat, data.dist, data.vis, expect)
    return bool(res) and res[0] in ("ERROR", "WARNING")


def _well_visible(a, data):
    return str(data.vis.get(a.get("visibility_token"), "")) in qc.WELL_VISIBLE


def _recall(data, test_idx, tables, rng_seed):
    """{nhan: (so bat duoc, tong)} khi chen loi vao cac box test (khong sua `data`)."""
    ranges, expect = tables
    out = {}
    rng = random.Random(rng_seed)
    pool = list(test_idx)
    sized = rng.sample(pool, min(MAX_PER_LEVEL, len(pool)))
    for f in SIZE_FACTORS:
        hit = sum(1 for i in sized
                  if _size_flag(data.cats[i], [v * f for v in data.anns[i]["size"]], ranges))
        out["BAD_SIZE x%s" % f] = (hit, len(sized))
    eligible = [i for i in pool if _well_visible(data.anns[i], data) and data.anns[i].get("num_lidar_pts")
                and data.anns[i]["token"] in data.dist]
    picked = rng.sample(eligible, min(MAX_PER_LEVEL, len(eligible)))
    for label, keep in LIDAR_KEEP:
        hit = 0
        for i in picked:
            a = dict(data.anns[i], num_lidar_pts=int(data.anns[i]["num_lidar_pts"] * keep))
            hit += _lidar_flag(a, data.cats[i], data, expect)
        out["LOW_LIDAR_PTS " + label] = (hit, len(picked))
    return out


def evaluate_fold(data, train, test, seed=0):
    train, test = set(train), set(test)
    test_idx = [i for i, s in enumerate(data.scenes) if s in test]
    modes = {"in_sample": fold_tables(data, set(data.scenes)),      # nhu cach cu: profile co ca scene test
             "held_out": fold_tables(data, train)}
    res = {"train": sorted(train), "test": sorted(test), "n_test": len(test_idx), "flags": {}, "recall": {},
           "by_class": {}}
    for mode, (ranges, expect) in modes.items():
        res["flags"][mode] = {
            "BAD_SIZE": sum(_size_flag(data.cats[i], data.anns[i]["size"], ranges) for i in test_idx),
            "LOW_LIDAR_PTS": sum(_lidar_flag(data.anns[i], data.cats[i], data, expect) for i in test_idx)}
        res["recall"][mode] = _recall(data, test_idx, (ranges, expect), seed)
    ranges = modes["held_out"][0]
    for i in test_idx:                                  # BAD_SIZE held-out theo class: (bi co, tong)
        c = data.cats[i]
        hit, n = res["by_class"].get(c, (0, 0))
        res["by_class"][c] = (hit + _size_flag(c, data.anns[i]["size"], ranges), n + 1)
    return res


def cross_validate(data, k=5, seed=0):
    scenes = sorted(set(data.scenes))
    folds = []
    for test in make_folds(scenes, k):
        train = [s for s in scenes if s not in test]
        folds.append(evaluate_fold(data, train, test, seed))
    total = {"n_test": sum(f["n_test"] for f in folds),
             "flags": {m: {i: sum(f["flags"][m][i] for f in folds) for i in ISSUES}
                       for m in ("in_sample", "held_out")},
             "recall": {}, "by_class": {}}
    for f in folds:
        for c, (h, n) in f["by_class"].items():
            h0, n0 = total["by_class"].get(c, (0, 0))
            total["by_class"][c] = (h0 + h, n0 + n)
    for m in ("in_sample", "held_out"):
        labels = folds[0]["recall"][m].keys()
        total["recall"][m] = {lb: (sum(f["recall"][m][lb][0] for f in folds),
                                   sum(f["recall"][m][lb][1] for f in folds)) for lb in labels}
    return {"k": k, "scenes": scenes, "folds": folds, "total": total}


def _pct(a, b):
    return "%.0f%%" % (100.0 * a / b) if b else "n/a"


def render(res):
    t = res["total"]
    lines = ["# Danh gia held-out (cross-validation theo scene)", "",
             "- %d scene, %d fold; moi box test dung dung mot lan (tong %d box)." % (len(res["scenes"]), res["k"], t["n_test"]),
             "- **trong mau**: profile tinh tu tat ca scene (nhu danh gia truoc day). **held-out**: profile chi tu scene train.",
             "- Class co it hon %d box hoac it hon %d vat the (track) khac nhau dung khoang dinh san (prior) thay vi thong ke." %
             (qc.MIN_SAMPLES_FOR_STATS, qc.MIN_TRACKS_FOR_STATS),
             "- Chi BAD_SIZE va LOW_LIDAR_PTS phu thuoc profile; ba checker con lai khong bi anh huong.", "",
             "## Co tren nhan goc (cang nhieu co hon khi held-out = trong mau da che bot bat thuong)", "",
             "| Checker | trong mau | held-out | chenh |", "|---|---|---|---|"]
    for i in ISSUES:
        a, b = t["flags"]["in_sample"][i], t["flags"]["held_out"][i]
        lines.append("| %s | %d (%s) | %d (%s) | %+d |" % (i, a, _pct(a, t["n_test"]), b, _pct(b, t["n_test"]), b - a))
    lines += ["", "## BAD_SIZE held-out theo class (class it vat the that thuong bi co nhieu)", "",
              "| Class | Bi co | So box | Ty le |", "|---|---|---|---|"]
    for c, (h, n) in sorted(t["by_class"].items(), key=lambda kv: -kv[1][0])[:10]:
        lines.append("| %s | %d | %d | %s |" % (c, h, n, _pct(h, n)))
    lines += ["", "## Recall tren loi tu chen", "", "| Muc loi | trong mau | held-out |", "|---|---|---|"]
    for lb, (h, n) in t["recall"]["in_sample"].items():
        h2, n2 = t["recall"]["held_out"][lb]
        lines.append("| %s | %s (%d/%d) | %s (%d/%d) |" % (lb, _pct(h, n), h, n, _pct(h2, n2), h2, n2))
    lines += ["", "## Tung fold", "", "| Test scene | So box | BAD_SIZE (trong mau / held-out) | LOW_LIDAR_PTS (trong mau / held-out) |",
              "|---|---|---|---|"]
    for f in res["folds"]:
        lines.append("| %s | %d | %d / %d | %d / %d |" % (
            ", ".join(f["test"]), f["n_test"], f["flags"]["in_sample"]["BAD_SIZE"], f["flags"]["held_out"]["BAD_SIZE"],
            f["flags"]["in_sample"]["LOW_LIDAR_PTS"], f["flags"]["held_out"]["LOW_LIDAR_PTS"]))
    lines.append("")
    return "\n".join(lines)


def load_nuscenes(root, version):
    """Doc nuScenes thanh Data (cats la ten category goc, giong qc.run)."""
    categories = {c["token"]: c["name"] for c in qc.load_table(root, version, "category")}
    inst = {i["token"]: categories.get(i["category_token"], "unknown") for i in qc.load_table(root, version, "instance")}
    anns = qc.load_table(root, version, "sample_annotation")
    sample_scene = {s["token"]: s["scene_token"] for s in qc.load_table(root, version, "sample")}
    vis = {v["token"]: v.get("level", v["token"]) for v in qc.load_table(root, version, "visibility")}
    return Data(anns=anns, cats=[inst.get(a["instance_token"], "unknown") for a in anns],
                scenes=[sample_scene[a["sample_token"]] for a in anns], vis=vis,
                dist=qc.load_distances(root, version, anns))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--dataroot", required=True)
    ap.add_argument("--version", default="v1.0-mini")
    ap.add_argument("--k", type=int, default=5, help="so fold (5 fold = moi lan 2 scene la test, 8 scene la train)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(paths.REPORTS / "heldout_report.md"))
    args = ap.parse_args()
    qc.SIZE_SOURCE = "data"     # held-out chi co y nghia voi khoang kich thuoc TINH TU DU LIEU; bang guideline khong phu thuoc du lieu
    text = render(cross_validate(load_nuscenes(args.dataroot, args.version), args.k, args.seed))
    with open(paths.ensure_parent(args.out), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
