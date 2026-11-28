"""Du lieu tu '3D Cuboid Annotation Guideline V1' (8 class, CVAT 3D): bang kich thuoc tham chieu (muc 4.3),
sai so cho phep (muc 3), pham vi khoang cach (muc 2). Chi chua du lieu va ham tra cuu, khong phu thuoc qc.py.

Bang kich thuoc ben duoi la HOP (min/max) cua cac dong cung class trong guideline:
  Car   = sedan/hatchback + SUV/minivan      Truck = ban tai + tai hop/nhe + tai nang/dau keo
  Trailer = ro-moc dau keo + ro-moc nho      Bus   = buyt thuong + buyt noi toa
  Pedestrian = nguoi lon + tre em            Two_wheels = co nguoi + dung (xe may/xe dap)
Thu tu moi bo: (Length, Width, Height) nhu guideline (qc.py dung (w, l, h): xem size_range_wlh).
"""
SIZE_TABLE = {   # class: ((L_lo, L_hi), (W_lo, W_hi), (H_lo, H_hi))  [m]
    "Car": ((3.8, 5.3), (1.70, 2.10), (1.40, 2.10)),
    "Truck": ((5.2, 12.0), (1.85, 2.60), (1.80, 4.00)),
    "Trailer": ((2.0, 16.0), (1.50, 2.60), (0.80, 4.10)),
    "Bus": ((10.0, 18.5), (2.50, 2.60), (3.00, 3.50)),
    "Construction_vehicle": ((4.0, 12.0), (2.00, 3.20), (2.50, 4.00)),
    "Pedestrian": ((0.3, 0.9), (0.3, 0.9), (0.90, 1.95)),
    "Two_wheels": ((1.6, 2.3), (0.50, 0.95), (1.00, 1.90)),
    "Barrier": ((1.0, 3.0), (0.40, 0.70), (0.80, 1.10)),
}
# Sai so cho phep (muc 3): Vehicle +-5%; Vulnerable road user va Static object +-10%
SIZE_TOL = {"Car": 0.05, "Truck": 0.05, "Trailer": 0.05, "Bus": 0.05, "Construction_vehicle": 0.05,
            "Pedestrian": 0.10, "Two_wheels": 0.10, "Barrier": 0.10}
# Pham vi can gan nhan (muc 2): Vehicle <= 50 m, Pedestrian/Two_wheels <= 40 m, Barrier <= 30 m
SCOPE_M = {"Car": 50, "Truck": 50, "Trailer": 50, "Bus": 50, "Construction_vehicle": 50,
           "Pedestrian": 40, "Two_wheels": 40, "Barrier": 30}

# Barrier: guideline noi "Huong cua Barrier lay theo be ngang" => yaw chay theo canh NGAN, canh dai nam ngang huong.
# Bang ghi canh dai la 'Length' nhung trong he cua tool (w = ngang huong, l = doc huong) canh dai la w. Khop nuScenes
# (barrier w ~2.07 m, l ~0.64 m). CAN XAC NHAN voi mentor / du lieu CVAT that cua nhom.
LONG_SIDE_ACROSS_HEADING = {"Barrier"}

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
