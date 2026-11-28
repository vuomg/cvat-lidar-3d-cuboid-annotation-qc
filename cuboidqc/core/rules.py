"""Luat QC chinh duoc (bat/tat tung checker + vai nguong), co kiem gia tri, luu ben vung va ma phien ban.

Phan KHONG chinh duoc o day: bang guideline 4.3 (configs/guideline.json, sua qua git) va profile.
Moi lan chay QC dinh kem `rules_id` (hash cua luat dang dung) de hai lan chay co the so sanh duoc.
"""
import hashlib
import json
import os
import tempfile
import threading

from cuboidqc import paths
from cuboidqc.core import guideline
from cuboidqc.core import qc

# checker -> ten hien thi
CHECKS = {
    "LOW_LIDAR_PTS": "Ít điểm LiDAR", "BAD_SIZE": "Kích thước bất thường", "OVERLAP": "Hai box chồng nhau",
    "BOX_OFFSET": "Box lệch khỏi điểm", "HEADING_REVERSED": "Hướng bị ngược", "TRACK_SIZE_DRIFT": "Kích thước đổi trong track",
    "YAW_JUMP": "Hướng nhảy đột ngột", "IMPLAUSIBLE_MOTION": "Chuyển động vô lý", "LONG_OCCLUSION": "Che quá lâu",
    "OUT_OF_SCOPE": "Ngoài phạm vi gán nhãn",
}
# Nguon goc cua tung checker:
#   guideline : guideline neu ro luat va tool kiem duoc bang so lieu cua guideline
#   implied   : guideline neu nguyen tac (vd. "yaw doi muot") nhung nguong so la cua tool
#   tool      : khong co trong guideline
CHECK_SOURCE = {
    "BAD_SIZE": "guideline", "TRACK_SIZE_DRIFT": "guideline", "OUT_OF_SCOPE": "guideline", "LONG_OCCLUSION": "guideline",
    "HEADING_REVERSED": "guideline",
    "YAW_JUMP": "implied", "IMPLAUSIBLE_MOTION": "implied", "OVERLAP": "implied", "BOX_OFFSET": "implied",
    "LOW_LIDAR_PTS": "tool",
}
SOURCE_LABEL = {"guideline": "Theo guideline", "implied": "Guideline nêu nguyên tắc, ngưỡng do tool đặt",
                "tool": "Không có trong guideline"}

# tham so chinh duoc: key -> (checker, nhan, kieu, min, max)
EDITABLE = {
    "LOW_FRAC": ("LOW_LIDAR_PTS", "Tỉ lệ điểm tối thiểu so với kỳ vọng", "float", 0.02, 0.9),
    "OVERLAP_WARN_IOU": ("OVERLAP", "IoU cảnh báo", "float", 0.0, 0.95),
    "OVERLAP_ERR_IOU": ("OVERLAP", "IoU báo lỗi", "float", 0.01, 1.0),
    "RIDER_INSIDE_BOX": ("OVERLAP", "Người ngồi trên xe 2 bánh nằm trong box xe", "bool", None, None),
    "BAD_SIZE_REFERENCE_ONLY": ("BAD_SIZE", "Chỉ xét bảng kích thước ở keyframe chuẩn của track", "bool", None, None),
    "SIZE_LOCK_RIGID_ONLY": ("TRACK_SIZE_DRIFT", "Chỉ khóa kích thước cho vật cứng (xe, rào); bỏ qua người và xe 2 bánh", "bool", None, None),
    "FIT_MIN_SHIFT": ("BOX_OFFSET", "Dịch tối thiểu để báo (m)", "float", 0.1, 3.0),
    "FIT_ERR_SHIFT": ("BOX_OFFSET", "Dịch để báo lỗi (m)", "float", 0.2, 5.0),
    "HEADING_FLIP_DEG": ("HEADING_REVERSED", "Góc lệch hướng (độ)", "float", 90, 180),
    "MIN_SPEED": ("HEADING_REVERSED", "Tốc độ tối thiểu để xét hướng (m/s)", "float", 0.1, 10.0),
    "TRACK_SIZE_TOL": ("TRACK_SIZE_DRIFT", "Sai số kích thước cảnh báo", "float", 0.01, 0.5),
    "TRACK_SIZE_ERR": ("TRACK_SIZE_DRIFT", "Sai số kích thước báo lỗi", "float", 0.02, 1.0),
    "YAW_JUMP_DEG": ("YAW_JUMP", "Góc nhảy cảnh báo (độ)", "float", 10, 170),
    "YAW_JUMP_ERR_DEG": ("YAW_JUMP", "Góc nhảy báo lỗi (độ)", "float", 20, 180),
    "MAX_OCCLUDED_FRAMES": ("LONG_OCCLUSION", "Số keyframe bị che tối đa", "int", 1, 40),
    "SCOPE_MARGIN_M": ("OUT_OF_SCOPE", "Dung sai phạm vi (m)", "float", 0.0, 20.0),
}
# cap (nho, lon) phai thoa nho < lon
ORDERED = [("OVERLAP_WARN_IOU", "OVERLAP_ERR_IOU"), ("FIT_MIN_SHIFT", "FIT_ERR_SHIFT"),
           ("TRACK_SIZE_TOL", "TRACK_SIZE_ERR"), ("YAW_JUMP_DEG", "YAW_JUMP_ERR_DEG")]


PRESET_DIR = paths.CONFIGS / "presets"
DEFAULT_PRESET = "guideline_v1"


def load_presets(directory=None):
    """{id: {id, name, desc, profile, config}} doc tu configs/presets/*.json (bo luat dat ten: profile + config di cung nhau)."""
    out = {}
    d = directory or PRESET_DIR
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".json"):
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    p = json.load(f)
                out[p["id"]] = p
    return out


def current_values():
    return {k: getattr(qc, k) for k in EDITABLE}


def _clean(key, v):
    _check, _label, kind, lo, hi = EDITABLE[key]
    if kind == "bool":
        if not isinstance(v, bool):
            raise ValueError("%s phải là true/false" % key)
        return v
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError("%s phải là số" % key)
    if not (lo <= v <= hi):
        raise ValueError("%s phải nằm trong [%g, %g], nhận %g" % (key, lo, hi, v))
    return int(v) if kind == "int" else float(v)


def validate(values, disabled):
    """Tra (values_day_du, disabled_set); nem ValueError neu sai. `values` chi can chua cac khoa muon doi."""
    if not isinstance(values, dict) or not isinstance(disabled, (list, set, tuple)):
        raise ValueError("Định dạng luật không hợp lệ")
    out = current_values()
    for k, v in values.items():
        if k not in EDITABLE:
            raise ValueError("Tham số không được phép chỉnh: %s" % k)
        out[k] = _clean(k, v)
    for lo, hi in ORDERED:
        if not out[lo] < out[hi]:
            raise ValueError("%s (%g) phải nhỏ hơn %s (%g)" % (lo, out[lo], hi, out[hi]))
    dis = set(disabled)
    bad = dis - set(CHECKS)
    if bad:
        raise ValueError("Checker không tồn tại: %s" % ", ".join(sorted(bad)))
    return out, dis


class RuleSet:
    """Luat dang ap dung = mac dinh (config) + override da luu. Luu o `path` (neu co) de song qua lan chay lai."""

    def __init__(self, path=None, autoload=True):
        self.path = path
        self.lock = threading.RLock()
        self.defaults = current_values()          # sau apply_config, truoc override
        self.disabled = set()
        self.default_disabled = set()             # checker tat san theo bo luat (khong tinh la "da chinh")
        self.preset = ""                          # id bo luat dang dung ("" = tuy chinh, khong theo preset)
        qc.DISABLED_CHECKS = set()
        if autoload:
            self.load_overrides(self.peek())

    def peek(self):
        """Noi dung file luu (dict rong neu chua co / hong)."""
        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                return {}
        return {}

    def load_overrides(self, d):
        """d = noi dung file luu. `toggled` = cac checker bi doi trang thai so voi mac dinh cua bo luat."""
        if d:
            toggled = set(d.get("toggled", [])) & set(CHECKS)
            self.set(d.get("values", {}), sorted(self.default_disabled ^ toggled), save=False)

    def rebase_silent(self, preset, default_disabled=()):
        with self.lock:
            self.preset = preset
            self.defaults = current_values()
            self.default_disabled = set(default_disabled)
            self.disabled = set(default_disabled)
            qc.DISABLED_CHECKS = set(default_disabled)

    def rebase(self, preset, default_disabled=()):
        """Doi sang bo luat khac: mac dinh moi = gia tri qc hien tai (sau apply_config) va checker tat san cua bo luat;
        bo moi chinh sua cu."""
        self.rebase_silent(preset, default_disabled)
        with self.lock:
            self._save()

    def set(self, values, disabled, save=True):
        """Dat luat = mac dinh + `values` (khoa nao vang thi ve mac dinh), checker tat = `disabled`."""
        with self.lock:
            base = dict(self.defaults)
            base.update(values or {})
            vals, dis = validate(base, disabled)
            for k, v in vals.items():
                setattr(qc, k, v)
            qc.DISABLED_CHECKS = set(dis)
            self.disabled = set(dis)
            if save:
                self._save()

    def reset(self):
        with self.lock:
            self.set({}, sorted(self.default_disabled), save=False)
            if self.preset:
                self._save()                      # van nho bo luat dang chon
            elif self.path and os.path.exists(self.path):
                os.remove(self.path)

    def _save(self):
        if not self.path:
            return
        diff = {k: v for k, v in current_values().items() if v != self.defaults[k]}
        d = os.path.dirname(os.path.abspath(self.path))
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"preset": self.preset, "values": diff, "toggled": sorted(self.disabled ^ self.default_disabled)}, f, indent=1)
        os.replace(tmp, self.path)

    @property
    def modified(self):
        return self.disabled != self.default_disabled or current_values() != self.defaults

    def rules_id(self):
        """Hash cua moi thu anh huong ket qua: tham so chinh duoc, checker tat, nguon kich thuoc, bang guideline."""
        canon = {k: (v if isinstance(v, bool) else float(v)) for k, v in current_values().items()}   # 60 va 60.0 la mot
        blob = json.dumps({"p": self.preset, "v": canon, "off": sorted(self.disabled), "src": qc.SIZE_SOURCE,
                           "g": guideline.GUIDELINE_HASH}, sort_keys=True)
        return hashlib.sha1(blob.encode()).hexdigest()[:8]

    def spec(self):
        return {k: {"check": c, "label": lab, "type": t, "min": lo, "max": hi, "default": self.defaults[k]}
                for k, (c, lab, t, lo, hi) in EDITABLE.items()}
