#!/usr/bin/env python3
"""Phan tich QC cho mot job CVAT 3D (CHI DOC): chay cac checker tren nhan + point cloud, tra danh sach co va goi y sua.
Dung boi server QC (extension) va cac test. Khong ghi gi vao CVAT: nguoi lam tu sua trong CVAT."""
from cuboidqc.core import boxfit as boxfit
from cuboidqc.cvat import adapter as ca
from cuboidqc.core import fixes as fixes
from cuboidqc.core import qc as qc
from cuboidqc.core import qcprofile as qcprofile

SEV_ORDER = {"ERROR": 0, "WARNING": 1, "INFO": 2}


# ------------------------------------------------------------------ phan tich (thuan, khong can CVAT)
def analyze_job(annotations, labels_by_id, frames, points_by_frame, profile, convention=None):
    """Chay toan bo checker tren annotation cua mot job.

    points_by_frame : {frame_index: mang Nx3 (he ego)} hoac callable(frame_index)
    profile         : dict / duong dan profile.json (qcprofile)
    Tra dict: rows, sugg ({(token, issue): fix, da doi sang he ego}), job (ket qua cvat_adapter.load_job)
    """
    job = ca.load_job(annotations, labels_by_id, frames, convention=convention)
    ranges, expect, medians = qcprofile.load(profile)
    if qc.SIZE_SOURCE == "guideline":               # sua configs/guideline.json co hieu luc ngay, khong can sinh lai profile
        for cat, (_dims, src) in list(ranges.items()):
            g = qc.guideline.size_range_wlh(cat)
            if g and src == "guideline":            # chi doi class ma profile von lay tu guideline (profile nuScenes giu nguyen)
                ranges[cat] = (g, "guideline")
    frame_of = {f.get("sample_token", "frame%d" % i): i for i, f in enumerate(frames)}
    get_pts = points_by_frame if callable(points_by_frame) else points_by_frame.get
    cache = {}

    def points_fn(sample_token):
        i = frame_of.get(sample_token)
        if i is None:
            return None
        if i not in cache:
            cache[i] = get_pts(i)
        return cache[i]

    for a in job["anns"]:                       # so diem LiDAR that trong tung box (he ego)
        P = points_fn(a["sample_token"])
        if P is not None:
            a["num_lidar_pts"] = boxfit.count_in_box(P, a)
    rows, ctx = qc.analyze(job["anns"], job["cats"], job["vis"], dist=job["dist"], sample_ts=job["sample_ts"],
                           ranges=ranges, expect=expect, anns_motion=job["anns_global"], points_fn=points_fn,
                           motion_valid=job["anns_global"] is not None)
    sugg = fixes.build_suggestions(ctx, medians=medians)
    by_tok = {a["token"]: a for a in job["anns"]}
    # HEADING: ctx['headings'] tinh tren he global -> sinh lai goi y tren he ego (CVAT dung he ego)
    ego_yaw = {i: qc.yaw_of(f["ego_rotation"]) for i, f in enumerate(frames) if "ego_rotation" in f}
    for a_g, _cat, _sev, diff, _speed, vel_yaw in ctx["headings"]:
        a = by_tok[a_g["token"]]
        fr = job["refs"][a["token"]]["frame"]
        sugg[(a["token"], "HEADING_REVERSED")] = fixes.fix_heading(a, diff, vel_yaw - ego_yaw.get(fr, 0.0))
    # BAD_SIZE: neu track du frame nhat quan thi dung kich thuoc cua CHINH track (chinh xac hon trung vi class)
    by_inst = {}
    for a in job["anns"]:
        by_inst.setdefault(a["instance_token"], []).append(a)
    for (tok, issue), _fx in list(sugg.items()):
        if issue != "BAD_SIZE":
            continue
        a = by_tok[tok]
        better = fixes.fix_size_by_track(a, [x for x in by_inst[a["instance_token"]] if x is not a])
        if better:
            sugg[(tok, issue)] = better
    for r in rows:                              # LOW_LIDAR_PTS: chi goi y kiem tra thu cong (BOX_OFFSET lo phan dich box)
        if r[3] == "LOW_LIDAR_PTS" and r[4] != "INFO":
            sugg[(r[1], "LOW_LIDAR_PTS")] = fixes.fix_lidar(by_tok[r[1]], None)
    off = qc.DISABLED_CHECKS
    rows = [r for r in rows if r[1] in job["refs"] and r[3] not in off]
    rows.sort(key=lambda r: (SEV_ORDER[r[4]], r[3], r[1]))
    return {"rows": rows, "sugg": sugg, "job": job, "ground_stats": ctx.get("ground_stats")}


def summarize(result):
    """{token: {"issues": [...], "severity": ERROR|WARNING, "notes": [...]}} cho cac cuboid bi co (bo INFO)."""
    out = {}
    for _s, tok, cat, issue, sev, detail in result["rows"]:
        if sev == "INFO":
            continue
        d = out.setdefault(tok, {"issues": [], "severity": sev, "notes": []})
        if issue not in d["issues"]:
            d["issues"].append(issue)
        d["notes"].append("%s: %s" % (issue, detail))
        if SEV_ORDER[sev] < SEV_ORDER[d["severity"]]:
            d["severity"] = sev
    return out
