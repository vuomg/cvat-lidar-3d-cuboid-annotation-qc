#!/usr/bin/env python3
"""Lay mau NGAU NHIEN CO PHAN TANG cac co de nguoi duyet, de do precision that (xem precision.py).

Viewer chi lay N co dau tien nen thien lech; muon uoc luong precision phai duyet mot mau ngau nhien, moi tang
(loai loi x muc do) du lon de co khoang tin cay. INFO (bi che) khong tinh la loi nen khong lay.

  python -m cuboidqc.evaluation.review_sample --report data/report.csv --n 100
  python -m cuboidqc.viewer.build --dataroot <nuScenes> --report data/report.csv --only data/review_sample.csv
  (LUU Y: --report cua viewer la file DAU RA cua lan chay QC, khong phai mau; mau di qua --only)
  (nguoi duyet bam Loi that / Bao nham / Bo qua, xuat decisions.csv)
  python -m cuboidqc.evaluation.precision --decisions decisions.csv --meta data/review_sample_meta.json
"""
import argparse
import csv
import json
import random
from collections import defaultdict

from cuboidqc import paths

COLUMNS = ["sample_token", "annotation_token", "category", "issue", "severity", "detail"]


def stratum(row):
    return "%s|%s" % (row["issue"], row["severity"])


def allocate(population, n):
    """Chia n suat cho cac tang: chia deu, tang nho hon phan chia thi lay het, phan du chia lai cho tang con lai."""
    quota, active, remaining = {}, sorted(population), n
    while active and remaining > 0:
        share = remaining // len(active)
        capped = [k for k in active if population[k] <= share]
        if not capped:
            break
        for k in capped:
            quota[k] = population[k]
            remaining -= population[k]
        active = [k for k in active if k not in capped]
    if active and remaining > 0:
        base, extra = divmod(remaining, len(active))
        for i, k in enumerate(active):
            quota[k] = min(population[k], base + (1 if i < extra else 0))
    return quota


def sample(rows, n, seed=0):
    """Tra (cac dong da chon, meta). Khong lay INFO."""
    by = defaultdict(list)
    for r in rows:
        if r["severity"] != "INFO":
            by[stratum(r)].append(r)
    population = {k: len(v) for k, v in by.items()}
    quota = allocate(population, n)
    rng = random.Random(seed)
    chosen = []
    for k in sorted(by):
        chosen += rng.sample(by[k], quota.get(k, 0))
    rng.shuffle(chosen)                  # tron de nguoi duyet khong bi dan dat theo tung loai
    meta = {"n": len(chosen), "seed": seed, "population": population,
            "sampled": {k: quota[k] for k in sorted(quota) if quota[k] > 0}}
    return chosen, meta


def read_report(path):
    """Doc bao cao QC va GOP nhu viewer (mot co moi (box, loi); muc nang nhat; bo INFO), de tang khop decisions.csv."""
    from cuboidqc.viewer.build import merge_rows
    with open(path, encoding="utf-8-sig", newline="") as f:
        raw = [tuple(r[c] for c in COLUMNS) for r in csv.DictReader(f)]
    return [dict(zip(COLUMNS, m)) for m in merge_rows(raw)]


def write(chosen, meta, csv_path, meta_path):
    with open(paths.ensure_parent(csv_path), "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        wr.writeheader()
        wr.writerows(chosen)
    with open(paths.ensure_parent(meta_path), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--report", default=str(paths.DATA / "report.csv"))
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(paths.DATA / "review_sample.csv"))
    ap.add_argument("--meta", default=str(paths.DATA / "review_sample_meta.json"))
    args = ap.parse_args()
    chosen, meta = sample(read_report(args.report), args.n, args.seed)
    write(chosen, meta, args.out, args.meta)
    print("Da lay %d co tu %d tang -> %s" % (len(chosen), len(meta["sampled"]), args.out))
    for k, q in meta["sampled"].items():
        print("  %-28s %4d / %d" % (k, q, meta["population"][k]))


if __name__ == "__main__":
    main()
