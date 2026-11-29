"""Kiem tra DAY BOX CHAM DAT: mat dat uoc luong tu diem LiDAR quanh box, so voi do cao day box."""
import json
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cuboidqc import paths  # noqa: E402
from cuboidqc.core import ground, qc  # noqa: E402
from cuboidqc.core import rules as rl  # noqa: E402
from cuboidqc.server import app as qs  # noqa: E402

GZ = -1.72                                                  # mat dat cua he VF LiDAR


class Restore(unittest.TestCase):
    def setUp(self):
        self._saved = ({k: getattr(qc, k) for k in qc.CONFIG_KEYS}, set(qc.DISABLED_CHECKS), qc.GROUND_Z)

    def tearDown(self):
        for k, v in self._saved[0].items():
            setattr(qc, k, v)
        qc.DISABLED_CHECKS = self._saved[1]
        qc.GROUND_Z = self._saved[2]


def plane(z=GZ, extent=15.0, step=0.4, tilt=0.0):
    xs = np.arange(-extent, extent, step)
    X, Y = np.meshgrid(xs, xs)
    return np.column_stack([X.ravel(), Y.ravel(), z + tilt * X.ravel()]).astype(np.float64)


def box(bottom_z, h=1.5, x=0.0, y=0.0, size=(1.9, 4.5), token="b"):
    return {"token": token, "sample_token": "s", "translation": [x, y, bottom_z + h / 2], "size": [size[0], size[1], h],
            "rotation": [1, 0, 0, 0]}


class TestLocalGround(Restore):
    def test_flat_ground_is_recovered(self):
        g, n = ground.local_ground(plane(), box(GZ), GZ)
        self.assertAlmostEqual(g, GZ, places=3)
        self.assertGreaterEqual(n, qc.GROUND_MIN_PTS)

    def test_points_inside_the_box_are_ignored(self):
        P = np.vstack([plane(), np.column_stack([np.random.default_rng(0).uniform(-0.9, 0.9, 200),
                                                 np.random.default_rng(1).uniform(-2.2, 2.2, 200),
                                                 np.random.default_rng(2).uniform(GZ, GZ + 1.5, 200)])])    # than xe
        g, _ = ground.local_ground(P, box(GZ), GZ)
        self.assertAlmostEqual(g, GZ, places=3)

    def test_other_objects_above_ground_do_not_lift_the_estimate(self):
        P = np.vstack([plane(), np.column_stack([np.full(60, 4.0), np.full(60, 0.0), np.linspace(GZ + 0.4, GZ + 0.9, 60)])])
        g, _ = ground.local_ground(P, box(GZ), GZ)
        self.assertAlmostEqual(g, GZ, places=2)                             # 60 diem cao hon khong keo trung vi nhom thap nhat

    def test_no_points_or_too_few_is_none(self):
        self.assertIsNone(ground.local_ground(np.empty((0, 3)), box(GZ), GZ))
        self.assertIsNone(ground.local_ground(plane(extent=3.0, step=1.0), box(GZ), GZ))          # vong ngoai chan box gan nhu trong

    def test_elevated_points_are_not_mistaken_for_ground_when_real_ground_is_missing(self):
        """Quanh box gan nhu khong co diem dat (5 diem) nhung co nhieu diem CAO (mat tien nha): khong duoc lay chan mat tien lam mat dat."""
        X, Z = np.meshgrid(np.arange(-4.0, 4.0, 0.2), np.arange(GZ + 1.5, GZ + 4.0, 0.2))
        facade = np.column_stack([X.ravel(), np.full(X.size, 3.0), Z.ravel()])      # nam trong vong quanh box, cao hon khung 1 m
        ground_few = np.array([[3.5, 0.5, GZ]] * 5, dtype=float)
        self.assertIsNone(ground.local_ground(np.vstack([facade, ground_few]), box(GZ), GZ))

    def test_wrong_prior_height_finds_nothing(self):
        self.assertIsNone(ground.local_ground(plane(), box(GZ), 0.0))       # z mat dat thiet lap sai (0 thay vi -1.72)

    def test_uneven_ground_is_not_judged(self):
        rng = np.random.default_rng(3)
        P = plane()
        P[:, 2] += rng.uniform(-0.4, 0.4, len(P))                           # bua duong / dong dat gap ghenh +-0.4 m
        self.assertIsNone(ground.local_ground(P, box(GZ), GZ))

    def test_gentle_slope_is_fine_near_the_box(self):
        g, _ = ground.local_ground(plane(tilt=0.02), box(GZ + 0.2, x=10.0), GZ)    # doc 2%: o x=10 mat dat cao them 0.2 m
        self.assertAlmostEqual(g, GZ + 0.2, delta=0.06)


class TestJudge(Restore):
    def test_touching_ground_is_ok(self):
        self.assertEqual(ground.judge_box(plane(), box(GZ), GZ)[0], "ok")
        self.assertEqual(ground.judge_box(plane(), box(GZ + 0.25), GZ)[0], "ok")      # trong sai so 0.3 m
        self.assertEqual(ground.judge_box(plane(), box(GZ - 0.25), GZ)[0], "ok")

    def test_floating_warning_and_error(self):
        sev, info = ground.judge_box(plane(), box(GZ + 0.45), GZ)
        self.assertEqual(sev, "WARNING")
        self.assertAlmostEqual(info["gap"], 0.45, places=2)
        self.assertEqual(ground.judge_box(plane(), box(GZ + 1.2), GZ)[0], "ERROR")

    def test_sunken_warning_and_error(self):
        sev, info = ground.judge_box(plane(), box(GZ - 0.45), GZ)
        self.assertEqual(sev, "WARNING")
        self.assertLess(info["gap"], 0)
        self.assertEqual(ground.judge_box(plane(), box(GZ - 1.2), GZ)[0], "ERROR")

    def test_tolerance_boundaries(self):
        self.assertEqual(ground.judge_box(plane(), box(GZ + qc.GROUND_TOL_M - 0.01), GZ)[0], "ok")
        self.assertEqual(ground.judge_box(plane(), box(GZ + qc.GROUND_TOL_M + 0.01), GZ)[0], "WARNING")
        self.assertEqual(ground.judge_box(plane(), box(GZ + qc.GROUND_ERR_M + 0.01), GZ)[0], "ERROR")

    def test_description_says_which_way(self):
        _, up = ground.judge_box(plane(), box(GZ + 0.4), GZ)
        _, down = ground.judge_box(plane(), box(GZ - 0.4), GZ)
        self.assertIn("lơ lửng", ground.describe(up))
        self.assertIn("chìm", ground.describe(down))

    def test_skip_when_no_ground(self):
        self.assertEqual(ground.judge_box(np.empty((0, 3)), box(GZ), GZ), ("skip", None))


class TestRunChecks(Restore):
    def test_rows_stats_and_per_sample(self):
        P = plane(extent=30.0)
        anns = [box(GZ, x=-10.0, token="ok"), box(GZ + 0.5, x=10.0, token="float", y=5.0), box(GZ, x=100.0, token="far")]
        cats = ["vehicle.car"] * 3
        rows, grounds, stats = ground.run_checks(lambda s: P, anns, cats, GZ)
        self.assertEqual([r[1] for r in rows], ["float"])
        self.assertEqual(rows[0][3], "BOX_GROUND")
        self.assertIn("float", grounds)
        self.assertEqual((stats["checked"], stats["skipped"]), (2, 1))       # "far" nam ngoai vung co diem
        self.assertAlmostEqual(stats["auto_z"][0], GZ, places=2)           # z mat dat uoc luong tu point cloud

    def test_missing_point_cloud_is_not_counted(self):
        rows, grounds, stats = ground.run_checks(lambda s: None, [box(GZ)], ["vehicle.car"], GZ)
        self.assertEqual((rows, grounds, stats), ([], {}, {"checked": 0, "skipped": 0, "auto_z": []}))


class TestIntegration(Restore):
    LABELS = [{"id": 1, "name": "Car", "attributes": [{"id": 11, "name": "qc_issue"}, {"id": 12, "name": "qc_note"}]},
              {"id": 2, "name": "QC_SUGGESTION", "attributes": [{"id": 21, "name": "issue"}, {"id": 22, "name": "target"}, {"id": 23, "name": "note"}]}]

    def _run(self, bottom_z, preset="guideline_v1", frame=None, disabled_extra=(), values=None):
        svc = qs.QcService(None, preset=preset)
        if frame or disabled_extra or values:
            svc.ruleset.set(values or {}, sorted(set(svc.ruleset.default_disabled) | set(disabled_extra)), save=False, frame=frame)
        P = plane(extent=30.0)
        for n in range(2):
            svc.cache.put("j", n, 10, P)
        h = 1.5
        shapes = [{"type": "cuboid", "frame": n, "outside": False, "occluded": False, "label_id": 1, "keyframe": True,
                   "points": [10.0, 0.0, bottom_z + h / 2, 0, 0, 0, 4.5, 1.9, h] + [0] * 7, "attributes": []} for n in range(2)]
        ann = {"shapes": [], "tracks": [{"id": 4, "label_id": 1, "shapes": shapes}]}
        return svc.run({"job": "j", "annotations": ann, "labels": self.LABELS, "frame_names": ["a", "b"]})

    def issues(self, res):
        return {i for it in res["items"] for i in it["issues"]}

    def test_default_rule_set_flags_a_floating_box_with_a_review_suggestion(self):
        res = self._run(GZ + 1.2)
        self.assertIn("BOX_GROUND", self.issues(res))
        it = next(i for i in res["items"] if "BOX_GROUND" in i["issues"])
        self.assertEqual(it["severity"], "ERROR")
        self.assertIn("Hạ box", it["fix"]["text"])
        self.assertFalse(it["fix"]["auto"])                                 # chi la goi y, khong bao gio tu ap dung

    def test_box_on_the_ground_is_quiet(self):
        self.assertNotIn("BOX_GROUND", self.issues(self._run(GZ)))

    def test_wrong_configured_height_is_corrected_by_the_estimate_and_reported(self):
        res = self._run(GZ + 1.2, frame={"ground_z": 0.0})                   # z thiet lap sai (0 thay vi -1.72)
        self.assertIn("BOX_GROUND", self.issues(res))                       # nho tu uoc luong mat dat tu point cloud
        w = next(w for w in res["warnings"] if "ước lượng" in w)
        self.assertIn("-1.72", w)                                           # noi cho nguoi dung z that cua du lieu
        self.assertIn("Độ cao mặt đất", w)

    def test_auto_off_uses_the_configured_height_when_it_is_right(self):
        res = self._run(GZ + 1.2, values={"GROUND_AUTO": False})            # z thiet lap (-1.72 cua bo VF) dung: van bat duoc box lo lung
        self.assertIn("BOX_GROUND", self.issues(res))
        self.assertFalse(any("ước lượng" in w for w in res["warnings"]))

    def test_auto_off_and_wrong_height_skips_instead_of_guessing(self):
        res = self._run(GZ + 1.2, frame={"ground_z": 0.0}, values={"GROUND_AUTO": False})
        self.assertNotIn("BOX_GROUND", self.issues(res))
        self.assertTrue(any("bỏ qua" in w and "Độ cao mặt đất" in w for w in res["warnings"]))   # khong im lang

    def test_can_be_switched_off_and_nuscenes_preset_has_it_off(self):
        self.assertNotIn("BOX_GROUND", self.issues(self._run(GZ + 1.2, disabled_extra=["BOX_GROUND"])))
        self.assertIn("BOX_GROUND", qs.QcService(None, preset="nuscenes").ruleset.default_disabled)
        self.assertNotIn("BOX_GROUND", qs.QcService(None, preset="guideline_v1").ruleset.default_disabled)

    def test_threshold_is_editable_and_validated(self):
        with self.assertRaises(ValueError):
            rl.validate({"GROUND_TOL_M": 1.1}, [])                          # nguong canh bao >= nguong loi (1.0)
        vals, _ = rl.validate({"GROUND_TOL_M": 0.7, "GROUND_ERR_M": 1.5}, [])
        self.assertEqual((vals["GROUND_TOL_M"], vals["GROUND_ERR_M"]), (0.7, 1.5))


class TestRealWorldScenario(Restore):
    """Loi that tren job 2876: mat dat that o z=-2.9 (khong phai -1.72 nhu thiet lap), quanh box co diem 'tap' o z=-2.4.
    Truoc day box nam DUNG dat bi bao 'chim 0.5 m'."""

    def _scene(self):
        P = plane(z=-2.9, extent=25.0)
        ang = np.linspace(0, 2 * np.pi, 60, endpoint=False)
        ring = np.column_stack([6.0 + 3.6 * np.cos(ang), 3.4 * np.sin(ang), np.full(60, -2.4)])       # thanh xe / bo duong quanh box
        return np.vstack([P, ring])

    def test_estimate_frame_ground_finds_the_real_layer(self):
        self.assertAlmostEqual(ground.estimate_frame_ground(self._scene()), -2.9, delta=0.05)

    def test_estimate_needs_enough_points(self):
        self.assertIsNone(ground.estimate_frame_ground(np.zeros((50, 3))))

    def test_estimate_ignores_objects_above_the_road(self):
        rng = np.random.default_rng(4)
        P = np.vstack([plane(z=GZ), np.column_stack([rng.uniform(-3, 3, 800), rng.uniform(-3, 3, 800), rng.uniform(GZ + 0.3, GZ + 1.8, 800)])])
        self.assertAlmostEqual(ground.estimate_frame_ground(P), GZ, delta=0.05)

    def test_wrong_prior_does_not_produce_a_false_sunk_flag(self):
        sev, _ = ground.judge_box(self._scene(), box(-2.9, x=6.0), GZ)      # prior -1.72: mat dat that nam DUOI khung nhin
        self.assertEqual(sev, "skip")

    def test_with_the_estimated_prior_the_box_on_the_ground_is_fine(self):
        P = self._scene()
        prior = ground.estimate_frame_ground(P)
        self.assertEqual(ground.judge_box(P, box(-2.9, x=6.0), prior)[0], "ok")
        self.assertEqual(ground.judge_box(P, box(-2.9 + 1.3, x=6.0), prior)[0], "ERROR")      # va van bat duoc box lo lung that

    def test_run_checks_uses_the_estimate_when_auto(self):
        P = self._scene()
        rows, _, stats = ground.run_checks(lambda s: P, [box(-2.9, x=6.0, token="ok")], ["vehicle.car"], GZ)
        self.assertEqual((rows, stats["checked"], stats["skipped"]), ([], 1, 0))
        qc.GROUND_AUTO = False
        rows, _, stats = ground.run_checks(lambda s: P, [box(-2.9, x=6.0, token="ok")], ["vehicle.car"], GZ)
        self.assertEqual((rows, stats["checked"], stats["skipped"]), ([], 0, 1))               # tat auto + z sai: bo qua, khong bao nham


class TestConfigFiles(unittest.TestCase):
    def test_every_config_file_defines_every_key(self):
        """apply_config chi ghi de khoa co trong file: thieu khoa thi chinh sua cu ro ri sang bo luat khac khi doi preset."""
        for name in ("config.json", "config_nuscenes.json"):
            with open(str(paths.CONFIGS / name), encoding="utf-8") as f:
                cfg = json.load(f)
            self.assertEqual(sorted(set(qc.CONFIG_KEYS) - set(cfg)), [], name)
            self.assertEqual(sorted(set(cfg) - set(qc.CONFIG_KEYS)), [], name)


if __name__ == "__main__":
    unittest.main()
