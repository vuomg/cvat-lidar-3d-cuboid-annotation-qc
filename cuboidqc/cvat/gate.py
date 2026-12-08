#!/usr/bin/env python3
"""QC gate toi thieu cho MOT job CVAT: chay 4 rule cua de (bo luat n2_04c), ra quyet dinh va bao cao HTML. CHI DOC.

  python -m cuboidqc.cvat.gate --job 55                       # ego pose: data/pilot/meta.json
  python -m cuboidqc.cvat.gate --job 42 --meta data/demo_data/meta.json --out data/gate/job42.html

Quyet dinh: PASS (khong co co va du du lieu) hoac NEED_REVIEW (reviewer xem). KHONG tu tra bai: precision cua co chua duoc do.
"""
import argparse
import html
import json

from cuboidqc import paths
from cuboidqc.cvat import check_job as cj
from cuboidqc.cvat.client import Client

PRESET = "n2_04c"


def covers(meta, names):
    """meta co ego pose cho MOI frame co ten cua job khong (ten rong = phan dem start_frame)."""
    if not meta:
        return False
    have = {f["name"] for f in meta["frames"]}
    return all(n in have for n in names if n)


def decide(res, has_pose):
    """(quyet dinh, [ly do])."""
    why = []
    if res["items"]:
        why.append("%d box bi gan co" % len(res["items"]))
    if not has_pose:
        why.append("khong du ego pose: chua kiem duoc huong nguoc")
    why += [w for w in res["warnings"] if w.startswith("Thiếu point cloud")]
    return ("NEED_REVIEW" if why else "PASS"), why


def html_report(res, decision, why, host, job_id):
    e = lambda x: html.escape(str(x), quote=True)
    rows = []
    for it in res["items"]:
        url = "%s/tasks/%s/jobs/%d?frame=%d" % (host, res.get("task_id"), job_id, it["frame"])
        who = ("track %s" % it["track_id"]) if it["kind"] == "track" else ("shape %s" % it["shape_id"])
        rows.append("<tr class='%s'><td>%s</td><td><a href='%s' target='_blank'>%d</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" %
                    (e(it["severity"]), e(it["severity"]), e(url), it["frame"], e(who), e(it["label"]),
                     e(", ".join(it["issues"])), "<br>".join(e(n) for n in it["notes"])))
    s = res["summary"]
    return ("<!doctype html><html lang='vi'><meta charset='utf-8'><title>QC job %d</title>"
            "<style>body{font:14px system-ui;margin:24px}table{border-collapse:collapse;width:100%%}td,th{border:1px solid #ccc;padding:4px 8px;"
            "text-align:left;vertical-align:top}.ERROR td:first-child{color:#b00020;font-weight:600}h1{font-size:20px}</style>"
            "<h1>Job %d: %s</h1><p>%d cuboid, %d box bi gan co. %s</p><p>Co la goi y cho reviewer, chua do do chinh xac.</p>"
            "<table><tr><th>Muc</th><th>Frame</th><th>Doi tuong</th><th>Class</th><th>Loi</th><th>Chi tiet</th></tr>%s</table></html>" %
            (job_id, job_id, e(decision), s["cuboids"], s["flagged"], e("; ".join(why)), "".join(rows)))


def run(client, job_id, meta=None):
    """(res, quyet dinh, ly do). Chi gui yeu cau GET."""
    names = cj.frame_names(client.request("GET", "/api/jobs/%d/data/meta" % job_id))
    pose = covers(meta, names)
    res = cj.run(client, job_id, None, meta if pose else None, preset=PRESET)
    decision, why = decide(res, pose)
    return res, decision, why


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--job", type=int, required=True)
    ap.add_argument("--meta", default=str(paths.DATA / "pilot" / "meta.json"), help="meta.json (ego pose theo ten frame)")
    ap.add_argument("--out", help="file HTML (mac dinh data/gate/job<N>.html)")
    args = ap.parse_args()
    try:
        with open(args.meta, encoding="utf-8") as f:
            meta = json.load(f)
    except FileNotFoundError:
        meta = None
    client = Client.from_env()
    res, decision, why = run(client, args.job, meta)
    out = args.out or str(paths.DATA / "gate" / ("job%d.html" % args.job))
    with open(paths.ensure_parent(out), "w", encoding="utf-8") as f:
        f.write(html_report(res, decision, why, client.host, args.job))
    print("Job %d: %s" % (args.job, decision))
    for w in why:
        print("  - " + w)
    print("Theo loai: %s" % json.dumps(res["summary"]["by_issue"], sort_keys=True))
    print("Bao cao  : %s" % out)


if __name__ == "__main__":
    main()
