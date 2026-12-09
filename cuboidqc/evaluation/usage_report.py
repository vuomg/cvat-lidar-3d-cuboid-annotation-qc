#!/usr/bin/env python3
"""Phan tich nhat ky thao tac cua extension (nut "Luu nhat ky"): tool yeu o dau.

Moi file CSV la mot luot lam (mot nguoi, mot job). Voi tung loai co:
  flagged   so co o LAN CHAY DAU TIEN cua luot do
  fp        so co nguoi dung danh dau "Bao nham" (con hieu luc o cuoi)
  handled   so co bien mat sau khi nguoi dung sua / xoa (chay lai khong con, hoac box bi xoa tren CVAT)
  opened    so lan nguoi dung bam vao de xem

LUU Y: day la hanh vi, khong phai do chinh xac. Co khong bi danh dau chua chac la dung (co the chua xem); co bien mat chua chac la da
sua dung (co the xoa nham). Muon do chinh xac thi phai co nguoi soat tung co.

  python -m cuboidqc.evaluation.usage_report nhat_ky_job78.csv [nhat_ky_job79.csv ...] [--out usage_report.md]
"""
import argparse
import csv
import re
import statistics
from collections import defaultdict


def read_logs(paths):
    """Doc cac file nhat ky: list dict, moi dong co them `log` (chi so file)."""
    rows = []
    for i, p in enumerate(paths):
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                r["log"] = i
                rows.append(r)
    return rows


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _run_of(row):
    m = re.search(r"run=(\d+)", row.get("detail") or "")
    return int(m.group(1)) if m else None


def summarize(rows):
    by_log = defaultdict(list)
    for r in rows:
        by_log[r["log"]].append(r)
    issues = defaultdict(lambda: {"flagged": 0, "fp": 0, "handled": 0, "opened": 0})
    secs = []
    for log_rows in by_log.values():
        first = min((_run_of(r) for r in log_rows if r["event"] == "flag" and _run_of(r) is not None), default=None)
        marked = set()
        for r in log_rows:
            e, issue = r["event"], r.get("issue") or ""
            if e == "run":
                secs.append(_num(r.get("seconds")))
            elif e == "flag" and _run_of(r) == first:
                issues[issue]["flagged"] += int(_num(r.get("n")))
            elif e in ("resolved", "prune"):
                issues[issue]["handled"] += int(_num(r.get("n")))
            elif e == "go":
                issues[issue]["opened"] += 1
            elif e in ("fp", "unfp"):
                key = (issue, r.get("class"), r.get("frame"), r.get("object_id"))
                (marked.add if e == "fp" else marked.discard)(key)
        for issue, *_ in marked:
            issues[issue]["fp"] += 1
    for v in issues.values():
        v["fp_rate"] = v["fp"] / v["flagged"] if v["flagged"] else None
        v["handled_rate"] = v["handled"] / v["flagged"] if v["flagged"] else None
    qc = {"runs": len(secs), "jobs": sum(1 for lr in by_log.values() if any(r["event"] == "run" for r in lr)),
          "total_s": sum(secs), "median_s": statistics.median(secs) if secs else None}
    return {"issues": dict(issues), "qc": qc}


def findings(s):
    """Nhan xet ngan ve cho yeu (chi goi y, can nguoi xem lai)."""
    out = []
    for issue, v in sorted(s["issues"].items()):
        if v["flagged"] < 5:
            continue
        if v["fp_rate"] is not None and v["fp_rate"] >= 0.5:
            out.append("%s: %d/%d co bi danh dau bao nham: xem lai nguong hoac tat rule." % (issue, v["fp"], v["flagged"]))
        elif v["handled_rate"] is not None and v["handled_rate"] < 0.2 and (v["fp_rate"] or 0) < 0.2:
            out.append("%s: %d co nhung chi %d duoc xu ly, it bao nham: nguoi dung khong xu ly. Hoi ly do (co kho sua, hay khong quan trong?)."
                       % (issue, v["flagged"], v["handled"]))
    return out


def fmt(s):
    pct = lambda x: "-" if x is None else "%.0f%%" % (100 * x)
    lines = ["| Loai co | Co lan dau | Bao nham | Ty le bao nham | Da xu ly | Ty le xu ly | Da bam xem |", "|---|---:|---:|---:|---:|---:|---:|"]
    for issue, v in sorted(s["issues"].items()):
        lines.append("| %s | %d | %d | %s | %d | %s | %d |" % (issue, v["flagged"], v["fp"], pct(v["fp_rate"]), v["handled"], pct(v["handled_rate"]), v["opened"]))
    q = s["qc"]
    lines += ["", "QC: %d lan chay tren %d luot lam, tong %.1f s, trung vi %s s moi lan." %
              (q["runs"], q["jobs"], q["total_s"], "-" if q["median_s"] is None else "%.1f" % q["median_s"])]
    f = findings(s)
    lines += ["", "Nhan xet (goi y):"] + (["- " + x for x in f] if f else ["- Chua thay rule nao bat thuong."])
    lines += ["", "Day la hanh vi nguoi dung, khong phai do chinh xac cua rule."]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args()
    text = fmt(summarize(read_logs(a.logs)))
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print("\nDa ghi", a.out)


if __name__ == "__main__":
    main()
