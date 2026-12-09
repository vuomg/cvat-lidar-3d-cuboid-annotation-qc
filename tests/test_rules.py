"""Test luat QC chinh duoc: kiem gia tri, bat/tat checker, luu ben vung, ma phien ban, PUT /rules, guideline.json."""
import json
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cuboidqc import paths  # noqa: E402
from cuboidqc.core import guideline, pcdio  # noqa: E402
from cuboidqc.core import qc as qc  # noqa: E402
from cuboidqc.core import rules as rl  # noqa: E402
from cuboidqc.server import app as qs  # noqa: E402
from test_qc_server import Http, ServerCase, TOKEN  # noqa: E402

LABELS = [{"id": 1, "name": "Car", "attributes": [{"id": 11, "name": "qc_issue"}, {"id": 12, "name": "qc_note"}]},
          {"id": 2, "name": "QC_SUGGESTION", "attributes": [{"id": 21, "name": "issue"}, {"id": 22, "name": "target"}, {"id": 23, "name": "note"}]}]


def cuboid(frame, x, length=4.5):
    return {"type": "cuboid", "frame": frame, "outside": False, "occluded": False, "label_id": 1,
            "points": [x, 5.0, 0.8, 0, 0, 0, length, 1.9, 1.6] + [0] * 7, "attributes": []}


# track 3 keyframe: frame 2 dai 6.5 m (+44% so voi 4.5 m) => TRACK_SIZE_DRIFT
ANN = {"shapes": [], "tracks": [{"id": 4, "label_id": 1, "shapes": [cuboid(0, 10.0), cuboid(1, 11.0), cuboid(2, 12.0, 6.5)]}]}


def pts(n):
    return np.array([[10 + n + dx * 0.3, 5 + dy * 0.3, 0.8, 1.0] for dx in range(-3, 4) for dy in range(-2, 3)], dtype=np.float32)


class Restore(unittest.TestCase):
    """Luat nam o bien toan cuc cua qc: tra lai sau moi test."""

    def setUp(self):
        self._saved = ({k: getattr(qc, k) for k in qc.CONFIG_KEYS}, set(qc.DISABLED_CHECKS))

    def tearDown(self):
        for k, v in self._saved[0].items():
            setattr(qc, k, v)
        qc.DISABLED_CHECKS = self._saved[1]


class TestValidate(Restore):
    def test_accepts_partial_values(self):
        vals, dis = rl.validate({"YAW_JUMP_DEG": 45}, ["BAD_SIZE"])
        self.assertEqual(vals["YAW_JUMP_DEG"], 45.0)
        self.assertEqual(dis, {"BAD_SIZE"})
        self.assertEqual(vals["TRACK_SIZE_TOL"], qc.TRACK_SIZE_TOL)        # khoa khong nhac toi giu nguyen

    def test_rejects_unknown_key(self):
        with self.assertRaises(ValueError):
            rl.validate({"PRIOR_SIZE": {}}, [])
        with self.assertRaises(ValueError):
            rl.validate({"SIZE_SOURCE": "data"}, [])                          # khong chinh duoc trong extension

    def test_rejects_out_of_range_both_ends(self):
        for k, v in (("YAW_JUMP_DEG", 5), ("YAW_JUMP_DEG", 175), ("MAX_OCCLUDED_FRAMES", 0), ("LOW_FRAC", 0.95),
                     ("TRACK_SIZE_TOL", 0.0), ("SCOPE_MARGIN_M", -1)):
            with self.subTest(k=k, v=v), self.assertRaises(ValueError):
                rl.validate({k: v}, [])

    def test_accepts_boundaries(self):
        for k, v in (("YAW_JUMP_DEG", 10), ("HEADING_FLIP_DEG", 180), ("MAX_OCCLUDED_FRAMES", 40), ("SCOPE_MARGIN_M", 0)):
            with self.subTest(k=k):
                rl.validate({k: v}, [])

    def test_rejects_wrong_types(self):
        for k, v in (("LOW_FRAC", "0.2"), ("LOW_FRAC", True), ("MAX_OCCLUDED_FRAMES", True), ("LOW_FRAC", None), ("RIDER_INSIDE_BOX", 1), ("RIDER_INSIDE_BOX", "true")):
            with self.subTest(k=k, v=v), self.assertRaises(ValueError):
                rl.validate({k: v}, [])
        with self.assertRaises(ValueError):
            rl.validate([], [])
        with self.assertRaises(ValueError):
            rl.validate({}, "BAD_SIZE")

    def test_warn_must_be_below_error(self):
        for lo, hi in rl.ORDERED:
            with self.subTest(lo=lo), self.assertRaises(ValueError):
                rl.validate({lo: rl.EDITABLE[hi][4] if rl.EDITABLE[hi][4] < 1 else 0.5, hi: rl.EDITABLE[hi][3]}, [])
        with self.assertRaises(ValueError):
            rl.validate({"YAW_JUMP_DEG": 100, "YAW_JUMP_ERR_DEG": 100}, [])                 # bang nhau cung sai

    def test_unknown_checker(self):
        with self.assertRaises(ValueError):
            rl.validate({}, ["NOPE"])

    def test_int_kind_is_int(self):
        vals, _ = rl.validate({"MAX_OCCLUDED_FRAMES": 8.0}, [])
        self.assertIsInstance(vals["MAX_OCCLUDED_FRAMES"], int)

    def test_every_editable_default_is_valid(self):
        rl.validate({}, [])                                                  # mac dinh phai hop le
        for k in rl.EDITABLE:
            self.assertIn(rl.EDITABLE[k][0], rl.CHECKS, k)


class TestRuleSet(Restore):
    def test_set_applies_to_qc_and_reset_restores(self):
        r = rl.RuleSet()
        r.set({"YAW_JUMP_DEG": 30}, ["BAD_SIZE"], save=False)
        self.assertEqual(qc.YAW_JUMP_DEG, 30)
        self.assertEqual(qc.DISABLED_CHECKS, {"BAD_SIZE"})
        self.assertTrue(r.modified)
        r.reset()
        self.assertEqual(qc.YAW_JUMP_DEG, r.defaults["YAW_JUMP_DEG"])
        self.assertEqual(qc.DISABLED_CHECKS, set())
        self.assertFalse(r.modified)

    def test_set_replaces_not_accumulates(self):
        r = rl.RuleSet()
        r.set({"YAW_JUMP_DEG": 30}, [], save=False)
        r.set({"MIN_SPEED": 2.0}, [], save=False)
        self.assertEqual(qc.YAW_JUMP_DEG, r.defaults["YAW_JUMP_DEG"])       # lan sau khong nhac toi => ve mac dinh
        self.assertEqual(qc.MIN_SPEED, 2.0)

    def test_failed_set_changes_nothing(self):
        r = rl.RuleSet()
        before = rl.current_values()
        with self.assertRaises(ValueError):
            r.set({"YAW_JUMP_DEG": 30, "LOW_FRAC": 5}, [], save=False)
        self.assertEqual(rl.current_values(), before)

    def test_persists_across_instances_and_stores_only_diff(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rules.json")
            r = rl.RuleSet(path)
            r.set({"YAW_JUMP_DEG": 30}, ["OVERLAP"])
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved, {"preset": "", "values": {"YAW_JUMP_DEG": 30.0}, "toggled": ["OVERLAP"], "frame": {}})
            qc.YAW_JUMP_DEG = 60
            qc.DISABLED_CHECKS = set()
            r2 = rl.RuleSet(path)                                           # "khoi dong lai server"
            self.assertEqual(qc.YAW_JUMP_DEG, 30.0)
            self.assertEqual(qc.DISABLED_CHECKS, {"OVERLAP"})
            self.assertEqual(r2.defaults["YAW_JUMP_DEG"], 60)
            r2.reset()
            self.assertFalse(os.path.exists(path))

    def test_rules_id_changes_with_every_input_and_is_stable(self):
        r = rl.RuleSet()
        base = r.rules_id()
        self.assertEqual(base, r.rules_id())
        r.set({"YAW_JUMP_DEG": 30}, [], save=False)
        a = r.rules_id()
        self.assertNotEqual(a, base)
        r.set({}, ["BAD_SIZE"], save=False)
        b = r.rules_id()
        self.assertNotIn(b, (a, base))
        r.set({}, [], save=False)
        self.assertEqual(r.rules_id(), base)                                # tro ve luat cu => ma cu

    def test_rules_id_depends_on_guideline_table(self):
        r = rl.RuleSet()
        base = r.rules_id()
        old = guideline.GUIDELINE_HASH
        try:
            guideline.GUIDELINE_HASH = "deadbeef"
            self.assertNotEqual(r.rules_id(), base)
        finally:
            guideline.GUIDELINE_HASH = old

    def test_spec_lists_every_editable_param(self):
        spec = rl.RuleSet().spec()
        self.assertEqual(set(spec), set(rl.EDITABLE))
        self.assertEqual(spec["YAW_JUMP_DEG"]["default"], rl.RuleSet().defaults["YAW_JUMP_DEG"])


class TestServiceRun(Restore):
    def make(self):
        svc = qs.QcService(str(paths.PROFILE))
        for n in range(3):
            svc.cache.put("j", n, 10, pts(n))
        return svc

    def qc_run(self, svc):
        return svc.run({"job": "j", "annotations": json.loads(json.dumps(ANN)), "labels": LABELS, "frame_names": ["a", "b", "c"]})

    def issues(self, res):
        return {i for it in res["items"] for i in it["issues"]}

    def test_default_run_flags_drift_and_carries_rules_id(self):
        svc = self.make()
        res = self.qc_run(svc)
        self.assertIn("TRACK_SIZE_DRIFT", self.issues(res))
        self.assertEqual(res["rules_id"], svc.ruleset.rules_id())
        self.assertFalse(res["rules_modified"])

    def test_disabled_checker_disappears_from_items_and_suggestions(self):
        svc = self.make()
        svc.ruleset.set({}, ["TRACK_SIZE_DRIFT"], save=False)
        res = self.qc_run(svc)
        self.assertNotIn("TRACK_SIZE_DRIFT", self.issues(res))
        self.assertEqual(self.issues(res), set())                           # frame 2 chi la box lech: BAD_SIZE chi xet keyframe chuan
        svc.ruleset.set({"BAD_SIZE_REFERENCE_ONLY": False}, ["TRACK_SIZE_DRIFT"], save=False)
        self.assertIn("BAD_SIZE", self.issues(self.qc_run(svc)))            # bo gioi han: checker khac khong bi anh huong
        self.assertTrue(res["rules_modified"])
        svc.ruleset.set({}, ["TRACK_SIZE_DRIFT", "BAD_SIZE"], save=False)
        res = self.qc_run(svc)
        self.assertEqual(res["items"], [])
        self.assertEqual(res["stats"]["suggestions"], 0)                    # goi y cua checker da tat cung mat
        self.assertNotIn("QC_SUGGESTION", json.dumps(res["plan"]["create"]))

    def test_job_without_ego_pose_never_flags_heading_or_motion(self):
        """Loi that tren job CVAT khong co ego pose: toa do ego khien moi xe 'chay nguoc' (56 co HEADING_REVERSED gia)."""
        svc = self.make()
        assert not svc.meta                                                  # khong co --meta => khong co ego pose
        ann = {"shapes": [], "tracks": [{"id": 4, "label_id": 1, "shapes": [
            dict(cuboid(0, 10.0), points=[10.0, 5.0, 0.8, 0, 0, 3.14159, 4.5, 1.9, 1.6] + [0] * 7),
            dict(cuboid(1, 35.0), points=[35.0, 5.0, 0.8, 0, 0, 3.14159, 4.5, 1.9, 1.6] + [0] * 7),
            dict(cuboid(2, 60.0), points=[60.0, 5.0, 0.8, 0, 0, 3.14159, 4.5, 1.9, 1.6] + [0] * 7)]}]}
        for n in range(3):
            svc.cache.put("j2", n, 10, pts(n))
        res = svc.run({"job": "j2", "annotations": ann, "labels": LABELS, "frame_names": ["a", "b", "c"]})
        found = {i for it in res["items"] for i in it["issues"]}
        self.assertNotIn("HEADING_REVERSED", found)
        self.assertNotIn("IMPLAUSIBLE_MOTION", found)
        self.assertTrue(any("ego pose" in w for w in res["warnings"]))        # va van noi ro la da bo qua

    def test_loosened_threshold_removes_flag(self):
        svc = self.make()
        svc.ruleset.set({"TRACK_SIZE_TOL": 0.5, "TRACK_SIZE_ERR": 0.9}, [], save=False)      # 44% < 50%
        self.assertNotIn("TRACK_SIZE_DRIFT", self.issues(self.qc_run(svc)))

    def test_rules_id_differs_between_runs_with_different_rules(self):
        svc = self.make()
        a = self.qc_run(svc)["rules_id"]
        svc.ruleset.set({}, ["TRACK_SIZE_DRIFT"], save=False)
        self.assertNotEqual(a, self.qc_run(svc)["rules_id"])

    def test_flag_note_carries_rules_tag(self):
        svc = self.make()
        res = self.qc_run(svc)
        self.assertTrue(res["can_write"])
        self.assertIn("[luat tuy-chinh:%s]" % svc.ruleset.rules_id(), json.dumps(res["plan"]["update"], ensure_ascii=False))
        svc.ruleset.set({"YAW_JUMP_DEG": 45}, [], save=False)
        res = self.qc_run(svc)
        self.assertIn("[luat tuy-chinh:%s*]" % svc.ruleset.rules_id(), json.dumps(res["plan"]["update"], ensure_ascii=False))   # dau * = luat da chinh

    def test_note_stays_within_1000_chars(self):
        svc = self.make()
        res = self.qc_run(svc)
        for body in (res["plan"]["update"],):
            for t in body.get("tracks", []):
                for s in t["shapes"]:
                    for a in s.get("attributes", []):
                        self.assertLessEqual(len(str(a["value"])), 1000)


class TestHttpRules(ServerCase, Restore):
    def test_put_requires_token(self):
        self.assertEqual(self.http.call("PUT", "/rules", {"reset": True}, token=None)[0], 401)
        self.assertEqual(self.http.call("PUT", "/rules", {"reset": True}, token="sai")[0], 401)

    def test_put_invalid_is_400_and_changes_nothing(self):
        before = self.http.call("GET", "/rules")[1]["rules_id"]
        for body in ({"values": {"YAW_JUMP_DEG": 1}}, {"values": {"HACK": 1}}, {"disabled": ["X"]},
                     {"values": {"YAW_JUMP_DEG": 100, "YAW_JUMP_ERR_DEG": 90}}):
            with self.subTest(body=body):
                code, out, _ = self.http.call("PUT", "/rules", body)
                self.assertEqual(code, 400)
                self.assertIn("error", out)
        self.assertEqual(self.http.call("GET", "/rules")[1]["rules_id"], before)

    def test_put_valid_then_get_reflects_and_reset_restores(self):
        base = self.http.call("GET", "/rules")[1]
        self.assertFalse(base["modified"])
        code, out, _ = self.http.call("PUT", "/rules", {"values": {"YAW_JUMP_DEG": 40}, "disabled": ["OVERLAP"]})
        self.assertEqual(code, 200)
        self.assertTrue(out["modified"])
        self.assertEqual(out["values"]["YAW_JUMP_DEG"], 40)
        self.assertEqual(out["disabled"], ["OVERLAP"])
        self.assertNotEqual(out["rules_id"], base["rules_id"])
        self.assertEqual(self.http.call("GET", "/rules")[1]["rules_id"], out["rules_id"])
        code, out, _ = self.http.call("PUT", "/rules", {"reset": True})
        self.assertEqual(code, 200)
        self.assertEqual(out["rules_id"], base["rules_id"])
        self.assertFalse(out["modified"])

    def test_preset_switch_over_http(self):
        base = self.http.call("GET", "/rules")[1]
        self.assertEqual({p["id"] for p in base["presets"]}, {"guideline_v1", "guideline_plus", "nuscenes", "n2_04c"})
        self.assertEqual(self.http.call("PUT", "/rules", {"preset": "nuscenes"}, token=None)[0], 401)
        code, out, _ = self.http.call("PUT", "/rules", {"preset": "nuscenes"})
        self.assertEqual((code, out["preset"], out["size_source"]), (200, "nuscenes", "data"))
        self.assertNotEqual(out["rules_id"], base["rules_id"])
        code, out, _ = self.http.call("PUT", "/rules", {"preset": "nope"})
        self.assertEqual(code, 400)
        self.assertEqual(self.http.call("GET", "/rules")[1]["preset"], "nuscenes")      # loi khong doi gi
        code, out, _ = self.http.call("PUT", "/rules", {"preset": "guideline_v1"})
        self.assertEqual((code, out["size_source"]), (200, "guideline"))

    def test_rules_exposes_editable_spec_without_token_leak(self):
        body = self.http.call("GET", "/rules")[1]
        self.assertEqual(set(body["editable"]), set(rl.EDITABLE))
        self.assertNotIn(TOKEN, json.dumps(body))


class TestPresets(Restore):
    def test_both_presets_exist_and_point_to_real_files(self):
        pre = rl.load_presets()
        self.assertEqual(set(pre), {"guideline_v1", "guideline_plus", "nuscenes", "n2_04c"})
        for p in pre.values():
            self.assertTrue((paths.CONFIGS / p["profile"]).exists(), p["profile"])
            self.assertTrue((paths.CONFIGS / p["config"]).exists(), p["config"])
            self.assertTrue(p["name"] and p["desc"])

    def test_default_is_the_topic_preset(self):
        """Mac dinh bam dung de tai N2-04C: nuScenes + dung 4 kiem tra cua de."""
        svc = qs.QcService(None)
        self.assertEqual(svc.preset_id, "n2_04c")
        self.assertEqual(rl.DEFAULT_PRESET, "n2_04c")
        self.assertEqual((qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX), ("data", False))
        self.assertEqual(svc.profile_name, "profile_nuscenes.json")
        on = set(rl.CHECKS) - svc.ruleset.disabled
        self.assertEqual(on, {"LOW_LIDAR_PTS", "BAD_SIZE", "OVERLAP", "HEADING_REVERSED"})     # it diem, kich thuoc, chong nhau, huong nguoc
        self.assertEqual(svc.ruleset.frame, {"front_axis": "+x", "ground_z": 0.0})
        self.assertFalse(svc.ruleset.modified)

    def test_topic_preset_lowers_the_lidar_threshold_without_touching_the_shared_config(self):
        svc = qs.QcService(None)
        self.assertEqual(qc.LOW_FRAC, 0.05)
        self.assertEqual(svc.ruleset.defaults["LOW_FRAC"], 0.05)          # la mac dinh cua bo luat, khong phai "da chinh"
        self.assertFalse(svc.ruleset.modified)
        svc.select_preset("nuscenes")                                      # cung config_nuscenes.json: phai giu 0.2
        self.assertEqual(qc.LOW_FRAC, 0.2)
        svc.select_preset("n2_04c")
        self.assertEqual(qc.LOW_FRAC, 0.05)

    def test_guideline_v1_is_still_available(self):
        svc = qs.QcService(None, preset="guideline_v1")
        self.assertEqual(svc.preset_id, "guideline_v1")
        self.assertEqual((qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX), ("guideline", True))
        self.assertEqual(svc.profile_name, "profile.json")

    def test_nuscenes_preset_uses_data_sizes_and_separate_rider(self):
        svc = qs.QcService(None, preset="nuscenes")
        self.assertEqual((qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX), ("data", False))
        self.assertEqual(svc.profile_name, "profile_nuscenes.json")

    def test_switch_restores_every_parameter_and_changes_rules_id(self):
        svc = qs.QcService(None, preset="guideline_v1")
        a = svc.ruleset.rules_id()
        svc.select_preset("nuscenes")
        self.assertEqual((qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX), ("data", False))
        b = svc.ruleset.rules_id()
        svc.select_preset("guideline_v1")
        self.assertEqual((qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX), ("guideline", True))
        self.assertEqual(svc.ruleset.rules_id(), a)                          # quay lai thi ma cu
        self.assertNotEqual(a, b)

    def test_switch_drops_edits_and_disabled_checkers(self):
        svc = qs.QcService(None, preset="guideline_v1")
        svc.ruleset.set({"YAW_JUMP_DEG": 30}, ["OVERLAP"], save=False)
        svc.select_preset("nuscenes")
        self.assertFalse(svc.ruleset.modified)
        self.assertEqual(qc.DISABLED_CHECKS, svc.ruleset.default_disabled)           # chi con checker tat san cua bo nuScenes
        self.assertNotIn("OVERLAP", qc.DISABLED_CHECKS)
        self.assertEqual(qc.YAW_JUMP_DEG, svc.ruleset.defaults["YAW_JUMP_DEG"])

    def test_unknown_preset_changes_nothing(self):
        svc = qs.QcService(None, preset="guideline_v1")
        before = svc.ruleset.rules_id()
        with self.assertRaises(ValueError):
            svc.select_preset("khong-co")
        self.assertEqual(svc.ruleset.rules_id(), before)
        self.assertEqual(svc.preset_id, "guideline_v1")

    def test_choice_and_edits_survive_restart_and_explicit_preset_wins(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rules.json")
            svc = qs.QcService(None, rules_file=path)
            svc.select_preset("nuscenes")
            svc.ruleset.set({"YAW_JUMP_DEG": 30}, ["OVERLAP"])
            want = svc.ruleset.rules_id()
            qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX = "guideline", True             # "khoi dong lai": nap lai tu file
            qc.YAW_JUMP_DEG, qc.DISABLED_CHECKS = 60, set()
            svc2 = qs.QcService(None, rules_file=path)
            self.assertEqual(svc2.preset_id, "nuscenes")
            self.assertEqual((qc.SIZE_SOURCE, qc.YAW_JUMP_DEG, qc.DISABLED_CHECKS), ("data", 30, {"OVERLAP"}))
            self.assertEqual(svc2.ruleset.rules_id(), want)
            svc3 = qs.QcService(None, rules_file=path, preset="guideline_v1")   # --preset ro rang thang luat da luu
            self.assertEqual(svc3.preset_id, "guideline_v1")
            self.assertFalse(svc3.ruleset.modified)                              # chinh sua cua preset khac khong bi mang sang

    def test_reset_keeps_the_chosen_preset(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rules.json")
            svc = qs.QcService(None, rules_file=path)
            svc.select_preset("nuscenes")
            svc.ruleset.set({"YAW_JUMP_DEG": 30}, [])
            svc.ruleset.reset()
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"preset": "nuscenes", "values": {}, "toggled": [], "frame": {}})
            self.assertEqual(qs.QcService(None, rules_file=path).preset_id, "nuscenes")

    def test_strict_preset_turns_off_exactly_the_non_guideline_checks(self):
        svc = qs.QcService(None, preset="guideline_v1")
        self.assertEqual(svc.preset_id, "guideline_v1")
        want = {c for c, src in rl.CHECK_SOURCE.items() if src != "guideline"}
        self.assertEqual(want, {"LOW_LIDAR_PTS", "BOX_OFFSET", "OVERLAP", "YAW_JUMP", "IMPLAUSIBLE_MOTION"})
        self.assertEqual(svc.ruleset.disabled, want)
        self.assertEqual(qc.DISABLED_CHECKS, want)
        self.assertFalse(svc.ruleset.modified)                              # tat san theo bo luat khong tinh la "da chinh"

    def test_plus_preset_enables_everything_with_same_sizes(self):
        svc = qs.QcService(None, preset="guideline_plus")
        self.assertEqual(svc.ruleset.disabled, set())
        self.assertEqual((qc.SIZE_SOURCE, qc.TRACK_SIZE_TOL), ("guideline", 0.05))
        self.assertEqual(svc.profile_name, "profile.json")
        self.assertNotEqual(svc.ruleset.rules_id(), qs.QcService(None, preset="guideline_v1").ruleset.rules_id())

    def test_toggling_a_default_off_check_marks_modified_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rules.json")
            svc = qs.QcService(None, rules_file=path, preset="guideline_v1")
            base = svc.ruleset.rules_id()
            svc.ruleset.set({}, sorted(svc.ruleset.default_disabled - {"LOW_LIDAR_PTS"}))      # bat lai LOW_LIDAR_PTS
            self.assertTrue(svc.ruleset.modified)
            self.assertNotIn("LOW_LIDAR_PTS", qc.DISABLED_CHECKS)
            self.assertNotEqual(svc.ruleset.rules_id(), base)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["toggled"], ["LOW_LIDAR_PTS"])
            qc.DISABLED_CHECKS = set()
            svc2 = qs.QcService(None, rules_file=path)
            self.assertNotIn("LOW_LIDAR_PTS", svc2.ruleset.disabled)
            self.assertIn("BOX_OFFSET", svc2.ruleset.disabled)                              # cac checker khac giu mac dinh
            svc2.ruleset.reset()
            self.assertEqual(svc2.ruleset.disabled, svc2.ruleset.default_disabled)
            self.assertFalse(svc2.ruleset.modified)

    def test_old_format_file_with_full_disabled_list_does_not_re_enable_checks(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rules.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"preset": "guideline_v1", "values": {}, "disabled": []}, f)      # file cu: khong co `toggled`
            svc = qs.QcService(None, rules_file=path)
            self.assertEqual(svc.ruleset.disabled, {"LOW_LIDAR_PTS", "BOX_OFFSET", "OVERLAP", "YAW_JUMP", "IMPLAUSIBLE_MOTION"})

    def test_switching_preset_resets_to_that_presets_default_toggles(self):
        svc = qs.QcService(None, preset="guideline_v1")
        svc.select_preset("guideline_plus")
        self.assertEqual(qc.DISABLED_CHECKS, set())
        svc.select_preset("guideline_v1")
        self.assertEqual(qc.DISABLED_CHECKS, svc.ruleset.default_disabled)
        self.assertTrue(qc.DISABLED_CHECKS)

    def _issues_with_empty_boxes(self, preset):
        """Xe ba keyframe, point cloud nam xa box (0 diem trong box): LOW_LIDAR_PTS la luat cua tool, khong co trong guideline."""
        svc = qs.QcService(None, preset=preset)
        far = np.array([[100 + dx * 0.3, 100 + dy * 0.3, 0.8, 1.0] for dx in range(-3, 4) for dy in range(-2, 3)], dtype=np.float32)
        for n in range(3):
            svc.cache.put("j", n, 10, far)
        ann = {"shapes": [], "tracks": [{"id": 4, "label_id": 1, "shapes": [cuboid(0, 10.0), cuboid(1, 11.0), cuboid(2, 12.0)]}]}
        res = svc.run({"job": "j", "annotations": ann, "labels": LABELS, "frame_names": ["a", "b", "c"]})
        return {i for it in res["items"] for i in it["issues"]}

    def test_strict_preset_does_not_report_tool_invented_flags_but_plus_does(self):
        self.assertEqual(self._issues_with_empty_boxes("guideline_v1"), set())
        self.assertIn("LOW_LIDAR_PTS", self._issues_with_empty_boxes("guideline_plus"))

    def test_every_check_has_a_source_and_label(self):
        self.assertEqual(set(rl.CHECK_SOURCE), set(rl.CHECKS))
        self.assertTrue(set(rl.CHECK_SOURCE.values()) <= set(rl.SOURCE_LABEL))
        svc = qs.QcService(None, preset="guideline_v1")
        for c in qs.describe_rules(svc)["checks"]:
            self.assertEqual(c["source"], rl.CHECK_SOURCE[c["id"]])
            self.assertTrue(c["source_label"])

    def test_note_tag_carries_preset_id(self):
        svc = qs.QcService(None, preset="guideline_v1")
        for n in range(3):
            svc.cache.put("j", n, 10, pts(n))
        res = svc.run({"job": "j", "annotations": json.loads(json.dumps(ANN)), "labels": LABELS, "frame_names": ["a", "b", "c"]})
        self.assertIn("[luat guideline_v1:%s]" % svc.ruleset.rules_id(), json.dumps(res["plan"]["update"], ensure_ascii=False))


class TestGuidelineFile(unittest.TestCase):
    def test_file_matches_module_and_covers_8_classes(self):
        with open(guideline.GUIDELINE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual(len(d["SIZE_TABLE"]), 8)
        self.assertEqual(set(d["SIZE_TABLE"]), set(guideline.SIZE_TABLE))
        self.assertEqual(set(d["SIZE_TOL"]), set(d["SIZE_TABLE"]))
        self.assertEqual(set(d["SCOPE_M"]), set(d["SIZE_TABLE"]))
        for cls, dims in d["SIZE_TABLE"].items():
            self.assertEqual(len(dims), 3, cls)
            for lo, hi in dims:
                self.assertLess(lo, hi, cls)
        self.assertEqual(guideline.SCOPE_M["Barrier"], 30)
        self.assertEqual(guideline.LONG_SIDE_ACROSS_HEADING, {"Barrier"})

    def test_edited_table_takes_effect_for_guideline_profile(self):
        """Doi bang guideline co hieu luc ngay (khong can sinh lai profile): Car dai toi da 5.3 -> 4.0 thi xe 4.5 m bi bat."""
        old = guideline.SIZE_TABLE["Car"]
        try:
            guideline.SIZE_TABLE["Car"] = ((3.8, 4.0), (1.70, 2.10), (1.40, 2.10))
            from cuboidqc.cvat import runner
            ann = {"shapes": [], "tracks": [{"id": 1, "label_id": 1, "shapes": [cuboid(0, 10.0, 4.8)]}]}
            res = runner.analyze_job(ann, {1: "Car"}, [{"sample_token": "f0"}], {0: pts(0)}, str(paths.PROFILE))
            self.assertIn("BAD_SIZE", {r[3] for r in res["rows"]})
        finally:
            guideline.SIZE_TABLE["Car"] = old


if __name__ == "__main__":
    unittest.main()


class TestSchemaProblems(unittest.TestCase):
    """Thieu label / thuoc tinh de ghi co: gom thanh it thong bao, co dau, khong lap lai moi label."""

    def lab(self, name, attrs=()):
        return {"id": 1, "name": name, "attributes": [{"id": 1, "name": a} for a in attrs]}

    def test_complete_schema_has_no_problems(self):
        labels = [self.lab("Car", ("qc_issue", "qc_note")), self.lab("QC_SUGGESTION", ("issue", "target", "note"))]
        self.assertEqual(qs.QcService.schema_problems(labels), [])

    def test_labels_missing_the_same_attributes_share_one_message(self):
        labels = [self.lab(n) for n in ("Car", "Truck", "Bus")] + [self.lab("QC_SUGGESTION", ("issue", "target", "note"))]
        probs = qs.QcService.schema_problems(labels)
        grouped = [p for p in probs if "qc_issue" in p]
        self.assertEqual(len(grouped), 1)
        self.assertIn("3 label", grouped[0])
        for n in ("Car", "Truck", "Bus"):
            self.assertIn(n, grouped[0])
        self.assertTrue(any("khóa" in p for p in probs))                      # noi ro vi sao nut Ghi bi khoa

    def test_different_gaps_are_reported_separately_and_complete_label_is_not(self):
        labels = [self.lab("Car", ("qc_issue",)), self.lab("Truck"), self.lab("Bus", ("qc_issue", "qc_note")),
                  self.lab("QC_SUGGESTION", ("issue", "target", "note"))]
        text = " ".join(qs.QcService.schema_problems(labels))
        self.assertIn("qc_note ở 1 label: Car", text)
        self.assertIn("qc_issue, qc_note ở 1 label: Truck", text)
        self.assertNotIn("Bus", text)

    def test_missing_suggestion_label_and_diacritics(self):
        probs = qs.QcService.schema_problems([self.lab("Car", ("qc_issue", "qc_note"))])
        self.assertEqual(probs[0], "Thiếu label QC_SUGGESTION (cần cho cuboid gợi ý)")
        self.assertFalse(any("thieu" in p or "Thieu" in p for p in probs))
