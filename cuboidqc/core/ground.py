"""Kiem tra DAY BOX CHAM DAT (guideline muc 3, 6, 7: day box tiep xuc mat duong, khong lo lung / chim).

Cach lam: lay cac diem LiDAR trong mot VONG quanh chan box (bo cac diem trong box), uoc luong mat dat cuc bo bang trung vi cua nhom
diem thap nhat, roi so voi do cao day box. Do cao mat dat toan frame duoc UOC LUONG TU CHINH POINT CLOUD (GROUND_AUTO) thay vi tin
z thiet lap, vi z thiet lap co the sai voi du lieu that. Khong du bang chung (it diem dat, mat dat khong phang, nhieu diem nam DUOI
khung nhin = mat dat that o cho khac) thi BO QUA va dem lai, khong doan.
Nguong cho phep (GROUND_TOL_M, GROUND_ERR_M) la cua tool: guideline chi noi "day cham duong".
"""
import math

try:
    import numpy as np
except ImportError:                      # pragma: no cover
    np = None

from cuboidqc.core import qc


def estimate_frame_ground(P, radius=40.0, min_pts=200):
    """Do cao mat dat cua ca frame: lop diem day nhat o nua DUOI cua do cao (mat duong chiem phan lon diem gan xe).
    Tra z hoac None khi khong du diem / khong co lop dat ro rang."""
    m = np.hypot(P[:, 0], P[:, 1]) <= radius
    z = P[m, 2]
    if len(z) < min_pts:
        return None
    lower = z[z <= np.median(z)]
    edges = np.arange(lower.min(), lower.max() + 0.1, 0.1)
    if len(edges) < 2:
        return None
    hist, edges = np.histogram(lower, bins=edges)
    k = int(np.argmax(hist))
    center = (edges[k] + edges[k + 1]) / 2
    layer = lower[np.abs(lower - center) <= 0.15]
    if len(layer) < max(50, int(0.05 * len(z))):                  # lop dat phai la mot phan dang ke cua frame
        return None
    return float(np.median(layer))


def local_ground(P, a, prior_z):
    """Do cao mat dat quanh box `a` trong point cloud P (Nx>=3, cung he voi box), hoac None khi khong du bang chung.
    Tra (z_dat, so_diem_dung)."""
    cx, cy, _cz = a["translation"]
    w, l, _h = a["size"]
    r_in = math.hypot(w, l) / 2 + qc.GROUND_GAP_M              # ngoai chan box mot khoang nho
    d = np.hypot(P[:, 0] - cx, P[:, 1] - cy)
    ring = (d >= r_in) & (d <= r_in + qc.GROUND_RING_M)
    z_all = P[ring, 2]
    if int(np.sum(z_all < prior_z - qc.GROUND_WINDOW_M)) >= qc.GROUND_MIN_PTS:
        return None                                              # co diem nam DUOI khung nhin: mat dat that o cho khac (z sai), khong doan
    z = np.sort(z_all[np.abs(z_all - prior_z) <= qc.GROUND_WINDOW_M])
    if len(z) < qc.GROUND_MIN_PTS:
        return None
    low = z[: max(qc.GROUND_MIN_PTS // 2, int(len(z) * 0.4))]    # nhom diem thap nhat = mat dat (loai bua duong, thanh xe khac)
    if low[-1] - low[0] > 2 * qc.GROUND_FLAT_M or np.percentile(low, 90) - np.percentile(low, 10) > qc.GROUND_FLAT_M:
        return None                                              # mat dat khong phang / lan cong trinh: khong ket luan
    return float(np.median(low)), int(len(z))


def judge_box(P, a, prior_z):
    """Tra ("skip", None) | ("ok", info) | (severity, info). info = {gap, ground, bottom, n}; gap > 0: day cao hon dat (lo lung)."""
    g = local_ground(P, a, prior_z)
    if g is None:
        return "skip", None
    ground, n = g
    bottom = a["translation"][2] - a["size"][2] / 2
    gap = bottom - ground
    info = {"gap": gap, "ground": ground, "bottom": bottom, "n": n}
    if abs(gap) <= qc.GROUND_TOL_M:
        return "ok", info
    return ("ERROR" if abs(gap) > qc.GROUND_ERR_M else "WARNING"), info


def describe(info):
    if info["gap"] > 0:
        return "đáy box cao hơn mặt đất %.2f m (lơ lửng; mặt đất z=%.2f, đáy z=%.2f)" % (info["gap"], info["ground"], info["bottom"])
    return "đáy box thấp hơn mặt đất %.2f m (chìm; mặt đất z=%.2f, đáy z=%.2f)" % (-info["gap"], info["ground"], info["bottom"])


def run_checks(points_fn, anns, cats, prior_z):
    """Tra (rows, grounds, stats). rows cung dinh dang voi qc.analyze; grounds = {token: info} cho cac box bi bao;
    stats = {"checked", "skipped", "auto_z": [z uoc luong cua tung frame]}.
    Neu qc.GROUND_AUTO: uoc luong z mat dat tung frame tu point cloud (khong duoc thi dung prior_z thiet lap)."""
    if np is None:
        raise ImportError("numpy")
    by_sample = {}
    for a, cat in zip(anns, cats):
        if "translation" in a and "size" in a:
            by_sample.setdefault(a["sample_token"], []).append((a, cat))
    rows, grounds, stats = [], {}, {"checked": 0, "skipped": 0, "auto_z": []}
    for sample, items in by_sample.items():
        P = points_fn(sample)
        if P is None:
            continue
        prior = prior_z
        if qc.GROUND_AUTO:
            est = estimate_frame_ground(P)
            if est is not None:
                prior = est
                stats["auto_z"].append(est)
        for a, cat in items:
            sev, info = judge_box(P, a, prior)
            if sev == "skip":
                stats["skipped"] += 1
                continue
            stats["checked"] += 1
            if sev != "ok":
                rows.append((sample, a["token"], cat, "BOX_GROUND", sev, describe(info)))
                grounds[a["token"]] = info
    return rows, grounds, stats
