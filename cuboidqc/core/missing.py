#!/usr/bin/env python3
"""Tim box bi THIEU (MISSING_BOX) bang bo phieu cua nhieu detector 3D.

Moi model de xuat box cho tung frame (chay offline, xem cuboidqc/evaluation/run_detector.py). Module nay chi doc ket qua:
  1. Loc de xuat cua tung model: diem tin cay >= nguong, class thuoc 8 label cua de (bo traffic_cone), trong tam gan nhan.
  2. Gom de xuat cua cac model o cung cho thanh mot "vat" (khoang cach tam BEV <= MATCH_DIST); so phieu = so model khac nhau.
  3. Vat du phieu (>= min_votes) ma KHONG co box da gan nao o gan (khoang cach tam <= COVER_DIST, hoac tam nam trong
     footprint cua box da gan) -> nghi thieu box. Neu co point cloud: can toi thieu min_pts diem (bo lop sat dat) trong box.

Dinh dang file detections (he toa do ego, trung voi file pcd cua task):
  {"model": "transfusion_l", "frames": {"0": [[x, y, z, l, w, h, yaw, score, "car"], ...], "1": [...]}}
"""
import json
import math
import os

import numpy as np

from cuboidqc.cvat import adapter as ca

# class nuScenes detection -> label cua de; traffic_cone khong thuoc 8 label nen bo
DET_TO_LABEL = {"car": "Car", "truck": "Truck", "trailer": "Trailer", "bus": "Bus",
                "construction_vehicle": "Construction_vehicle", "pedestrian": "Pedestrian",
                "motorcycle": "Two_wheels", "bicycle": "Two_wheels", "barrier": "Barrier"}
# tam gan nhan cua task (giong cuboidqc.cvat.demo.MAX_RANGE): vat xa hon khong bat buoc gan nen khong phai "thieu"
MAX_RANGE = {"Car": 50, "Truck": 50, "Trailer": 50, "Bus": 50, "Construction_vehicle": 50,
             "Pedestrian": 40, "Two_wheels": 40, "Barrier": 30}
SMALL = ("Pedestrian", "Two_wheels", "Barrier")
MATCH_DIST = {"small": 1.0, "large": 2.0}    # gom phieu giua cac model (m, tam BEV)
COVER_DIST = {"small": 0.6, "large": 2.0}    # box da gan o gan hon muc nay -> vat da duoc gan (nguoi dung sat nhau ~0,7 m)
SCORE_MIN = 0.5                              # nguong diem tin cay cho model khong co trong MODEL_SCORE_MIN
# Nguong tin cay tung model (chinh duoc trong the Luat). 0,5 cho ca 3: tren 2 canh val (bo phieu 3/3) bao nham giam tu
# 36 xuong 9 / 100 frame, bat duoc 83% -> 71% box thieu co >=5 diem; nang len 0,6 khong bot bao nham ma bat con 55%
# (truoc day 0,3 / 0,3 / 0,4 chon tren 6 canh train; docs/reports/missing_box.md).
MODEL_SCORE_MIN = {"transfusion_l": 0.5, "voxelnext": 0.5, "centerpoint_pp": 0.5}
# So model phai cung thay; lon hon so model co ket qua thi tinh la moi model. Tren 2 canh val: 3/3 bat 83% box thieu,
# 36 bao nham / 100 frame; >=2/3 bat 90% nhung 96 bao nham / 100 frame (docs/reports/missing_box.md).
# Cac tham so o day chinh duoc trong the Luat (core/rules.py TARGET): ham doc lai bien module moi lan chay.
MIN_VOTES = 3
MIN_PTS = 5
GROUND_SKIP_M = 0.2                          # bo lop diem sat day box khi dem (mat dat)


def _size(label):
    return "small" if label in SMALL else "large"


def load_detections(paths_):
    """Doc nhieu file detections -> {model: {frame(int): [det dict]}}."""
    out = {}
    for p in paths_:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        model = d.get("model") or os.path.splitext(os.path.basename(p))[0]
        frames = out.setdefault(model, {})
        for fr, rows in d["frames"].items():
            frames.setdefault(int(fr), []).extend(_det(r) for r in rows)
    return out


def _det(r):
    x, y, z, l, w, h, yaw, score, cls = r[:9]
    return {"x": float(x), "y": float(y), "z": float(z), "l": float(l), "w": float(w), "h": float(h),
            "yaw": float(yaw), "score": float(score), "cls": str(cls), "label": DET_TO_LABEL.get(str(cls))}


def load_dir(det_dir):
    """Thu muc <det_dir>/<scene>/<model>.json -> ({sample_token: {model: [det]}}, [ten model]).
    File khong co 'tokens' (khong noi duoc voi frame cua job) bi bo qua."""
    index, models = {}, set()
    for scene in sorted(os.listdir(det_dir)) if os.path.isdir(det_dir) else []:
        sd = os.path.join(det_dir, scene)
        for name in sorted(os.listdir(sd)) if os.path.isdir(sd) else []:
            if not name.endswith(".json"):
                continue
            with open(os.path.join(sd, name), encoding="utf-8") as f:
                d = json.load(f)
            tokens = d.get("tokens") or {}
            model = d.get("model") or name[:-5]
            for fr, rows in d["frames"].items():
                tok = tokens.get(fr)
                if tok:
                    models.add(model)
                    index.setdefault(tok, {}).setdefault(model, []).extend(_det(r) for r in rows)
    return index, sorted(models)


def dets_for_job(index, models, tokens):
    """tokens: sample_token theo chi so frame cua job (None neu khong biet) -> {model: {frame: [det]}}.
    Frame co token nhung model khong de xuat gi van co list rong (model van 'bo phieu trong')."""
    out = {m: {} for m in models}
    for i, tok in enumerate(tokens):
        if tok in index:
            for m in models:
                out[m][i] = index[tok].get(m, [])
    return out


def _box(points, convention, label, key):
    (x, y, z), (w, l, h), yaw = ca.points_to_box(points, convention)
    return {"x": x, "y": y, "z": z, "l": l, "w": w, "h": h, "yaw": yaw, "label": label, "track": key}


def annotated_boxes(tracks, shapes=(), n_frames=None, convention=None, label_of=None):
    """Box da gan theo frame -> {frame: [box dict]}, NOI SUY nhu CVAT: keyframe cua track giu tu frame cua no toi keyframe
    ke tiep (vi tri noi suy tuyen tinh); keyframe outside ket thuc track; sau keyframe cuoi track keo toi het job (n_frames).
    Chi tinh 8 label cua de (bo QC_SUGGESTION). tracks/shapes: dang annotations.json cua demo (co 'label') hoac JSON
    CVAT (co 'label_id', can label_of)."""
    def label(o):
        return o.get("label") or (label_of(o.get("label_id")) if label_of else None)

    out = {}
    for s in shapes:
        if s.get("type", "cuboid") == "cuboid" and not s.get("outside") and label(s) in MAX_RANGE:
            out.setdefault(s["frame"], []).append(_box(s["points"], convention, label(s), "s%s" % s.get("id")))
    for t in tracks:
        lab = label(t)
        if lab not in MAX_RANGE:
            continue
        key = t.get("key") or "t%s" % t.get("id")
        ks = sorted((s for s in t["shapes"] if s.get("type", "cuboid") == "cuboid"), key=lambda s: s["frame"])
        for i, s in enumerate(ks):
            if s.get("outside"):
                continue
            nxt = ks[i + 1] if i + 1 < len(ks) else None
            end = nxt["frame"] if nxt else (n_frames if n_frames is not None else s["frame"] + 1)
            a = _box(s["points"], convention, lab, key)
            b = _box(nxt["points"], convention, lab, key) if nxt and not nxt.get("outside") else None
            for f in range(s["frame"], max(end, s["frame"] + 1)):
                box = a
                if b is not None and f > s["frame"]:
                    r = (f - s["frame"]) / (nxt["frame"] - s["frame"])
                    box = dict(a, **{k: a[k] + r * (b[k] - a[k]) for k in ("x", "y", "z")})
                out.setdefault(f, []).append(box)
    return out


def _keep(d, score_min):
    if d["label"] is None or d["score"] < score_min:
        return False
    return math.hypot(d["x"], d["y"]) <= MAX_RANGE[d["label"]]


def threshold(score_min, model):
    """Nguong cua `model`: score_min la None (mac dinh MODEL_SCORE_MIN), mot so (chung) hoac dict {model: nguong}."""
    if score_min is None:
        return MODEL_SCORE_MIN.get(model, SCORE_MIN)
    if isinstance(score_min, dict):
        return score_min.get(model, SCORE_MIN)
    return score_min


def vote(dets_by_model, frame, score_min=None):
    """Gom de xuat cua cac model o mot frame thanh cac vat. Tra list cluster (box cua de xuat diem cao nhat)."""
    pool = []
    for model, frames in dets_by_model.items():
        thr = threshold(score_min, model)
        pool += [(d, model) for d in frames.get(frame, []) if _keep(d, thr)]
    pool.sort(key=lambda p: -p[0]["score"])
    used = [False] * len(pool)
    clusters = []
    for i, (seed, m0) in enumerate(pool):
        if used[i]:
            continue
        used[i] = True
        members = {m0: seed}
        lim = MATCH_DIST[_size(seed["label"])]
        for j in range(i + 1, len(pool)):               # moi model khac: lay de xuat diem cao nhat con trong, du gan
            d, m = pool[j]
            if used[j] or m in members:
                continue
            if math.hypot(d["x"] - seed["x"], d["y"] - seed["y"]) <= lim:
                used[j] = True
                members[m] = d
        weight = {}
        for d in members.values():
            weight[d["label"]] = weight.get(d["label"], 0.0) + d["score"]
        c = dict(seed)
        c["label"] = max(weight, key=weight.get)
        c["votes"] = len(members)
        c["models"] = sorted(members)
        c["score"] = sum(d["score"] for d in members.values()) / len(members)
        clusters.append(c)
    return clusters


def _inside_footprint(px, py, b, margin=0.0):
    c, s = math.cos(b["yaw"]), math.sin(b["yaw"])
    dx, dy = px - b["x"], py - b["y"]
    return abs(dx * c + dy * s) <= b["l"] / 2 + margin and abs(-dx * s + dy * c) <= b["w"] / 2 + margin


def covered(c, boxes):
    """Vat c da co box gan (bat ky label nao: gan sai class la loi khac, khong phai thieu box)."""
    lim = COVER_DIST[_size(c["label"])]
    for b in boxes:
        if math.hypot(c["x"] - b["x"], c["y"] - b["y"]) <= lim or _inside_footprint(c["x"], c["y"], b):
            return True
    return False


def count_points(P, c):
    """So diem trong box c, bo lop GROUND_SKIP_M sat day (mat dat)."""
    co, si = math.cos(c["yaw"]), math.sin(c["yaw"])
    dx, dy = P[:, 0] - c["x"], P[:, 1] - c["y"]
    dz = P[:, 2] - c["z"]
    m = ((np.abs(dx * co + dy * si) <= c["l"] / 2) & (np.abs(-dx * si + dy * co) <= c["w"] / 2)
         & (dz <= c["h"] / 2) & (dz >= -c["h"] / 2 + GROUND_SKIP_M))
    return int(m.sum())


def candidates(dets_by_model, frame, boxes, cloud=None, min_votes=None, score_min=None, min_pts=None):
    """Cac vat du phieu nhung chua co box o frame nay (moi muc co them 'pts' neu co point cloud).
    min_votes / min_pts None: lay MIN_VOTES / MIN_PTS hien tai. So phieu can toi da bang so model."""
    out = []
    min_votes = min(MIN_VOTES if min_votes is None else min_votes, len(dets_by_model))
    min_pts = MIN_PTS if min_pts is None else min_pts
    for c in vote(dets_by_model, frame, score_min):
        if c["votes"] < min_votes or covered(c, boxes):
            continue
        if cloud is not None:
            c["pts"] = count_points(cloud, c)
            if c["pts"] < min_pts:
                continue
        out.append(c)
    return out


def _fmt(v):
    return ("%.1f" % v).replace(".", ",")


def describe(c, n_models):
    dist = math.hypot(c["x"], c["y"])
    pts = ", %d điểm trong box" % c["pts"] if "pts" in c else ""
    return ("%d/%d model thấy %s ở (%s; %s), cách xe %s m, tin cậy tb %s%s; chưa có box nào trong %s m"
            % (c["votes"], n_models, c["label"], _fmt(c["x"]), _fmt(c["y"]), _fmt(dist),
               ("%.2f" % c["score"]).replace(".", ","), pts, _fmt(COVER_DIST[_size(c["label"])])))


def _cloud(clouds, f):
    if clouds is None:
        return None
    if callable(clouds):
        return clouds(f)
    try:
        return clouds[f]
    except (IndexError, KeyError):
        return None


def find_missing(dets_by_model, tracks=None, clouds=None, min_votes=None, score_min=None, min_pts=None,
                 boxes=None, frames=None):
    """Ca job: tra list muc MISSING_BOX {frame, issue, severity, label, box, votes, models, score, pts?, detail, group}.
    boxes: {frame: [box]} da tinh san (mac dinh: annotated_boxes(tracks)). clouds: list/dict/ham frame -> mang Nx3.
    frames: ego pose theo frame (tuy chon) de noi cac muc cua cung mot vat qua cac frame (truong 'group')."""
    n_models = len(dets_by_model)
    if boxes is None:
        boxes = annotated_boxes(tracks or [])
    rows = []
    for f in sorted({f for fr in dets_by_model.values() for f in fr}):
        for c in candidates(dets_by_model, f, boxes.get(f, []), _cloud(clouds, f), min_votes, score_min, min_pts):
            # luon WARNING: la de xuat cua model, ~36 bao nham / 100 frame tren canh model chua thay -> khong chan nop
            row = {"frame": f, "issue": "MISSING_BOX", "severity": "WARNING", "label": c["label"],
                   "box": [c[k] for k in ("x", "y", "z", "l", "w", "h", "yaw")],
                   "votes": c["votes"], "models": c["models"], "score": round(c["score"], 3),
                   "detail": describe(c, n_models)}
            if "pts" in c:
                row["pts"] = c["pts"]
            rows.append(row)
    link_groups(rows, frames)
    return rows


def build_track(items, label_id, n_frames, convention=None):
    """Track CVAT cho mot nhom muc thieu box (nut "Them box vao CVAT"): moi frame cua nhom la mot keyframe theo box cua
    model; kich thuoc = trung vi cua nhom, giu nguyen suot track (khoa kich thuoc); mui xe giu mot chieu (model hay doi
    dau 180 do giua cac frame); them keyframe outside sau frame cuoi de track khong keo toi het job.
    items: [{frame, box: [x, y, z, l, w, h, yaw]}]. Track chua co id (CVAT tu cap)."""
    rows = sorted({it["frame"]: it for it in items}.values(), key=lambda it: it["frame"])
    if not rows:
        raise ValueError("Nhóm thiếu box rỗng")
    l, w, h = (float(np.median([it["box"][k] for it in rows])) for k in (3, 4, 5))
    shapes, ref = [], rows[0]["box"][6]
    for it in rows:
        x, y, z, _l, _w, _h, yaw = it["box"]
        d = (yaw - ref + math.pi) % (2 * math.pi) - math.pi
        if abs(d) > math.pi / 2:                                  # lat 180 do so voi frame dau: dua ve cung chieu
            yaw = yaw + math.pi if d < 0 else yaw - math.pi
        yaw = (yaw + math.pi) % (2 * math.pi) - math.pi
        shapes.append({"type": "cuboid", "frame": int(it["frame"]), "outside": False, "occluded": False, "z_order": 0,
                       "rotation": 0.0, "attributes": [],
                       "points": ca.box_to_points([float(x), float(y), float(z)], (w, l, h), yaw, convention)})
    if shapes[-1]["frame"] + 1 < n_frames:
        shapes.append(dict(shapes[-1], frame=shapes[-1]["frame"] + 1, outside=True))
    return {"label_id": label_id, "frame": shapes[0]["frame"], "group": 0, "source": "auto", "attributes": [],
            "shapes": shapes}


VIEW_R = 12.0          # khung nhin cua panel: o vuong 2*VIEW_R quanh cho nghi thieu box (m)
MAX_VIEW_PTS = 5000    # so diem toi da gui cho panel moi khung


def view_points(cloud, x, y, r=VIEW_R, max_pts=MAX_VIEW_PTS):
    """Diem (x, y, z) trong o vuong |dx|, |dy| <= r quanh (x, y); qua max_pts thi lay deu theo buoc co dinh
    (cung du lieu -> cung ket qua). Tra (mang Mx3, so diem trong o vuong truoc khi giam)."""
    P = np.asarray(cloud, dtype=float)
    if not len(P):
        return np.zeros((0, 3)), 0
    P = P[:, :3]
    P = P[(np.abs(P[:, 0] - x) <= r) & (np.abs(P[:, 1] - y) <= r)]
    n = len(P)
    if n > max_pts:
        P = P[::int(math.ceil(n / max_pts))]
    return P, n


def near_boxes(boxes, x, y, r=VIEW_R):
    """Box da gan co tam trong khung nhin (rong them 3 m de thay ca box nam vat ngang mep): [x, y, l, w, yaw, label]."""
    lim = r + 3.0
    return [[round(b["x"], 2), round(b["y"], 2), round(b["l"], 2), round(b["w"], 2), round(b["yaw"], 3), b["label"]]
            for b in boxes if abs(b["x"] - x) <= lim and abs(b["y"] - y) <= lim]


LINK_DIST = {"small": 2.0, "large": 6.0}    # vat di chuyen giua hai keyframe (0,5 s): xe toi ~12 m/s
LINK_GAP = 2                                # cho phep hut toi 1 frame


def _world_xy(row, frames):
    x, y = row["box"][0], row["box"][1]
    m = frames[row["frame"]] if frames and row["frame"] < len(frames) else None
    if not m or "ego_translation" not in m:
        return x, y
    p, _ = ca.to_global([x, y, 0.0], [1.0, 0.0, 0.0, 0.0], m["ego_translation"], m["ego_rotation"])
    return p[0], p[1]


def link_groups(rows, frames=None):
    """Gan 'group' (so nguyen tu 1) cho cac muc cung mot vat o cac frame gan nhau (toa do global neu co ego pose)."""
    groups = []                                  # [id, frame cuoi, x, y, size]
    for r in sorted(rows, key=lambda r: r["frame"]):
        x, y = _world_xy(r, frames)
        size = _size(r["label"])
        best, best_d = None, LINK_DIST[size]
        for g in groups:
            if g[4] == size and 0 < r["frame"] - g[1] <= LINK_GAP:
                d = math.hypot(x - g[2], y - g[3])
                if d <= best_d:
                    best, best_d = g, d
        if best is None:
            best = [len(groups) + 1, r["frame"], x, y, size]
            groups.append(best)
        best[1:4] = [r["frame"], x, y]
        r["group"] = best[0]
    return rows
