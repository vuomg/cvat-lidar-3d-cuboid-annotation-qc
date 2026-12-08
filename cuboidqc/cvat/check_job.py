#!/usr/bin/env python3
"""Chay checker tren MOT JOB CVAT that (local), CHI DOC: khong ghi gi vao CVAT.

Doc nhan, label, ten frame va point cloud cua job qua REST (chi GET), chay QcService nhu server QC, in bao cao.
Dang nhap chi qua BIEN MOI TRUONG trong terminal cua ban (CVAT_TOKEN, hoac CVAT_USER + CVAT_PASS); khong ghi ra file.

  python -m cuboidqc.cvat.check_job --list                       # liet ke job de lay so job
  python -m cuboidqc.cvat.check_job --job 12 --out data/job12.csv
  python -m cuboidqc.cvat.check_job --job 12 --meta data/demo_data/meta.json   # co ego pose: bat kiem tra huong
Neu job khong co ego pose (--meta) thi bo qua HEADING_REVERSED / IMPLAUSIBLE_MOTION theo he toa do global.
"""
import argparse
import csv
import json

from cuboidqc import paths
from cuboidqc.core import pcdio
from cuboidqc.cvat.client import Client
from cuboidqc.server.app import QcService


class JobError(RuntimeError):
    pass


def frame_names(meta):
    """Ten frame theo chi so tuyet doi (CVAT danh so frame cua job tu start_frame), giong extension/lib.js."""
    return [""] * int(meta.get("start_frame") or 0) + [f["name"] for f in meta.get("frames", [])]


def run(client, job_id, profile, meta=None, coords="ego", frame_dt=0.5, say=lambda m: None, preset=None):
    """Tra ket qua cua QcService.run (summary, items, warnings...), cong them 'task_id'. Chi gui yeu cau GET."""
    job = client.request("GET", "/api/jobs/%d" % job_id)
    dmeta = client.request("GET", "/api/jobs/%d/data/meta" % job_id)
    ann = client.get_annotations(job_id)
    labels = client.labels(job_id=job_id)
    names = frame_names(dmeta)
    svc = QcService(profile, meta, coords, frame_dt, preset=preset)
    key = "job%d" % job_id
    needed = QcService.needed_frames(ann)
    say("Job %d: %d cuboid tren %d frame, doc point cloud..." % (job_id, _count_cuboids(ann), len(needed)))
    for n, idx in enumerate(needed, 1):
        try:
            raw = client.request("GET", "/api/jobs/%d/data" % job_id,
                                 params={"type": "frame", "quality": "original", "number": idx}, expect_json=False)
            pts = pcdio.parse_pcd(raw if isinstance(raw, bytes) else bytes(raw))
        except Exception as e:                       # 404, PCD hong... : khong im lang bo qua
            raise JobError("Khong doc duoc point cloud cua frame %d: %s" % (idx, e)) from None
        svc.cache.put(key, idx, len(raw), pts)
        say("  frame %d (%d/%d): %d diem" % (idx, n, len(needed), len(pts)))
    res = svc.run({"job": key, "annotations": ann, "labels": labels, "frame_names": names, "apply": False})
    res["task_id"] = job.get("task_id")
    return res


def _count_cuboids(ann):
    n = sum(1 for s in ann.get("shapes", []) if s.get("type") == "cuboid" and not s.get("outside"))
    for t in ann.get("tracks", []):
        n += sum(1 for s in t.get("shapes", []) if s.get("type") == "cuboid" and not s.get("outside"))
    return n


def _url(client, task_id, job_id, frame):
    return "%s/tasks/%s/jobs/%d?frame=%d" % (client.host, task_id, job_id, frame)


def format_report(res, client, job_id, task_id=None, limit=60):
    task_id = task_id if task_id is not None else res.get("task_id")
    s = res["summary"]
    lines = ["Job %d: %d cuboid, %d bi co" % (job_id, s["cuboids"], s["flagged"]),
             "Theo loai: %s" % json.dumps(s["by_issue"], ensure_ascii=False, sort_keys=True),
             "Theo muc : %s" % json.dumps(s["by_severity"], ensure_ascii=False, sort_keys=True)]
    for w in res["warnings"]:
        lines.append("Canh bao : %s" % w)
    lines.append("")
    for it in res["items"][:limit]:
        who = "track %s" % it["track_id"] if it["kind"] == "track" else "shape %s" % it["shape_id"]
        lines.append("[%s] frame %d  %s (%s)  %s  cach xe %.0f m" %
                     (it["severity"], it["frame"], who, it["label"], ",".join(it["issues"]), it["dist"]))
        lines.append("    %s" % it["notes"][0])
        lines.append("    %s" % _url(client, task_id, job_id, it["frame"]))
    if len(res["items"]) > limit:
        lines.append("... con %d co nua (xem file --out)" % (len(res["items"]) - limit))
    return "\n".join(lines)


def write_csv(res, client, job_id, task_id, path):
    with open(paths.ensure_parent(path), "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["frame", "track_id", "label", "severity", "issues", "dist_m", "note", "url"])
        for it in res["items"]:
            wr.writerow([it["frame"], it["track_id"] if it["kind"] == "track" else "", it["label"], it["severity"],
                         ",".join(it["issues"]), it["dist"], " | ".join(it["notes"]),
                         _url(client, task_id, job_id, it["frame"])])


def list_jobs(client):
    return ["job %s  task %s  %s  %s" % (j["id"], j.get("task_id"), j.get("type", ""), j.get("state", ""))
            for j in client.paged("/api/jobs")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--job", type=int)
    ap.add_argument("--list", action="store_true", help="liet ke cac job")
    ap.add_argument("--profile", default=str(paths.PROFILE))
    ap.add_argument("--meta", help="meta.json (ego pose theo ten frame), tuy chon")
    ap.add_argument("--coords", choices=["ego", "global"], default="ego")
    ap.add_argument("--frame-dt", type=float, default=0.5)
    ap.add_argument("--out", help="ghi CSV")
    ap.add_argument("--limit", type=int, default=60, help="so co in ra man hinh")
    args = ap.parse_args()
    client = Client.from_env()
    if args.list:
        print("\n".join(list_jobs(client)))
        return
    if args.job is None:
        ap.error("can --job N (hoac --list)")
    meta = None
    if args.meta:
        with open(args.meta, encoding="utf-8") as f:
            meta = json.load(f)
    res = run(client, args.job, args.profile, meta, args.coords, args.frame_dt, say=print)
    print(format_report(res, client, args.job, limit=args.limit))
    if args.out:
        write_csv(res, client, args.job, res.get("task_id"), args.out)
        print("\nDa ghi %s" % args.out)


if __name__ == "__main__":
    main()
