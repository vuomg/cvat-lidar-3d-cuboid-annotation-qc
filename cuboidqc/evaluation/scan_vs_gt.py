#!/usr/bin/env python3
"""Demo: tool QC quet cac canh pilot nuScenes roi doi chieu voi dap an loi chen (GT = injected.json / injected.key).

Chay DUNG duong phan tich ma extension goi (QcService.run cua server QC, bo luat mac dinh n2_04c, point cloud that cua
tung frame), khong can CVAT. Voi moi loi chen: tool co gan co box do khong, co dung loai loi ky vong khong.
Voi cac co con lai (tren box nuScenes goc, khong chen gi): liet ke rieng, vi GT nuScenes co the co loi that
nen day la can DUOI cua do chinh xac.

  python -m cuboidqc.evaluation.scan_vs_gt                       # 8 canh data/demo_scene-*
  python -m cuboidqc.evaluation.scan_vs_gt --scenes data/demo_scene-0103 --csv data/scan_vs_gt.csv
Ghi: docs/reports/scan_vs_gt.md (bao cao), data/scan_vs_gt.csv (tung box), data/scan_vs_gt.html (xem theo frame nhu video).
"""
import argparse
import csv
import glob
import json
import os
import time
from collections import Counter

from cuboidqc import paths
from cuboidqc.evaluation import pilot_kit

TOPIC_ISSUES = ("LOW_LIDAR_PTS", "BAD_SIZE", "OVERLAP", "HEADING_REVERSED")    # 4 kiem tra cua de N2-04C
CAUGHT, CAUGHT_PARTNER, OTHER, MISSED = "bat dung", "bat qua box bi trung", "co, khac loai", "bo sot"
KIND_VI = {"heading_flip": "Hướng ngược 180°", "size_car": "Kích thước sai (xe)", "size_pedestrian": "Kích thước sai (người)",
           "offset_car": "Box lệch vị trí (xe)", "offset_pedestrian": "Box lệch vị trí (người)",
           "duplicate_box": "Box trùng", "ghost_box": "Box ma (không có điểm)"}
STATUS_VI = {CAUGHT: "✅ bắt đúng", CAUGHT_PARTNER: "✅ bắt (cờ ở box gốc bị trùng)", OTHER: "⚠️ có cờ, khác loại",
             MISSED: "❌ bỏ sót"}


def _partner(flags, center, dup_key, frame, exclude, max_dist=3.0):
    """Box goc bi box trung chen de len: box co co OVERLAP, cung frame, gan box trung nhat (<= max_dist m)."""
    best, best_d = None, max_dist
    for k, iss in flags.items():
        if k[1] != frame or k == dup_key or k in exclude or "OVERLAP" not in iss or k not in center:
            continue
        d = sum((a - b) ** 2 for a, b in zip(center[k], center[dup_key])) ** 0.5
        if d <= best_d:
            best, best_d = k, d
    return best


def compare(neutral, injected, items):
    """Doi chieu cac co cua tool (items tu /qc, track_id = thu tu track + 1) voi danh sach loi chen.

    Tra dict:
      rows    : moi loi chen 1 dong {kind, expect, track, frame, label, note, found, status}
      extra   : co tren box KHONG bi chen loi va khong phai box goc bi trung [{track, frame, label, issues}]
      partner : so box goc bi box trung de len (co OVERLAP do loi chen gay ra, khong tinh la co thua)
      flags   : {(track, frame): [issue,...]} moi co tool gan; partners: tap (track, frame) box goc bi trung
    """
    keys = [t["key"] for t in neutral["tracks"]]
    label_of = {t["key"]: t["label"] for t in neutral["tracks"]}
    center = {(t["key"], s["frame"]): s["points"][:3] for t in neutral["tracks"] for s in t["shapes"] if not s["outside"]}
    flags = {}
    for it in items:
        k = (keys[it["track_id"] - 1], it["frame"])
        flags.setdefault(k, set()).update(it["issues"])
    injected_keys = {(i["track"], i["frame"]) for i in injected}
    rows, partners = [], set()
    for i in injected:
        k = (i["track"], i["frame"])
        found = flags.get(k, set())
        status = CAUGHT if i["expect_issue"] in found else (OTHER if found else MISSED)
        if i["kind"] == "duplicate_box" and k in center:
            p = _partner(flags, center, k, i["frame"], injected_keys)
            if p:
                partners.add(p)
                if status != CAUGHT:          # co nam o box goc: nguoi duyet van duoc dan toi dung cap box trung
                    status = CAUGHT_PARTNER
        rows.append({"kind": i["kind"], "expect": i["expect_issue"], "track": i["track"], "frame": i["frame"],
                     "label": label_of.get(i["track"], ""), "note": i.get("note", ""), "found": sorted(found), "status": status})
    extra = [{"track": k[0], "frame": k[1], "label": label_of.get(k[0], ""), "issues": sorted(iss)}
             for k, iss in sorted(flags.items()) if k not in injected_keys and k not in partners]
    return {"rows": rows, "extra": extra, "partner": len(partners), "flagged": len(flags),
            "flags": {k: sorted(v) for k, v in flags.items()}, "partners": partners}


def scan_scene(scene_dir, preset="n2_04c", views=False):
    """Chay server QC (trong tien trinh, khong mo cong) tren mot canh pilot; tra ket qua compare() + so lieu chung.
    views=True: them du lieu ve cho ban HTML (anh tung loi chen + trinh phat theo frame)."""
    from cuboidqc.cvat import demo as cvat_demo
    from cuboidqc.cvat import setup as cs
    from cuboidqc.server import app as qs

    neutral, injected = pilot_kit.load_scene(scene_dir)
    with open(os.path.join(scene_dir, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    with open(os.path.join(scene_dir, "labels.json"), encoding="utf-8") as f:
        labels_spec = json.load(f)
    label_ids = {l["name"]: n + 1 for n, l in enumerate(labels_spec)}
    labels = [{"id": label_ids[l["name"]], "name": l["name"]} for l in labels_spec]
    ann = cs.build_payload(neutral, label_ids)
    for n, t in enumerate(ann["tracks"]):
        t["id"] = n + 1
    svc = qs.QcService(None, meta, preset=preset)          # rules_file=None: khong doc luat da chinh tay, dung dung bo luat
    names = [f["name"] for f in meta["frames"]]
    clouds = [cvat_demo.read_pcd(os.path.join(scene_dir, "frames", name)) for name in names]
    for n, pts in enumerate(clouds):
        svc.cache.put("scan", n, pts.nbytes, pts)
    t0 = time.perf_counter()
    res = svc.run({"job": "scan", "annotations": ann, "labels": labels, "frame_names": names})
    secs = time.perf_counter() - t0
    if res.get("missing_frames"):
        raise RuntimeError("%s: thieu point cloud frame %s" % (scene_dir, res["missing_frames"]))
    out = compare(neutral, injected, res["items"])
    n_boxes = sum(1 for t in neutral["tracks"] for s in t["shapes"] if not s["outside"])
    out.update(scene=os.path.basename(scene_dir).replace("demo_scene-", "scene-"), frames=len(names),
               tracks=len(neutral["tracks"]), boxes=n_boxes, seconds=secs, preset=res.get("preset"),
               warnings=res.get("warnings", []))
    if views:
        from cuboidqc.evaluation import scan_vs_gt_html as vh
        for row, inj in zip(out["rows"], injected):
            row["view"] = vh.make_view(clouds[inj["frame"]], neutral, inj)
        out["player"] = vh.player_scene(clouds, neutral, injected, out)
    return out


def _pct(a, b):
    return "%d%%" % round(100.0 * a / b) if b else "–"


def render(results):
    rows = [dict(r, scene=s["scene"]) for s in results for r in s["rows"]]
    extra = [dict(e, scene=s["scene"]) for s in results for e in s["extra"]]
    st = Counter(r["status"] for r in rows)
    hit = st[CAUGHT] + st[CAUGHT_PARTNER]
    topic = [r for r in rows if r["expect"] in TOPIC_ISSUES]
    topic_hit = sum(1 for r in topic if r["status"] in (CAUGHT, CAUGHT_PARTNER))
    boxes = sum(s["boxes"] for s in results)
    secs = sum(s["seconds"] for s in results)
    preset = results[0]["preset"] if results else ""
    L = ["# Demo: tool QC quét so với đáp án (GT)", "",
         "Sinh bởi `python -m cuboidqc.evaluation.scan_vs_gt`. Dữ liệu: %d cảnh nuScenes v1.0-mini dùng cho pilot "
         "(%d frame, %d box), đã chèn lỗi có đáp án. Tool chạy đúng đường phân tích của extension (server QC, bộ luật "
         "`%s`, point cloud thật), không cần CVAT." % (len(results), sum(s["frames"] for s in results), boxes, preset), "",
         "## Kết quả chính", "",
         "| Chỉ số | Giá trị |", "|---|---|",
         "| Lỗi chèn thuộc 4 kiểm tra của đề, tool bắt được | **%d/%d (%s)** |" % (topic_hit, len(topic), _pct(topic_hit, len(topic))),
         "| Tất cả lỗi chèn (kể cả box lệch vị trí) | %d/%d (%s) |" % (hit, len(rows), _pct(hit, len(rows))),
         "| Lỗi có cờ nhưng khác loại kỳ vọng | %d |" % st[OTHER],
         "| Lỗi bỏ sót | %d |" % st[MISSED],
         "| Cờ trên box nuScenes gốc (không chèn lỗi) | %d / %d box (%s) |" % (len(extra), boxes, _pct(len(extra), boxes)),
         "| Thời gian quét (máy này) | %.1f s cho %d cảnh, ~%.1f s/cảnh |" % (secs, len(results), secs / max(len(results), 1)),
         "",
         "## Theo loại lỗi chèn", "",
         "| Loại lỗi | Kiểm tra kỳ vọng | Số lỗi | Bắt đúng | Có cờ, khác loại | Bỏ sót |", "|---|---|---|---|---|---|"]
    for kind in KIND_VI:
        rk = [r for r in rows if r["kind"] == kind]
        if not rk:
            continue
        c = Counter(r["status"] for r in rk)
        L.append("| %s | %s | %d | %d | %d | %d |" % (KIND_VI[kind], rk[0]["expect"], len(rk), c[CAUGHT] + c[CAUGHT_PARTNER],
                                                       c[OTHER], c[MISSED]))
    L += ["", "Box lệch vị trí kỳ vọng `BOX_OFFSET`, kiểm tra này **tắt** trong bộ luật `n2_04c` (ngoài 4 kiểm tra của đề), "
          "nên tool không hứa bắt loại này; nếu có cờ là nhờ kiểm tra khác (thường là ít điểm LiDAR). "
          "Người duyệt vẫn phải tự soát vị trí box.", "",
          "## Theo cảnh", "",
          "| Cảnh | Frame | Track | Box | Lỗi chèn | Bắt đúng | Bỏ sót | Cờ trên box gốc | Thời gian |",
          "|---|---|---|---|---|---|---|---|---|"]
    for s in results:
        c = Counter(r["status"] for r in s["rows"])
        L.append("| %s | %d | %d | %d | %d | %d | %d | %d | %.1f s |" % (
            s["scene"], s["frames"], s["tracks"], s["boxes"], len(s["rows"]), c[CAUGHT] + c[CAUGHT_PARTNER], c[MISSED],
            len(s["extra"]), s["seconds"]))
    L += ["", "## Từng lỗi chèn", "",
          "| Cảnh | Loại lỗi | Track | Frame | Class | Chèn gì | Kỳ vọng | Tool gắn cờ | Kết quả |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append("| %s | %s | %s | %d | %s | %s | %s | %s | %s |" % (
            r["scene"], KIND_VI.get(r["kind"], r["kind"]), r["track"], r["frame"], r["label"], r["note"], r["expect"],
            ", ".join(r["found"]) or "–", STATUS_VI[r["status"]]))
    by_issue = Counter(i for e in extra for i in e["issues"])
    L += ["", "## Cờ trên box nuScenes gốc", "",
          "Box không bị chèn lỗi nhưng tool vẫn gắn cờ: %d box. Theo kiểm tra: %s." % (
              len(extra), ", ".join("%s %d" % kv for kv in by_issue.most_common()) or "không có"),
          "Không coi hết là báo nhầm: nhãn nuScenes gốc có thể sai thật (ví dụ box ở xa chỉ còn vài điểm LiDAR). "
          "Vì vậy tỷ lệ này là **cận trên** của báo nhầm. Người duyệt xem cờ rồi bỏ qua nếu box đúng; "
          "pilot không chấm điểm các box gốc mà người làm giữ nguyên.", ""]
    if extra:
        L += ["| Cảnh | " + " | ".join(TOPIC_ISSUES) + " |", "|---|" + "---|" * len(TOPIC_ISSUES)]
        for s in results:
            c = Counter(i for e in s["extra"] for i in e["issues"])
            L.append("| %s | %s |" % (s["scene"], " | ".join(str(c[i]) for i in TOPIC_ISSUES)))
        L += ["", "Danh sách từng box nằm trong file CSV (cột `type` = `original_box_flag`).", ""]
    L += ["## Cách đọc", "",
          "- **GT** = danh sách lỗi chèn (`injected.json`, hoặc `injected.key` trong gói thành viên) và box gốc nuScenes.",
          "- **Bắt đúng**: box bị chèn lỗi có cờ đúng loại kỳ vọng. Với box trùng, cờ `OVERLAP` có thể nằm ở box gốc bị trùng "
          "thay vì box chèn; vẫn tính là bắt vì người duyệt được dẫn tới đúng chỗ.",
          "- **Có cờ, khác loại**: tool có báo box đó nhưng bằng kiểm tra khác; người duyệt vẫn được dẫn tới box lỗi.",
          "- Chỉ đánh giá phát hiện (tool chỉ đọc, không sửa). Chất lượng sửa của người làm được chấm riêng bằng "
          "`pilot_kit report` (IoU 3D so với gold).",
          "- Hạn chế: lỗi chèn ở mức rõ (kích thước ×1.7–1.9, lật 180°, box ma không có điểm); lỗi nhẹ hơn khó bắt hơn, "
          "xem recall theo mức trong `docs/reports/eval_report.md`. Ngưỡng `LOW_FRAC` của `n2_04c` đã chỉnh trên chính "
          "các cảnh này, nên số bắt được có thể lạc quan so với dữ liệu mới.", ""]
    return "\n".join(L)


def write_csv(results, path):
    with open(paths.ensure_parent(path), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["scene", "type", "kind", "track", "frame", "label", "note", "expect", "tool_flags", "status"])
        for s in results:
            for r in s["rows"]:
                w.writerow([s["scene"], "injected", r["kind"], r["track"], r["frame"], r["label"], r["note"], r["expect"],
                            ";".join(r["found"]), r["status"]])
            for e in s["extra"]:
                w.writerow([s["scene"], "original_box_flag", "", e["track"], e["frame"], e["label"], "", "",
                            ";".join(e["issues"]), ""])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--scenes", nargs="*", help="thu muc canh (mac dinh: moi data/demo_scene-*)")
    ap.add_argument("--preset", default="n2_04c")
    ap.add_argument("--out", default=str(paths.REPORTS / "scan_vs_gt.md"))
    ap.add_argument("--csv", default=str(paths.DATA / "scan_vs_gt.csv"))
    ap.add_argument("--html", default=str(paths.DATA / "scan_vs_gt.html"),
                    help="ban HTML tu chua: trinh phat theo frame + anh tung loi chen ('' = khong ghi)")
    a = ap.parse_args()
    scenes = a.scenes or sorted(d for d in glob.glob(str(paths.DATA / "demo_scene-*")) if os.path.isdir(d))
    if not scenes:
        raise SystemExit("Khong co canh nao (data/demo_scene-*). Tao bang: python -m cuboidqc.cvat.demo ...")
    results = []
    for d in scenes:
        r = scan_scene(d, a.preset, views=bool(a.html))
        c = Counter(x["status"] for x in r["rows"])
        print("%-12s %2d loi chen: bat %d, khac loai %d, sot %d | co tren box goc %d | %.1f s" % (
            r["scene"], len(r["rows"]), c[CAUGHT] + c[CAUGHT_PARTNER], c[OTHER], c[MISSED], len(r["extra"]), r["seconds"]))
        results.append(r)
    with open(paths.ensure_parent(a.out), "w", encoding="utf-8") as f:
        f.write(render(results))
    write_csv(results, a.csv)
    print("Bao cao: %s\nChi tiet: %s" % (a.out, a.csv))
    if a.html:
        from cuboidqc.evaluation import scan_vs_gt_html as vh
        with open(paths.ensure_parent(a.html), "w", encoding="utf-8") as f:
            f.write(vh.render_html(results))
        print("HTML   : %s (%d KB)" % (a.html, os.path.getsize(a.html) // 1024))


if __name__ == "__main__":
    main()
