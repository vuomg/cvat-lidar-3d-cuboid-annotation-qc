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
        self.assertEqual(ground.judge_box(plane(), box(GZ + 0.15), GZ)[0], "ok")      # trong sai so 0.2 m
        self.assertEqual(ground.judge_box(plane(), box(GZ - 0.15), GZ)[0], "ok")

    def test_floating_warning_and_error(self):
        sev, info = ground.judge_box(plane(), box(GZ + 0.3), GZ)
        self.assertEqual(sev, "WARNING")
        self.assertAlmostEqual(info["gap"], 0.3, places=2)
        self.assertEqual(ground.judge_box(plane(), box(GZ + 0.7), GZ)[0], "ERROR")

    def test_sunken_warning_and_error(self):
        sev, info = ground.judge_box(plane(), box(GZ - 0.3), GZ)
        self.assertEqual(sev, "WARNING")
        self.assertLess(info["gap"], 0)
        self.assertEqual(ground.judge_box(plane(), box(GZ - 0.7), GZ)[0], "ERROR")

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
        self.assertEqual(stats, {"checked": 2, "skipped": 1})               # "far" nam ngoai vung co diem

    def test_missing_point_cloud_is_not_counted(self):
        rows, grounds, stats = ground.run_checks(lambda s: None, [box(GZ)], ["vehicle.car"], GZ)
        self.assertEqual((rows, grounds, stats), ([], {}, {"checked": 0, "skipped": 0}))


class TestIntegration(Restore):
    LABELS = [{"id": 1, "name": "Car", "attributes": [{"id": 11, "name": "qc_issue"}, {"id": 12, "name": "qc_note"}]},
              {"id": 2, "name": "QC_SUGGESTION", "attributes": [{"id": 21, "name": "issue"}, {"id": 22, "name": "target"}, {"id": 23, "name": "note"}]}]

    def _run(self, bottom_z, preset="guideline_v1", frame=None, disabled_extra=()):
        svc = qs.QcService(None, preset=preset)
        if frame or disabled_extra:
            svc.ruleset.set({}, sorted(set(svc.ruleset.default_disabled) | set(disabled_extra)), save=False, frame=frame)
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
        res = self._run(GZ + 0.6)
        self.assertIn("BOX_GROUND", self.issues(res))
        it = next(i for i in res["items"] if "BOX_GROUND" in i["issues"])
        self.assertEqual(it["severity"], "ERROR")
        self.assertIn("Hạ box", it["fix"]["text"])
        self.assertFalse(it["fix"]["auto"])                                 # chi la goi y, khong bao gio tu ap dung

    def test_box_on_the_ground_is_quiet(self):
        self.assertNotIn("BOX_GROUND", self.issues(self._run(GZ)))

    def test_wrong_ground_height_skips_and_says_so(self):
        res = self._run(GZ + 0.6, frame={"ground_z": 0.0})
        self.assertNotIn("BOX_GROUND", self.issues(res))
        self.assertTrue(any("Độ cao mặt đất" in w for w in res["warnings"]))   # khong im lang: bao ro da bo qua

    def test_can_be_switched_off_and_nuscenes_preset_has_it_off(self):
        self.assertNotIn("BOX_GROUND", self.issues(self._run(GZ + 0.6, disabled_extra=["BOX_GROUND"])))
        self.assertIn("BOX_GROUND", qs.QcService(None, preset="nuscenes").ruleset.default_disabled)
        self.assertNotIn("BOX_GROUND", qs.QcService(None, preset="guideline_v1").ruleset.default_disabled)

    def test_threshold_is_editable_and_validated(self):
        with self.assertRaises(ValueError):
            rl.validate({"GROUND_TOL_M": 0.6}, [])                          # nguong canh bao >= nguong loi (0.5)
        vals, _ = rl.validate({"GROUND_TOL_M": 0.7, "GROUND_ERR_M": 1.0}, [])
        self.assertEqual((vals["GROUND_TOL_M"], vals["GROUND_ERR_M"]), (0.7, 1.0))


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
