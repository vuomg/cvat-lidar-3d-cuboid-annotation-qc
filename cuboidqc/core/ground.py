"""Kiem tra DAY BOX CHAM DAT (guideline muc 3, 6, 7: day box tiep xuc mat duong, khong lo lung / chim).

Cach lam: lay cac diem LiDAR trong mot VONG quanh chan box (bo cac diem trong box), chi giu diem co do cao gan do cao mat dat
thiet lap (he toa do cua bo luat), uoc luong mat dat cuc bo bang trung vi cua nhom diem thap nhat, roi so voi do cao day box.
Khong du bang chung (it diem dat, mat dat khong phang) thi BO QUA va dem lai, khong doan.
Nguong cho phep (GROUND_TOL_M, GROUND_ERR_M) la cua tool: guideline chi noi "day cham duong".
"""
import math

try:
    import numpy as np
except ImportError:                      # pragma: no cover
    np = None

from cuboidqc.core import qc


def local_ground(P, a, prior_z):
    """Do cao mat dat quanh box `a` trong point cloud P (Nx>=3, cung he voi box), hoac None khi khong du bang chung.
    Tra (z_dat, so_diem_dung)."""
    cx, cy, _cz = a["translation"]
    w, l, _h = a["size"]
    r_in = math.hypot(w, l) / 2 + qc.GROUND_GAP_M              # ngoai chan box mot khoang nho
    d = np.hypot(P[:, 0] - cx, P[:, 1] - cy)
    m = (d >= r_in) & (d <= r_in + qc.GROUND_RING_M) & (np.abs(P[:, 2] - prior_z) <= qc.GROUND_WINDOW_M)
    z = np.sort(P[m, 2])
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
    stats = {"checked": so box kiem duoc, "skipped": so box bo qua do khong du bang chung}."""
    if np is None:
        raise ImportError("numpy")
    by_sample = {}
    for a, cat in zip(anns, cats):
        if "translation" in a and "size" in a:
            by_sample.setdefault(a["sample_token"], []).append((a, cat))
    rows, grounds, stats = [], {}, {"checked": 0, "skipped": 0}
    for sample, items in by_sample.items():
        P = points_fn(sample)
        if P is None:
            continue
        for a, cat in items:
            sev, info = judge_box(P, a, prior_z)
            if sev == "skip":
                stats["skipped"] += 1
                continue
            stats["checked"] += 1
            if sev != "ok":
                rows.append((sample, a["token"], cat, "BOX_GROUND", sev, describe(info)))
                grounds[a["token"]] = info
    return rows, grounds, stats
