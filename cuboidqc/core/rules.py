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
from cuboidqc.core import missing
from cuboidqc.core import qc

# checker -> ten hien thi
CHECKS = {
    "LOW_LIDAR_PTS": "Ít điểm LiDAR", "BAD_SIZE": "Kích thước bất thường", "OVERLAP": "Hai box chồng nhau",
    "BOX_OFFSET": "Box lệch khỏi điểm", "HEADING_REVERSED": "Hướng bị ngược", "TRACK_SIZE_DRIFT": "Kích thước đổi trong track",
    "YAW_JUMP": "Hướng nhảy đột ngột", "LONG_OCCLUSION": "Che quá lâu",
    "OUT_OF_SCOPE": "Ngoài phạm vi gán nhãn", "BOX_GROUND": "Đáy box không chạm đất",
    "MISSING_BOX": "Thiếu box (model thấy, chưa gán)",
}
# Nguon goc cua tung checker:
#   guideline : guideline neu ro luat va tool kiem duoc bang so lieu cua guideline
#   implied   : guideline neu nguyen tac (vd. "yaw doi muot") nhung nguong so la cua tool
#   tool      : khong co trong guideline
CHECK_SOURCE = {
    "BAD_SIZE": "guideline", "TRACK_SIZE_DRIFT": "guideline", "OUT_OF_SCOPE": "guideline", "LONG_OCCLUSION": "guideline",
    "HEADING_REVERSED": "guideline", "BOX_GROUND": "guideline",
    "YAW_JUMP": "implied", "OVERLAP": "implied", "BOX_OFFSET": "implied",
    "LOW_LIDAR_PTS": "tool", "MISSING_BOX": "tool",
}
# kiem tra dang thu nghiem (panel gan nhan "Thu nghiem"): tim box thieu bang bo phieu detector
EXPERIMENTAL = {"MISSING_BOX"}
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
    "GROUND_AUTO": ("BOX_GROUND", "Tự ước lượng mặt đất từ điểm của từng frame (bỏ qua z thiết lập)", "bool", None, None),
    "GROUND_TOL_M": ("BOX_GROUND", "Sai lệch đáy box cho phép, cảnh báo (m)", "float", 0.05, 1.0),
    "GROUND_ERR_M": ("BOX_GROUND", "Sai lệch đáy box báo lỗi (m)", "float", 0.1, 2.0),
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
    "MISSING_MIN_VOTES": ("MISSING_BOX", "Số model phải cùng thấy (lớn hơn số model đã nạp thì tính là tất cả)", "int", 1, 5),
    "MISSING_SCORE_TRANSFUSION_L": ("MISSING_BOX", "Độ tin cậy tối thiểu: TransFusion-L", "float", 0.05, 0.95),
    "MISSING_SCORE_VOXELNEXT": ("MISSING_BOX", "Độ tin cậy tối thiểu: VoxelNeXt", "float", 0.05, 0.95),
    "MISSING_SCORE_CENTERPOINT_PP": ("MISSING_BOX", "Độ tin cậy tối thiểu: CenterPoint-PP", "float", 0.05, 0.95),
    "MISSING_MIN_PTS": ("MISSING_BOX", "Số điểm LiDAR tối thiểu trong box đề xuất", "int", 1, 200),
    "MISSING_COVER_SMALL_M": ("MISSING_BOX", "Coi là đã có box nếu box gần hơn: người, xe 2 bánh, rào (m)", "float", 0.1, 3.0),
    "MISSING_COVER_LARGE_M": ("MISSING_BOX", "Coi là đã có box nếu box gần hơn: xe (m)", "float", 0.2, 6.0),
}
# Tham so khong nam trong qc: key -> (module, bien, khoa trong dict hoac None). Khoa khac: bien cung ten trong qc.
TARGET = {
    "MISSING_MIN_VOTES": (missing, "MIN_VOTES", None),
    "MISSING_SCORE_TRANSFUSION_L": (missing, "MODEL_SCORE_MIN", "transfusion_l"),
    "MISSING_SCORE_VOXELNEXT": (missing, "MODEL_SCORE_MIN", "voxelnext"),
    "MISSING_SCORE_CENTERPOINT_PP": (missing, "MODEL_SCORE_MIN", "centerpoint_pp"),
    "MISSING_MIN_PTS": (missing, "MIN_PTS", None),
    "MISSING_COVER_SMALL_M": (missing, "COVER_DIST", "small"),
    "MISSING_COVER_LARGE_M": (missing, "COVER_DIST", "large"),
}


def get_value(key):
    mod, name, sub = TARGET.get(key, (qc, key, None))
    v = getattr(mod, name)
    return v[sub] if sub else v


def set_value(key, value):
    mod, name, sub = TARGET.get(key, (qc, key, None))
    if sub:
        value = dict(getattr(mod, name), **{sub: value})     # dict moi: khong sua dict dang duoc noi khac giu
    setattr(mod, name, value)


# gia tri trong code cua cac tham so ngoai qc (file config cua bo luat khong cham toi): dat lai khi doi bo luat
MODULE_DEFAULTS = {k: get_value(k) for k in TARGET}


def reset_module_defaults():
    for k, v in MODULE_DEFAULTS.items():
        set_value(k, v)
# He toa do cam bien: chieu cua MUI XE trong he cam bien (anh huong HEADING_REVERSED khi co ego pose) va do cao mat dat
FRONT_ANGLE = {"+x": 0.0, "+y": 90.0, "-x": 180.0, "-y": -90.0}
GROUND_Z_RANGE = (-10.0, 10.0)
DEFAULT_FRAME = {"front_axis": "+x", "ground_z": 0.0}


def clean_frame(frame, base):
    """Hop le hoa {front_axis, ground_z}; khoa vang lay tu `base`. Nem ValueError neu sai."""
    if frame is not None and not isinstance(frame, dict):
        raise ValueError("Hệ tọa độ không hợp lệ")
    out = dict(base)
    for k, v in (frame or {}).items():
        if k not in DEFAULT_FRAME:
            raise ValueError("Tham số hệ tọa độ không được phép chỉnh: %s" % k)
        out[k] = v
    if out["front_axis"] not in FRONT_ANGLE:
        raise ValueError("Mũi xe phải là một trong %s, nhận %r" % (", ".join(FRONT_ANGLE), out["front_axis"]))
    z = out["ground_z"]
    if isinstance(z, bool) or not isinstance(z, (int, float)) or not (GROUND_Z_RANGE[0] <= z <= GROUND_Z_RANGE[1]):
        raise ValueError("Độ cao mặt đất phải là số trong [%g, %g] m" % GROUND_Z_RANGE)
    out["ground_z"] = float(z)
    return out


# cap (nho, lon) phai thoa nho < lon
ORDERED = [("OVERLAP_WARN_IOU", "OVERLAP_ERR_IOU"), ("FIT_MIN_SHIFT", "FIT_ERR_SHIFT"),
           ("TRACK_SIZE_TOL", "TRACK_SIZE_ERR"), ("YAW_JUMP_DEG", "YAW_JUMP_ERR_DEG"), ("GROUND_TOL_M", "GROUND_ERR_M")]


PRESET_DIR = paths.CONFIGS / "presets"
DEFAULT_PRESET = "n2_04c"      # dung yeu cau de tai N2-04C (nuScenes, 4 kiem tra cua de)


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
    return {k: get_value(k) for k in EDITABLE}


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
        self.frame_defaults = dict(DEFAULT_FRAME)
        self.frame = dict(DEFAULT_FRAME)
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
            self.set(d.get("values", {}), sorted(self.default_disabled ^ toggled), save=False, frame=d.get("frame"))

    def rebase_silent(self, preset, default_disabled=(), frame=None):
        with self.lock:
            self.preset = preset
            self.frame_defaults = clean_frame(frame, DEFAULT_FRAME)
            self.frame = dict(self.frame_defaults)
            self.defaults = current_values()
            self.default_disabled = set(default_disabled)
            self.disabled = set(default_disabled)
            qc.DISABLED_CHECKS = set(default_disabled)

    def rebase(self, preset, default_disabled=(), frame=None):
        """Doi sang bo luat khac: mac dinh moi = gia tri qc hien tai (sau apply_config) va checker tat san cua bo luat;
        bo moi chinh sua cu."""
        self.rebase_silent(preset, default_disabled, frame)
        with self.lock:
            self._save()

    def set(self, values, disabled, save=True, frame=None):
        """Dat luat = mac dinh + `values` (khoa nao vang thi ve mac dinh), checker tat = `disabled`."""
        with self.lock:
            base = dict(self.defaults)
            base.update(values or {})
            vals, dis = validate(base, disabled)
            new_frame = clean_frame(frame, self.frame) if frame is not None else self.frame
            for k, v in vals.items():
                set_value(k, v)
            qc.DISABLED_CHECKS = set(dis)
            self.disabled = set(dis)
            self.frame = new_frame
            if save:
                self._save()

    def reset(self):
        with self.lock:
            self.set({}, sorted(self.default_disabled), save=False, frame=self.frame_defaults)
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
            fdiff = {k: v for k, v in self.frame.items() if v != self.frame_defaults[k]}
            json.dump({"preset": self.preset, "values": diff, "toggled": sorted(self.disabled ^ self.default_disabled),
                       "frame": fdiff}, f, indent=1)
        os.replace(tmp, self.path)

    @property
    def modified(self):
        return self.disabled != self.default_disabled or current_values() != self.defaults or self.frame != self.frame_defaults

    def rules_id(self):
        """Hash cua moi thu anh huong ket qua: tham so chinh duoc, checker tat, nguon kich thuoc, bang guideline."""
        canon = {k: (v if isinstance(v, bool) else float(v)) for k, v in current_values().items()}   # 60 va 60.0 la mot
        blob = json.dumps({"p": self.preset, "fr": self.frame, "v": canon, "off": sorted(self.disabled), "src": qc.SIZE_SOURCE,
                           "g": guideline.GUIDELINE_HASH}, sort_keys=True)
        return hashlib.sha1(blob.encode()).hexdigest()[:8]

    def spec(self):
        return {k: {"check": c, "label": lab, "type": t, "min": lo, "max": hi, "default": self.defaults[k]}
                for k, (c, lab, t, lo, hi) in EDITABLE.items()}
