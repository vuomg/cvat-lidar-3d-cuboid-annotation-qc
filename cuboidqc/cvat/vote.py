#!/usr/bin/env python3
"""So nhan cua mot job (hoac mot canh demo) voi ket qua cua mot hay nhieu detector. CHI DOC, khong ghi gi vao CVAT.

  python -m cuboidqc.cvat.vote --job 78 --pred transfusion.json centerpoint.json voxelnext.json
  python -m cuboidqc.cvat.vote --demo data/demo_scene-0103 --pred transfusion.json     # ngoai tuyen, dem loi cay bat duoc

--pred: file ket qua chuan nuScenes (results_nusc.json). Ten file duoc dung lam ten model.
Trong nuScenes mini chi scene-0103 va scene-0916 thuoc tap val; canh khac model da hoc nen ket qua dep hon that.
"""
import argparse
import json
import os
from collections import Counter

from cuboidqc import paths
from cuboidqc.core import ensemble as en
from cuboidqc.core import qc
from cuboidqc.cvat import adapter as ca
from cuboidqc.cvat import check_job as cj

VAL_SCENES = ("scene-0103", "scene-0916")


def load_models(files):
    out = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            out.append(en.parse_submission(json.load(fh), os.path.splitext(os.path.basename(f))[0]))
    if len({m["name"] for m in out}) != len(out):
        raise ValueError("Hai file du doan trung ten")
    return out


def run(annotations, labels, frames, models, min_votes=None):
    """annotations / labels {id: ten} nhu CVAT tra ve; frames theo chi so frame, moi frame phai co ego pose va sample_token."""
    used = sorted({s["frame"] for s in annotations.get("shapes", [])} |
                  {s["frame"] for t in annotations.get("tracks", []) for s in t["shapes"]})
    if any("ego_translation" not in f for f in frames):
        raise ValueError("Thieu ego pose: khong doi duoc nhan ra toa do global de so voi model (kiem tra --meta)")
    job = ca.load_job(annotations, labels, frames)
    boxes = [{"token": a["token"], "sample": a["sample_token"], "label": job["refs"][a["token"]]["label"],
              "t": a["translation"], "size": a["size"], "yaw": qc.yaw_of(a["rotation"])} for a in job["anns_global"] or []]
    index = {f["sample_token"]: i for i, f in enumerate(frames)}
    res = en.vote(boxes, models, {frames[i]["sample_token"]: frames[i]["ego_translation"][:2] for i in range(len(frames))}, min_votes)
    for f in res["flags"]:
        ref = job["refs"][f["token"]]
        f.update(frame=ref["frame"], track_id=ref["track_id"], shape_id=ref["shape_id"], label=ref["label"])
    for m in res["missing"]:
        fr = frames[index[m["sample"]]]
        w, x, y, z = fr["ego_rotation"]
        rel = ca.rotate([w, -x, -y, -z], [m["t"][i] - fr["ego_translation"][i] for i in range(3)])
        m.update(frame=index[m["sample"]], xy_from_car=[round(rel[0], 1), round(rel[1], 1)])
    res["uncovered"] = [index[s] for s in res["uncovered"]]
    res["n_boxes"], res["n_frames_with_boxes"] = len(boxes), len(used)
    return res


def _from_demo(path):
    """Canh demo ngoai tuyen: (annotations, labels, frames, scene, [(track_id, frame) bi cay loi])."""
    from cuboidqc.cvat import setup as cs

    def load(name):
        with open(os.path.join(path, name), encoding="utf-8") as f:
            return json.load(f)

    ids = {l["name"]: i for i, l in enumerate(load("labels.json"), 1)}
    neutral, meta = load("annotations.json"), load("meta.json")
    ann = cs.build_payload(neutral, ids)
    for i, t in enumerate(ann["tracks"], 1):
        t["id"] = i
    keys = {t["key"]: i for i, t in enumerate(neutral["tracks"], 1)}
    injected = load("injected.json") if os.path.exists(os.path.join(path, "injected.json")) else []
    return (ann, {v: k for k, v in ids.items()}, meta["frames"], meta.get("scene"),
            [(keys.get(i["track"]), i["frame"]) for i in injected])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--job", type=int)
    src.add_argument("--demo", help="thu muc canh demo (ngoai tuyen)")
    ap.add_argument("--pred", nargs="+", required=True)
    ap.add_argument("--min-votes", type=int, help="mac dinh: qua nua so model")
    ap.add_argument("--meta", default=str(paths.DATA / "pilot" / "meta.json"))
    ap.add_argument("--out")
    args = ap.parse_args()
    models = load_models(args.pred)
    injected, scene = [], None
    if args.demo:
        ann, labels, frames, scene, injected = _from_demo(args.demo)
        name = os.path.basename(os.path.normpath(args.demo))
    else:
        from cuboidqc.cvat.client import Client
        from cuboidqc.server.app import QcService
        c = Client.from_env()
        with open(args.meta, encoding="utf-8") as f:
            meta = json.load(f)
        names = cj.frame_names(c.request("GET", "/api/jobs/%d/data/meta" % args.job))
        frames = QcService(None, meta, "ego", 0.5, preset="n2_04c").build_frames(names)
        scene = next((n.split("_")[0] for n in names if n.startswith("scene-")), None)
        ann = c.get_annotations(args.job)
        labels = {l["id"]: l["name"] for l in c.labels(job_id=args.job)}
        name = "job%d" % args.job
    res = run(ann, labels, frames, models, args.min_votes)
    print("%s: %d box, %d model (%s)" % (name, res["n_boxes"], len(models), ", ".join(m["name"] for m in models)))
    if scene not in VAL_SCENES:
        print("CANH BAO: %s khong thuoc tap val; model co the da hoc canh nay" % (scene or "canh khong ro"))
    if res["uncovered"]:
        print("CANH BAO: %d frame khong co trong file du doan, da bo qua" % len(res["uncovered"]))
    print("Co theo loai: %s | box co the thieu: %d" % (dict(Counter(f["kind"] for f in res["flags"])), len(res["missing"])))
    if injected:
        flagged = {(f["track_id"], f["frame"]) for f in res["flags"]}
        print("Loi cay duoc bat: %d/%d" % (sum(k in flagged for k in injected), len(injected)))
    out = args.out or str(paths.DATA / "vote" / (name + ".json"))
    with open(paths.ensure_parent(out), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("Chi tiet:", out)


if __name__ == "__main__":
    main()
