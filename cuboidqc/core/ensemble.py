"""Vote nhieu detector 3D de tim nhan dang ngo. Thuan tinh toan: khong goi mang, khong sua nhan.

Dau vao cua moi model la file ket qua chuan cua nuScenes (OpenPCDet / mmdetection3d xuat ra):
    {"results": {sample_token: [{"translation", "size" (w, l, h), "rotation" (w, x, y, z), "detection_name", "detection_score"}]}}
Toa do la GLOBAL, nen nhan cung phai doi ra global (can ego pose) truoc khi so.

Chi bao khi cac model dong y voi nhau. Cac nguong duoi day do nhom dat, CHUA hieu chinh tren ket qua model that.
"""
import math

DETECTION_TO_LABEL = {"car": "Car", "truck": "Truck", "bus": "Bus", "trailer": "Trailer",
                      "construction_vehicle": "Construction_vehicle", "pedestrian": "Pedestrian",
                      "motorcycle": "Two_wheels", "bicycle": "Two_wheels", "barrier": "Barrier"}
RANGE_M = {"Car": 50, "Truck": 50, "Trailer": 50, "Bus": 50, "Construction_vehicle": 50,
           "Pedestrian": 40, "Two_wheels": 40, "Barrier": 30}                     # pham vi gan nhan: ngoai do khong bao thieu box
MATCH_M = {"Pedestrian": 1.0, "Two_wheels": 1.0, "Barrier": 1.0}                  # tam cach nhau toi da de coi la cung vat
MATCH_DEFAULT_M = 2.0
DIRECTED = ("Car", "Truck", "Trailer", "Bus", "Construction_vehicle", "Two_wheels")   # class co dau / duoi ro rang
MIN_SCORE = 0.3
OFFSET_M = 0.5
SIZE_RATIO = 1.3
HEADING_RAD = math.radians(120)


def match_radius(label):
    return MATCH_M.get(label, MATCH_DEFAULT_M)


def _yaw(q):
    w, x, y, z = q
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def _angle(a, b):
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def parse_submission(data, name, min_score=MIN_SCORE):
    """Tra {"name", "boxes": {sample_token: [box]}}. Frame khong co box nao van giu khoa (khac voi frame khong duoc chay)."""
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, dict):
        raise ValueError("%s: khong phai file ket qua nuScenes (thieu khoa 'results')" % name)
    boxes = {}
    for sample, dets in results.items():
        boxes[sample] = [{"label": DETECTION_TO_LABEL[d["detection_name"]], "t": list(d["translation"]), "size": list(d["size"]),
                          "yaw": _yaw(d["rotation"]), "score": float(d["detection_score"])}
                         for d in dets if d["detection_name"] in DETECTION_TO_LABEL and d["detection_score"] >= min_score]
    return {"name": name, "boxes": boxes}


def fuse(preds):
    """Gop cac box cua cung mot vat, trong so = score. Huong: chon chieu theo so dong roi moi lay trung binh."""
    total = sum(p["score"] for p in preds)
    mean = lambda key: [sum(p[key][i] * p["score"] for p in preds) / total for i in range(3)]
    ref = max(preds, key=lambda p: p["score"])["yaw"]
    same = [p for p in preds if _angle(p["yaw"], ref) <= math.pi / 2]
    flip = [p for p in preds if _angle(p["yaw"], ref) > math.pi / 2]
    side = max((same, flip), key=lambda g: (len(g), sum(p["score"] for p in g)))
    yaw = math.atan2(sum(math.sin(p["yaw"]) * p["score"] for p in side), sum(math.cos(p["yaw"]) * p["score"] for p in side))
    return {"label": preds[0]["label"], "t": mean("t"), "size": mean("size"), "yaw": yaw}


def _assign(boxes, dets):
    """{chi so box: det}: det diem cao chon truoc, lay box cung class gan nhat con trong."""
    out = {}
    for d in sorted(dets, key=lambda d: -d["score"]):
        free = [(_dist(b["t"], d["t"]), i) for i, b in enumerate(boxes) if i not in out and b["label"] == d["label"]]
        if free:
            dist, i = min(free)
            if dist <= match_radius(d["label"]):
                out[i] = d
    return out


def _disagreements(box, found):
    """[(loai, [ten model])] tu cac box model da khop voi `box`. found = {ten model: det}."""
    out = []
    moved = {n: d for n, d in found.items() if _dist(d["t"], box["t"]) > OFFSET_M}
    if moved:
        centre = fuse(list(moved.values()))["t"]
        out.append(("MODEL_OFFSET", [n for n, d in moved.items() if _dist(d["t"], centre) <= OFFSET_M]))
    for sign in (1, -1):                       # sign = 1: nhan to hon model; -1: nhan nho hon
        names = [n for n, d in found.items() if any((box["size"][i] / d["size"][i]) ** sign > SIZE_RATIO for i in range(3))]
        out.append(("MODEL_SIZE", names))
    if box["label"] in DIRECTED:
        out.append(("MODEL_HEADING", [n for n, d in found.items() if _angle(d["yaw"], box["yaw"]) >= HEADING_RAD]))
    return out


def vote(boxes, models, ego_xy, min_votes=None):
    """boxes: [{token, sample, label, t, size, yaw}] (global). ego_xy: {sample: (x, y)} cua moi frame can xet.
    Tra {"flags", "missing", "uncovered"}. Frame ma mot model khong chay thi bo qua han (uncovered)."""
    need = min_votes or len(models) // 2 + 1
    flags, missing, uncovered = [], [], []
    for sample in ego_xy:
        if any(sample not in m["boxes"] for m in models):
            uncovered.append(sample)
            continue
        here = [b for b in boxes if b["sample"] == sample]
        assigned = {m["name"]: _assign(here, m["boxes"][sample]) for m in models}
        for i, b in enumerate(here):
            found = {n: a[i] for n, a in assigned.items() if i in a}
            seen = any(_dist(d["t"], b["t"]) <= match_radius(b["label"]) for m in models for d in m["boxes"][sample])
            if not seen:
                flags.append({"token": b["token"], "sample": sample, "kind": "MODEL_NO_OBJECT",
                              "votes": len(models), "models": [m["name"] for m in models]})
            for kind, names in _disagreements(b, found):
                if len(names) >= need:
                    flags.append({"token": b["token"], "sample": sample, "kind": kind, "votes": len(names), "models": sorted(names)})
        # box thieu: du doan khong gan voi nhan nao (bat ke class), gom theo vat
        loose = sorted(((m["name"], d) for m in models for d in m["boxes"][sample]
                        if not any(_dist(d["t"], b["t"]) <= match_radius(d["label"]) for b in here)), key=lambda x: -x[1]["score"])
        clusters = []
        for name, d in loose:
            for c in clusters:
                if c[0][1]["label"] == d["label"] and name not in {n for n, _ in c} and _dist(c[0][1]["t"], d["t"]) <= match_radius(d["label"]):
                    c.append((name, d))
                    break
            else:
                clusters.append([(name, d)])
        for c in clusters:
            box = fuse([d for _, d in c])
            if len(c) >= need and _dist(box["t"], ego_xy[sample]) <= RANGE_M[box["label"]]:
                missing.append(dict(box, sample=sample, votes=len(c), models=sorted(n for n, _ in c)))
    return {"flags": flags, "missing": missing, "uncovered": uncovered}
