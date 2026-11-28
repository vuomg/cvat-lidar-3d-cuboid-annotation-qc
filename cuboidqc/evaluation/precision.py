#!/usr/bin/env python3
"""Uoc luong precision THAT tu decisions.csv (nguoi duyet bam Loi that / Bao nham / Bo qua) tren mau cua review_sample.py.

  - Moi tang (loai loi x muc do): precision = yes / (yes + no), khoang tin cay Wilson 95%. 'Bo qua' khong tinh.
  - Tong the: trung binh co trong so theo SO CO CUA TANG TRONG TOAN BO bao cao (khong theo so da duyet).
  - Tang chua co quyet dinh nao duoc bao cao rieng va khong nam trong con so tong; 'coverage' cho biet con so tong
    phu bao nhieu phan tram so co.

  python -m cuboidqc.evaluation.precision --decisions decisions.csv --meta data/review_sample_meta.json
"""
import argparse
import csv
import json
import math
from collections import defaultdict

from cuboidqc import paths

Z = 1.96


def wilson(k, n, z=Z):
    """Khoang tin cay Wilson cho ty le k/n; None neu n == 0."""
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    lo = 0.0 if k == 0 else max(0.0, centre - half)
    hi = 1.0 if k == n else min(1.0, centre + half)
    return lo, hi


def read_decisions(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def estimate(decisions, population):
    counts = defaultdict(lambda: {"yes": 0, "no": 0, "skip": 0})
    for d in decisions:
        key = "%s|%s" % (d["issue"], d["severity"])
        if key not in population:
            raise ValueError("Tang %r khong co trong meta (khac bao cao da lay mau?)" % key)
        counts[key][d["decision"]] += 1
    strata, missing = {}, []
    num = den_all = den_seen = var = 0.0
    n_decided = 0
    for key, size in sorted(population.items()):
        c = counts.get(key, {"yes": 0, "no": 0, "skip": 0})
        n = c["yes"] + c["no"]
        den_all += size
        entry = dict(c, population=size, precision=None, lo=None, hi=None)
        if n:
            entry["precision"] = c["yes"] / n
            entry["lo"], entry["hi"] = wilson(c["yes"], n)
            den_seen += size
            num += size * entry["precision"]
            n_decided += n
        else:
            missing.append(key)
        strata[key] = entry
    overall = {"precision": None, "lo": None, "hi": None, "coverage": den_seen / den_all if den_all else 0.0,
               "n_decided": n_decided}
    if den_seen:
        p = num / den_seen
        for key, e in strata.items():
            n = e["yes"] + e["no"]
            if n:
                pt = (e["yes"] + 1) / (n + 2)            # Agresti-Coull: tranh phuong sai 0 khi 0% hoac 100%
                var += (e["population"] / den_seen) ** 2 * pt * (1 - pt) / n
        half = Z * math.sqrt(var)
        overall.update(precision=p, lo=max(0.0, p - half), hi=min(1.0, p + half))
    return {"strata": strata, "missing": missing, "overall": overall}


def _pct(x):
    return "n/a" if x is None else "%.0f%%" % (100 * x)


def render(est):
    o = est["overall"]
    lines = ["# Precision that (tu nguoi duyet)", "",
             "Khoang tin cay 95%% (Wilson cho tung tang; xap xi chuan cho tong the). Bo qua khong tinh. Da quyet dinh: %d co." %
             o["n_decided"], "",
             "**Tong the (co trong so theo so co): %s [%s - %s]**, phu %s so co (chi cac tang da duyet)." %
             (_pct(o["precision"]), _pct(o["lo"]), _pct(o["hi"]), _pct(o["coverage"])), "",
             "| Tang | So co | Loi that | Bao nham | Bo qua | Precision | 95% CI |", "|---|---|---|---|---|---|---|"]
    for key, e in est["strata"].items():
        lines.append("| %s | %d | %d | %d | %d | %s | %s - %s |" % (
            key, e["population"], e["yes"], e["no"], e["skip"], _pct(e["precision"]), _pct(e["lo"]), _pct(e["hi"])))
    if est["missing"]:
        lines += ["", "Tang chua duyet duoc con nao (khong nam trong con so tong): %s" % ", ".join(est["missing"])]
    lines += ["", "Luu y: 'Loi that' la y kien cua nguoi duyet, khong phai chuan tuyet doi; mau nho cho khoang tin cay rong."]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--meta", default=str(paths.DATA / "review_sample_meta.json"))
    ap.add_argument("--out")
    args = ap.parse_args()
    with open(args.meta, encoding="utf-8") as f:
        meta = json.load(f)
    text = render(estimate(read_decisions(args.decisions), meta["population"]))
    if args.out:
        with open(paths.ensure_parent(args.out), "w", encoding="utf-8") as f:
            f.write(text)
    print(text)


if __name__ == "__main__":
    main()
