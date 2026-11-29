"""He toa do cam bien (VF LiDAR: x trai, y sau, mui xe -y): chuyen sang he xe, thiet lap, luu ben vung, API."""
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cuboidqc import paths  # noqa: E402
from cuboidqc.core import qc as qc  # noqa: E402
from cuboidqc.core import rules as rl  # noqa: E402
from cuboidqc.cvat import adapter as ca  # noqa: E402
from cuboidqc.cvat import runner  # noqa: E402
from cuboidqc.server import app as qs  # noqa: E402
from test_qc_server import ServerCase  # noqa: E402


class Restore(unittest.TestCase):
    def setUp(self):
        self._saved = ({k: getattr(qc, k) for k in qc.CONFIG_KEYS}, set(qc.DISABLED_CHECKS))

    def tearDown(self):
        for k, v in self._saved[0].items():
            setattr(qc, k, v)
        qc.DISABLED_CHECKS = self._saved[1]


def yaw_of_quat(q):
    return math.atan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))


class TestSensorToVehicle(unittest.TestCase):
    def test_identity_when_front_is_x(self):
        t, q = [3.0, 4.0, 1.0], ca.quat_from_yaw(0.3)
        self.assertEqual(ca.sensor_to_vehicle(t, q, 0.0), (t, q))

    def test_vf_lidar_front_minus_y(self):
        t, q = ca.sensor_to_vehicle([0.0, -10.0, 1.5], ca.quat_from_yaw(math.radians(-90)), -90.0)
        self.assertAlmostEqual(t[0], 10.0)                                  # vat o -y cua cam bien = 10 m phia truoc xe
        self.assertAlmostEqual(t[1], 0.0)
        self.assertAlmostEqual(t[2], 1.5)
        self.assertAlmostEqual(yaw_of_quat(q), 0.0)                         # mui ten do chi ve phia truoc => yaw 0 trong he xe

    def test_vf_left_of_vehicle_is_plus_x_of_sensor(self):
        t, _ = ca.sensor_to_vehicle([5.0, 0.0, 0.0], ca.quat_from_yaw(0), -90.0)
        self.assertAlmostEqual(t[0], 0.0)
        self.assertAlmostEqual(t[1], 5.0)                                   # x cua VF = ben trai xe = +y cua he xe

    def test_other_axes(self):
        for deg, src, want in ((90.0, [0.0, 10.0], [10.0, 0.0]), (180.0, [-10.0, 0.0], [10.0, 0.0])):
            with self.subTest(front=deg):
                t, _ = ca.sensor_to_vehicle([src[0], src[1], 0.0], ca.quat_from_yaw(0), deg)
                self.assertAlmostEqual(t[0], want[0])
                self.assertAlmostEqual(t[1], want[1])


def frames(n=3, v=10.0):
    """Xe thu chay thang +x o v m/s; moi frame cach 0.5 s."""
    return [{"sample_token": "f%d" % i, "timestamp": int(i * 0.5e6), "ego_translation": [v * 0.5 * i, 0.0, 0.0],
             "ego_rotation": [1.0, 0.0, 0.0, 0.0]} for i in range(n)]


def parked_car_annotations(rz):
    """Mot xe DUNG YEN (trong the gioi) o 20 m, 15 m, 10 m phia truoc xe thu; toa do VF: (x, y) = (0, -khoang cach)."""
    shapes = []
    for i, d in enumerate((20.0, 15.0, 10.0)):
        shapes.append({"type": "cuboid", "frame": i, "outside": False, "occluded": False, "label_id": 1,
                       "points": [0.0, -d, 0.8, 0, 0, rz, 4.5, 1.9, 1.6] + [0] * 7, "attributes": [], "keyframe": True})
    return {"shapes": [], "tracks": [{"id": 1, "label_id": 1, "shapes": shapes}]}


class TestHeadingNeedsTheRightFrame(Restore):
    """Ego chay thang; xe do ben duong dung yen, mui xe huong ve phia truoc. Hieu dung he truc => khong co gi de bao."""

    def _issues(self, convention, rz=-math.pi / 2):
        with open(str(paths.PROFILE), encoding="utf-8") as f:
            profile = json.load(f)
        res = runner.analyze_job(parked_car_annotations(rz), {1: "Car"}, frames(), {}, profile, convention=convention)
        return {r[3] for r in res["rows"]}

    def test_correct_frame_no_false_heading(self):
        conv = dict(ca.CONVENTION, frame_front_deg=-90.0)
        self.assertNotIn("HEADING_REVERSED", self._issues(conv))

    def test_wrong_frame_assumption_reports_false_heading(self):
        """Neu coi he cam bien la he xe (mui xe +x), xe dung yen bi tinh la chay 7 m/s lech huong => bao nham."""
        self.assertIn("HEADING_REVERSED", self._issues(dict(ca.CONVENTION, frame_front_deg=0.0)))

    def test_other_checks_do_not_depend_on_the_frame(self):
        a = self._issues(dict(ca.CONVENTION, frame_front_deg=-90.0))
        b = self._issues(dict(ca.CONVENTION, frame_front_deg=0.0))
        self.assertEqual(a - {"HEADING_REVERSED", "IMPLAUSIBLE_MOTION"}, b - {"HEADING_REVERSED", "IMPLAUSIBLE_MOTION"})

    def test_sensor_frame_copy_is_untouched(self):
        job = ca.load_job(parked_car_annotations(-math.pi / 2), {1: "Car"}, frames(), convention=dict(ca.CONVENTION, frame_front_deg=-90.0))
        a = job["anns"][0]
        self.assertAlmostEqual(a["translation"][0], 0.0)                    # diem LiDAR va BOX_OFFSET van o he cam bien
        self.assertAlmostEqual(a["translation"][1], -20.0)
        self.assertAlmostEqual(job["anns_global"][0]["translation"][0], 20.0)
        self.assertAlmostEqual(job["dist"][a["token"]], 20.0)               # khoang cach xuyen tam khong doi


class TestFrameRules(Restore):
    def test_validation(self):
        self.assertEqual(rl.clean_frame(None, rl.DEFAULT_FRAME), rl.DEFAULT_FRAME)
        self.assertEqual(rl.clean_frame({"front_axis": "-y", "ground_z": -1.72}, rl.DEFAULT_FRAME), {"front_axis": "-y", "ground_z": -1.72})
        for bad in ({"front_axis": "z"}, {"front_axis": "+X"}, {"ground_z": "0"}, {"ground_z": True}, {"ground_z": 99},
                    {"ground_z": -11}, {"nope": 1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rl.clean_frame(bad, rl.DEFAULT_FRAME)
        with self.assertRaises(ValueError):
            rl.clean_frame([], rl.DEFAULT_FRAME)

    def test_preset_frames(self):
        svc = qs.QcService(None, preset="guideline_v1")
        self.assertEqual(svc.ruleset.frame, {"front_axis": "-y", "ground_z": -1.72})
        self.assertEqual(svc.convention()["frame_front_deg"], -90.0)
        self.assertEqual(svc.frame_info["name"], "VF LiDAR")
        svc.select_preset("nuscenes")
        self.assertEqual(svc.ruleset.frame, {"front_axis": "+x", "ground_z": 0.0})
        self.assertEqual(svc.convention()["frame_front_deg"], 0.0)

    def test_edit_marks_modified_changes_id_and_resets(self):
        svc = qs.QcService(None, preset="guideline_v1")
        base = svc.ruleset.rules_id()
        svc.ruleset.set({}, sorted(svc.ruleset.default_disabled), save=False, frame={"front_axis": "+x"})
        self.assertTrue(svc.ruleset.modified)
        self.assertNotEqual(svc.ruleset.rules_id(), base)
        self.assertEqual(svc.convention()["frame_front_deg"], 0.0)
        svc.ruleset.reset()
        self.assertFalse(svc.ruleset.modified)
        self.assertEqual(svc.ruleset.rules_id(), base)

    def test_frame_none_keeps_current_frame(self):
        svc = qs.QcService(None, preset="guideline_v1")
        svc.ruleset.set({}, sorted(svc.ruleset.default_disabled), save=False, frame={"ground_z": -1.5})
        svc.ruleset.set({}, sorted(svc.ruleset.default_disabled), save=False)          # client cu khong gui frame
        self.assertEqual(svc.ruleset.frame["ground_z"], -1.5)

    def test_invalid_frame_changes_nothing(self):
        svc = qs.QcService(None, preset="guideline_v1")
        before = (svc.ruleset.rules_id(), dict(svc.ruleset.frame))
        with self.assertRaises(ValueError):
            svc.ruleset.set({}, [], save=False, frame={"front_axis": "q"})
        self.assertEqual((svc.ruleset.rules_id(), svc.ruleset.frame), before)

    def test_persists_only_the_diff_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rules.json")
            svc = qs.QcService(None, rules_file=path, preset="guideline_v1")
            svc.ruleset.set({}, sorted(svc.ruleset.default_disabled), frame={"front_axis": "+y"})
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["frame"], {"front_axis": "+y"})
            svc2 = qs.QcService(None, rules_file=path)
            self.assertEqual(svc2.ruleset.frame, {"front_axis": "+y", "ground_z": -1.72})
            self.assertEqual(svc2.convention()["frame_front_deg"], 90.0)

    def test_switching_preset_resets_frame_edit(self):
        svc = qs.QcService(None, preset="guideline_v1")
        svc.ruleset.set({}, sorted(svc.ruleset.default_disabled), save=False, frame={"front_axis": "+y"})
        svc.select_preset("guideline_v1")
        self.assertEqual(svc.ruleset.frame["front_axis"], "-y")


class TestFrameHttp(ServerCase, Restore):
    def test_get_exposes_frame_with_options(self):
        code, body, _ = self.http.call("GET", "/rules")
        self.assertEqual(code, 200)
        fr = body["frame"]
        self.assertEqual(set(fr["options"]), {"+x", "-x", "+y", "-y"})
        for k in ("front_axis", "ground_z", "defaults", "ground_range"):      # service thu khong theo bo luat nen khong co "name"
            self.assertIn(k, fr)

    def test_put_frame_applies_and_validates(self):
        code, out, _ = self.http.call("PUT", "/rules", {"values": {}, "disabled": [], "frame": {"front_axis": "+y", "ground_z": -1.5}})
        self.assertEqual(code, 200)
        self.assertEqual((out["frame"]["front_axis"], out["frame"]["ground_z"]), ("+y", -1.5))
        self.assertTrue(out["modified"])
        before = self.http.call("GET", "/rules")[1]["rules_id"]
        code, out, _ = self.http.call("PUT", "/rules", {"frame": {"front_axis": "tren"}})
        self.assertEqual(code, 400)
        self.assertIn("Mũi xe", out["error"])
        self.assertEqual(self.http.call("GET", "/rules")[1]["rules_id"], before)
        self.http.call("PUT", "/rules", {"reset": True})


if __name__ == "__main__":
    unittest.main()
