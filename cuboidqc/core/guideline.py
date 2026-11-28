"""Du lieu tu '3D Cuboid Annotation Guideline V1' (8 class, CVAT 3D): bang kich thuoc tham chieu (muc 4.3),
sai so cho phep (muc 3), pham vi khoang cach (muc 2). Chi chua du lieu va ham tra cuu, khong phu thuoc qc.py.

Bang kich thuoc ben duoi la HOP (min/max) cua cac dong cung class trong guideline:
  Car   = sedan/hatchback + SUV/minivan      Truck = ban tai + tai hop/nhe + tai nang/dau keo
  Trailer = ro-moc dau keo + ro-moc nho      Bus   = buyt thuong + buyt noi toa
  Pedestrian = nguoi lon + tre em            Two_wheels = co nguoi + dung (xe may/xe dap)
Thu tu moi bo: (Length, Width, Height) nhu guideline (qc.py dung (w, l, h): xem size_range_wlh).
"""
# Du lieu nam o configs/guideline.json (sua file do, khong sua code). Chi doc mot lan khi import.
import hashlib
import json

from cuboidqc import paths

GUIDELINE_FILE = paths.CONFIGS / "guideline.json"
with open(GUIDELINE_FILE, "rb") as _f:
    _raw = _f.read()
GUIDELINE_HASH = hashlib.sha1(_raw).hexdigest()[:8]        # doi khi bang guideline doi: dua vao ma phien ban luat
_d = json.loads(_raw.decode("utf-8"))
SIZE_TABLE = {c: tuple(tuple(x) for x in v) for c, v in _d["SIZE_TABLE"].items()}   # ((L_lo,L_hi),(W_lo,W_hi),(H_lo,H_hi)) [m]
SIZE_TOL = dict(_d["SIZE_TOL"])      # muc 3: Vehicle +-5%; Vulnerable road user va Static object +-10%
SCOPE_M = dict(_d["SCOPE_M"])        # muc 2: Vehicle <= 50 m, Pedestrian/Two_wheels <= 40 m, Barrier <= 30 m
# Barrier: guideline noi "Huong cua Barrier lay theo be ngang" => yaw chay theo canh NGAN, canh dai nam ngang huong.
# CAN XAC NHAN voi mentor / du lieu CVAT that cua nhom (khop nuScenes: barrier w ~2.07 m, l ~0.64 m).
LONG_SIDE_ACROSS_HEADING = set(_d["LONG_SIDE_ACROSS_HEADING"])
SIZE_LOCK_CLASSES = set(_d["SIZE_LOCK_CLASSES"])   # vat cung: kich thuoc khoa theo track (nguoi / xe 2 banh co nguoi doi hinh dang)

# Ten category nuScenes / ten chuan cua tool / ten label cua guideline -> class guideline
_EXACT = {
    "vehicle.car": "Car", "vehicle.truck": "Truck", "vehicle.trailer": "Trailer",
    "vehicle.construction": "Construction_vehicle", "vehicle.motorcycle": "Two_wheels",
    "vehicle.bicycle": "Two_wheels", "movable_object.barrier": "Barrier",
    "human.pedestrian.adult": "Pedestrian", "human.pedestrian.child": "Pedestrian",
    "human.pedestrian.construction_worker": "Pedestrian", "human.pedestrian.police_officer": "Pedestrian",
}
_PREFIX = (("vehicle.bus", "Bus"),)


def class_of(category):
    """Class guideline cua mot category; None neu khong thuoc 8 class (vd. trafficcone)."""
    if category in SIZE_TABLE:
        return category
    if category in _EXACT:
        return _EXACT[category]
    for prefix, cls in _PREFIX:
        if category.startswith(prefix):
            return cls
    return None


def size_range_wlh(category):
    """Khoang kich thuoc ((w_lo,w_hi),(l_lo,l_hi),(h_lo,h_hi)) da noi them sai so cho phep, hoac None."""
    cls = class_of(category)
    if cls is None:
        return None
    tol = SIZE_TOL[cls]
    (l, w, h) = SIZE_TABLE[cls]
    if cls in LONG_SIDE_ACROSS_HEADING:
        l, w = w, l
    pad = lambda r: (r[0] * (1 - tol), r[1] * (1 + tol))   # noqa: E731
    return (pad(w), pad(l), pad(h))


def classes_fitting(size_wlh, exclude=None):
    """Cac class guideline co khoang kich thuoc (da noi sai so) chua du ca ba chieu (w, l, h). Dung de nghi ngo gan SAI CLASS."""
    out = []
    for cls in SIZE_TABLE:
        if cls == exclude:
            continue
        rng = size_range_wlh(cls)
        if all(lo <= v <= hi for v, (lo, hi) in zip(size_wlh, rng)):
            out.append(cls)
    return out
