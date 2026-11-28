"""Test cho cac luat lay tu 3D_Cuboid_Annotation_Guideline_V1:
bang kich thuoc (4.3), khoa kich thuoc +-5% theo track (4.1), yaw doi muot (muc 7), quy dao hop ly,
che >6 keyframe (4.2), pham vi khoang cach (muc 2), nguoi ngoi tren xe nam trong box Two_wheels (muc 2.1)."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.core import guideline as gl  # noqa: E402
from cuboidqc.core import qc as qc  # noqa: E402
from cuboidqc.core import fixes as fixes  # noqa: E402
from cuboidqc.cvat import adapter as ca  # noqa: E402
from cuboidqc.cvat import runner as cq  # noqa: E402

DT = 500000   # 0.5 s tinh bang micro-giay


def box(track, k, x=0.0, y=0.0, size=(1.9, 4.5, 1.6), yaw=0.0, pts=None, occluded=None, z=0.0):
    a = {"token": "%s_%d" % (track, k), "sample_token": "s%d" % k, "instance_token": track,
         "translation": [x, y, z], "size": list(size), "rotation": [math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)],
         "num_lidar_pts": pts, "visibility_token": "v4"}
    if occluded is not None:
        a["occluded"] = occluded
    return a


def ts(n):
    return {"s%d" % k: k * DT for k in range(n)}


class TestGuidelineTable(unittest.TestCase):
    def test_class_mapping(self):
        for cat, want in [("vehicle.car", "Car"), ("vehicle.truck", "Truck"), ("vehicle.trailer", "Trailer"),
                          ("vehicle.bus.rigid", "Bus"), ("vehicle.bus.bendy", "Bus"),
                          ("vehicle.construction", "Construction_vehicle"),
                          ("human.pedestrian.adult", "Pedestrian"), ("human.pedestrian.child", "Pedestrian"),
                          ("vehicle.motorcycle", "Two_wheels"), ("vehicle.bicycle", "Two_wheels"),
                          ("movable_object.barrier", "Barrier"), ("Car", "Car"), ("Two_wheels", "Two_wheels")]:
            self.assertEqual(gl.class_of(cat), want, cat)
        self.assertIsNone(gl.class_of("movable_object.trafficcone"))
        self.assertIsNone(gl.class_of("khong.biet"))

    def test_eight_classes_have_size_scope_and_tolerance(self):
        self.assertEqual(len(gl.SIZE_TABLE), 8)
        for c in gl.SIZE_TABLE:
            self.assertIn(c, gl.SCOPE_M)
            self.assertIn(c, gl.SIZE_TOL)
        self.assertEqual((gl.SCOPE_M["Car"], gl.SCOPE_M["Pedestrian"], gl.SCOPE_M["Barrier"]), (50, 40, 30))
        self.assertEqual((gl.SIZE_TOL["Truck"], gl.SIZE_TOL["Pedestrian"], gl.SIZE_TOL["Barrier"]), (0.05, 0.10, 0.10))

    def test_size_range_is_wlh_and_padded_by_tolerance(self):
        dims = gl.size_range_wlh("vehicle.car")                  # guideline Car: L 3.8-5.3, W 1.70-2.10, H 1.40-2.10
        (wlo, whi), (llo, lhi), (hlo, hhi) = dims
        self.assertAlmostEqual(llo, 3.8 * 0.95)
        self.assertAlmostEqual(lhi, 5.3 * 1.05)
        self.assertAlmostEqual(wlo, 1.70 * 0.95)
        self.assertAlmostEqual(hhi, 2.10 * 1.05)
        self.assertIsNone(gl.size_range_wlh("movable_object.trafficcone"))


class TestBarrierAxes(unittest.TestCase):
    """Guideline: 'Huong cua Barrier lay theo be ngang' -> yaw chay theo canh NGAN; canh dai nam ngang huong.
    Khop du lieu nuScenes (barrier w ~2.07 m, l ~0.64 m), nen bang Length 1.0-3.0 / Width 0.4-0.7 ung voi (w, l) cua tool."""

    def test_long_side_is_w_and_short_side_is_l(self):
        (wlo, whi), (llo, lhi), _h = gl.size_range_wlh("movable_object.barrier")
        self.assertAlmostEqual(wlo, 1.0 * 0.9)
        self.assertAlmostEqual(whi, 3.0 * 1.1)
        self.assertAlmostEqual(llo, 0.4 * 0.9)
        self.assertAlmostEqual(lhi, 0.7 * 1.1)

    def test_typical_nuscenes_barrier_passes_and_swapped_one_is_flagged(self):
        r = {"movable_object.barrier": (gl.size_range_wlh("movable_object.barrier"), "guideline")}
        self.assertEqual(qc.check_size("movable_object.barrier", (2.07, 0.64, 1.08), r), [])
        self.assertTrue(qc.check_size("movable_object.barrier", (0.64, 2.07, 1.08), r))      # ve nguoc huong: bi co

    def test_other_classes_not_swapped(self):
        (wlo, whi), (llo, lhi), _h = gl.size_range_wlh("vehicle.car")
        self.assertAlmostEqual(lhi, 5.3 * 1.05)
        self.assertAlmostEqual(whi, 2.10 * 1.05)


class TestSizeSource(unittest.TestCase):
    def setUp(self):
        self._old = qc.SIZE_SOURCE

    def tearDown(self):
        qc.SIZE_SOURCE = self._old

    def test_guideline_ranges_override_data(self):
        qc.SIZE_SOURCE = "guideline"
        rows = [("vehicle.car", 1.9, 4.5, 1.6, "t%d" % i) for i in range(200)]
        r = qc.build_size_ranges(rows)
        self.assertEqual(r["vehicle.car"][1], "guideline")
        self.assertEqual(r["vehicle.car"][0], gl.size_range_wlh("vehicle.car"))

    def test_class_not_in_guideline_keeps_old_logic(self):
        qc.SIZE_SOURCE = "guideline"
        r = qc.build_size_ranges([("movable_object.trafficcone", 0.4, 0.4, 0.8)] * 5)
        self.assertEqual(r["movable_object.trafficcone"][1], "prior")

    def test_data_mode_still_available(self):
        qc.SIZE_SOURCE = "data"
        rows = [("vehicle.car", 1.9, 4.5, 1.6, "t%d" % i) for i in range(200)]
        self.assertTrue(qc.build_size_ranges(rows)["vehicle.car"][1].startswith("data"))

    def test_checks_follow_the_guideline_table(self):
        qc.SIZE_SOURCE = "guideline"
        rows = [("vehicle.car", 1.9, 4.5, 1.6)]
        r = qc.build_size_ranges(rows)
        self.assertEqual(qc.check_size("vehicle.car", (1.9, 4.5, 1.6), r), [])
        self.assertEqual(qc.check_size("vehicle.car", (1.9, 5.5, 1.6), r), [])          # 5.5 <= 5.3 * 1.05 = 5.565
        self.assertEqual([s for s, _ in qc.check_size("vehicle.car", (1.9, 5.7, 1.6), r)], ["WARNING"])
        self.assertEqual([s for s, _ in qc.check_size("vehicle.car", (1.9, 9.0, 1.6), r)], ["ERROR"])
        rows = [("vehicle.truck", 2.5, 11.0, 3.8)]            # xe tai nang / dau keo hop le theo guideline
        self.assertEqual(qc.check_size("vehicle.truck", (2.5, 11.0, 3.8), qc.build_size_ranges(rows)), [])
        self.assertEqual(qc.check_size("human.pedestrian.adult", (0.6, 0.6, 1.7),
                                       qc.build_size_ranges([("human.pedestrian.adult", 0.6, 0.6, 1.7)])), [])


class TestTrackSizeLock(unittest.TestCase):
    def _flags(self, anns):
        return {r[0]["token"]: r for r in qc.check_track_size(anns, ["vehicle.car"] * len(anns))}

    def test_consistent_track_has_no_flag(self):
        anns = [box("A", k, pts=50 + k) for k in range(6)]
        self.assertEqual(self._flags(anns), {})

    def test_within_5_percent_ok(self):
        anns = [box("A", 0, pts=100), box("A", 1, size=(1.9, 4.5 * 1.049, 1.6), pts=50)]
        self.assertEqual(self._flags(anns), {})

    def test_over_5_percent_is_warning_against_densest_keyframe(self):
        anns = [box("A", k, pts=40) for k in range(5)] + [box("A", 5, size=(1.9, 4.9, 1.6), pts=3)]   # +8.9%
        f = self._flags(anns)
        self.assertEqual(list(f), ["A_5"])
        self.assertEqual(f["A_5"][2], "WARNING")

    def test_over_10_percent_is_error(self):
        anns = [box("A", k, pts=40) for k in range(5)] + [box("A", 5, size=(1.9, 5.3, 1.6), pts=3)]    # +17.8%
        self.assertEqual(self._flags(anns)["A_5"][2], "ERROR")

    def test_any_dimension_counts(self):
        anns = [box("A", 0, pts=90), box("A", 1, size=(1.9, 4.5, 1.9), pts=10)]                       # chi cao doi +18%
        self.assertEqual(list(self._flags(anns)), ["A_1"])

    def test_reference_keyframe_is_the_anchor_even_when_the_majority_differs(self):
        # guideline: kich thuoc khoa theo keyframe ro nhat. Keyframe chuan (200 diem) khac 5 keyframe con lai:
        # KHONG bao chinh no sai; cac frame con lai phai khop no (WARNING + nhac kiem lai moc, khong khang dinh ERROR)
        anns = [box("A", 0, size=(1.9, 5.4, 1.6), pts=200)] + [box("A", k, pts=20) for k in range(1, 6)]
        f = self._flags(anns)
        self.assertEqual(sorted(f), ["A_1", "A_2", "A_3", "A_4", "A_5"])
        self.assertNotIn("A_0", f)
        for r in f.values():
            self.assertEqual(r[2], "WARNING")
            self.assertIn("ĐA SỐ", r[3])
            self.assertIn("keyframe chuẩn", r[3])

    def test_minority_deviants_can_be_errors_and_name_the_reference(self):
        anns = [box("A", k, pts=40) for k in range(5)] + [box("A", 5, size=(1.9, 5.3, 1.6), pts=3)]
        r = self._flags(anns)["A_5"]
        self.assertEqual(r[2], "ERROR")
        self.assertNotIn("ĐA SỐ", r[3])
        self.assertIn("40 điểm", r[3])

    def test_reference_prefers_unoccluded_over_denser(self):
        # box bi che co nhieu diem hon nhung kich thuoc la suy luan: khong lam moc
        anns = [box("A", 0, size=(1.9, 5.4, 1.6), pts=90, occluded=True), box("A", 1, pts=50), box("A", 2, pts=40)]
        f = self._flags(anns)
        self.assertEqual(list(f), ["A_0"])                                    # moc la A_1 (khong che), A_0 lech +20%

    def test_reference_tie_prefers_nearest(self):
        a, b = box("A", 0, size=(1.9, 4.5, 1.6), pts=50), box("A", 1, size=(1.9, 5.4, 1.6), pts=50)
        dist = {a["token"]: 30.0, b["token"]: 8.0}
        f = {r[0]["token"]: r for r in qc.check_track_size([a, b], ["vehicle.car"] * 2, dist)}
        self.assertEqual(list(f), ["A_0"])                                    # A_1 gan hon nen la moc

    def test_non_reference_tokens(self):
        anns = [box("A", 0, pts=90), box("A", 1, pts=10), box("A", 2, pts=10), box("B", 0, pts=5)]
        self.assertEqual(qc.non_reference_tokens(anns, ["vehicle.car"] * 4), {"A_1", "A_2"})
        self.assertEqual(qc.non_reference_tokens([box("A", 0), box("A", 1)], ["vehicle.car"] * 2), set())   # khong co diem

    def test_without_points_uses_track_median(self):
        anns = [box("A", k) for k in range(5)] + [box("A", 5, size=(1.9, 5.4, 1.6))]
        self.assertEqual(list(self._flags(anns)), ["A_5"])

    def test_tracks_are_independent_and_singletons_ignored(self):
        anns = [box("A", 0, pts=9), box("B", 0, size=(2.5, 8.0, 3.0), pts=9), box("B", 1, size=(2.5, 8.0, 3.0), pts=9)]
        self.assertEqual(self._flags(anns), {})

    def test_missing_instance_token_is_skipped(self):
        a, b = box("A", 0, pts=9), box("A", 1, size=(1.9, 6.0, 1.6), pts=9)
        del a["instance_token"], b["instance_token"]
        self.assertEqual(self._flags([a, b]), {})


class TestYawJump(unittest.TestCase):
    def _run(self, yaws, cat="vehicle.car"):
        anns = [box("A", k, x=k * 0.1, yaw=math.radians(y)) for k, y in enumerate(yaws)]
        return {r[0]["token"]: r for r in qc.check_yaw_jumps(anns, [cat] * len(anns), ts(len(anns)))}

    def test_constant_yaw_ok(self):
        self.assertEqual(self._run([0, 0, 0, 0]), {})

    def test_isolated_spike_flags_only_the_spike(self):
        f = self._run([0, 0, 180, 0, 0])
        self.assertEqual(list(f), ["A_2"])
        self.assertEqual(f["A_2"][2], "ERROR")

    def test_step_change_flags_first_box_after_jump(self):
        f = self._run([0, 0, 0, 180, 180, 180])
        self.assertEqual(list(f), ["A_3"])

    def test_gradual_turn_ok(self):
        self.assertEqual(self._run([0, 30, 60, 90, 90]), {})

    def test_threshold(self):
        self.assertEqual(self._run([0, 0, 59, 59]), {})
        f = self._run([0, 0, 61, 61])
        self.assertEqual(f["A_2"][2], "WARNING")

    def test_wraps_around_pi(self):
        self.assertEqual(self._run([170, 170, -170, -170]), {})        # chi lech 20 do

    def test_works_for_stationary_vehicle(self):
        anns = [box("A", k, x=0.0, yaw=math.radians(180 if k == 2 else 0)) for k in range(4)]
        self.assertEqual(len(qc.check_yaw_jumps(anns, ["vehicle.car"] * 4, ts(4))), 1)

    def test_pedestrians_not_checked(self):
        self.assertEqual(self._run([0, 180, 0], cat="human.pedestrian.adult"), {})

    def test_needs_timestamps_for_order(self):
        anns = [box("A", k, yaw=math.radians(0 if k != 2 else 180)) for k in range(4)]
        self.assertEqual(qc.check_yaw_jumps(anns, ["vehicle.car"] * 4, {}), [])


class TestSpeed(unittest.TestCase):
    def _run(self, xs, cat="vehicle.car"):
        anns = [box("A", k, x=x) for k, x in enumerate(xs)]
        return {r[0]["token"]: r for r in qc.check_speed(anns, [cat] * len(anns), ts(len(anns)))}

    def test_normal_motion_ok(self):
        self.assertEqual(self._run([0, 5, 10, 15]), {})             # 10 m/s

    def test_teleporting_box_flagged_once(self):
        f = self._run([0, 5, 60, 15, 20])                           # box thu 3 nhay 55 m trong 0.5 s
        self.assertEqual(list(f), ["A_2"])

    def test_track_swap_flags_first_box_after_jump(self):
        f = self._run([0, 5, 10, 200, 205, 210])
        self.assertEqual(list(f), ["A_3"])

    def test_barrier_should_not_move(self):
        self.assertEqual(list(self._run([0, 0.1, 0.2], cat="movable_object.barrier")), [])
        self.assertEqual(list(self._run([0, 3, 3.1], cat="movable_object.barrier")), ["A_1"])

    def test_pedestrian_limit(self):
        self.assertEqual(list(self._run([0, 3, 6], cat="human.pedestrian.adult")), [])     # 6 m/s
        self.assertEqual(list(self._run([0, 12, 24], cat="human.pedestrian.adult")), ["A_1", "A_2"])

    def test_without_timestamps_nothing(self):
        anns = [box("A", k, x=k * 100.0) for k in range(3)]
        self.assertEqual(qc.check_speed(anns, ["vehicle.car"] * 3, {}), [])


class TestOcclusionRun(unittest.TestCase):
    def _run(self, flags):
        anns = [box("A", k, occluded=o) for k, o in enumerate(flags)]
        return [r[0]["token"] for r in qc.check_occlusion_runs(anns, ["vehicle.car"] * len(anns), ts(len(anns)))]

    def test_short_occlusion_ok(self):
        self.assertEqual(self._run([False, True, True, True, True, True, True, False]), [])       # khoang 6 frame

    def test_longer_than_six_frames_flagged_at_run_start(self):
        self.assertEqual(self._run([False, True, True, True, True, True, True, True, False]), ["A_1"])

    def test_run_reaching_end_of_track(self):
        self.assertEqual(self._run([False] + [True] * 7), ["A_1"])
        self.assertEqual(self._run([False] + [True] * 6), [])

    def test_two_short_runs_not_summed(self):
        self.assertEqual(self._run([True, True, True, False, True, True, True, False]), [])

    def test_data_without_occluded_attribute_is_ignored(self):
        anns = [box("A", k) for k in range(10)]
        self.assertEqual(qc.check_occlusion_runs(anns, ["vehicle.car"] * 10, ts(10)), [])


class TestScope(unittest.TestCase):
    def _flags(self, cat, d):
        a = box("A", 0)
        return qc.check_scope([a], [cat], {a["token"]: d})

    def test_vehicle_limit_50m(self):
        self.assertEqual(self._flags("vehicle.car", 51.9), [])          # trong sai so 2 m
        self.assertEqual(len(self._flags("vehicle.car", 52.5)), 1)

    def test_pedestrian_and_barrier_limits(self):
        self.assertEqual(self._flags("human.pedestrian.adult", 41), [])
        self.assertEqual(len(self._flags("human.pedestrian.adult", 43)), 1)
        self.assertEqual(len(self._flags("movable_object.barrier", 33)), 1)
        self.assertEqual(len(self._flags("vehicle.motorcycle", 43)), 1)

    def test_unknown_class_or_distance_ignored(self):
        self.assertEqual(self._flags("movable_object.trafficcone", 80), [])
        self.assertEqual(qc.check_scope([box("A", 0)], ["vehicle.car"], {}), [])


class TestRiderInsideBox(unittest.TestCase):
    def setUp(self):
        self._old = qc.RIDER_INSIDE_BOX
        self.anns = [box("A", 0, size=(0.8, 1.8, 1.7)), box("B", 0, size=(0.5, 0.5, 1.7))]
        self.cats = ["vehicle.motorcycle", "human.pedestrian.adult"]

    def tearDown(self):
        qc.RIDER_INSIDE_BOX = self._old

    def test_guideline_rider_belongs_inside_two_wheels_box(self):
        qc.RIDER_INSIDE_BOX = True
        self.assertFalse(qc.pair_allowed("vehicle.motorcycle", "human.pedestrian.adult"))
        self.assertEqual(len(qc.check_overlap(self.anns, self.cats)), 1)

    def test_nuscenes_convention_still_selectable(self):
        qc.RIDER_INSIDE_BOX = False
        self.assertTrue(qc.pair_allowed("vehicle.bicycle", "human.pedestrian.adult"))
        self.assertEqual(qc.check_overlap(self.anns, self.cats), [])

    def test_other_allowed_pairs_unchanged(self):
        qc.RIDER_INSIDE_BOX = True
        self.assertTrue(qc.pair_allowed("vehicle.trailer", "vehicle.truck"))
        self.assertTrue(qc.pair_allowed("movable_object.barrier", "movable_object.barrier"))

    def test_row_detail_explains_the_rule(self):
        qc.RIDER_INSIDE_BOX = True
        rows, _ = qc.analyze(self.anns, self.cats, {"v4": "4"})
        det = [r[5] for r in rows if r[3] == "OVERLAP"]
        self.assertTrue(det and all("Two_wheels" in d for d in det))


class TestAnalyzeIntegration(unittest.TestCase):
    def test_new_issues_appear_in_rows_and_ctx(self):
        anns = [box("A", k, x=k * 5.0, pts=60, yaw=math.radians(180 if k == 3 else 0)) for k in range(6)]
        anns[5]["size"] = [1.9, 5.5, 1.6]                      # +22% so voi keyframe day diem
        anns.append(box("B", 0, x=0.0, y=30.0))
        anns[-1]["translation"] = [60.0, 0.0, 0.0]            # xe cach 60 m
        dist = {a["token"]: math.hypot(a["translation"][0], a["translation"][1]) for a in anns}
        rows, ctx = qc.analyze(anns, ["vehicle.car"] * len(anns), {"v4": "4"}, dist=dist, sample_ts=ts(6))
        issues = {r[3] for r in rows}
        self.assertTrue({"TRACK_SIZE_DRIFT", "YAW_JUMP", "OUT_OF_SCOPE"} <= issues, issues)
        self.assertIn("size_drifts", ctx)
        self.assertIn("yaw_jumps", ctx)

    def test_config_keys_exposed(self):
        for k in ("SIZE_SOURCE", "TRACK_SIZE_TOL", "TRACK_SIZE_ERR", "YAW_JUMP_DEG", "YAW_JUMP_ERR_DEG",
                  "SPEED_LIMIT", "MAX_OCCLUDED_FRAMES", "SCOPE_MARGIN_M", "RIDER_INSIDE_BOX"):
            self.assertIn(k, qc.CONFIG_KEYS)


class TestSuggestionsAndAdapter(unittest.TestCase):
    def test_track_lock_suggestion_resizes_to_reference_and_is_not_auto(self):
        anns = [box("A", k, pts=40) for k in range(5)] + [box("A", 5, size=(1.9, 5.5, 1.6), pts=3)]
        rows, ctx = qc.analyze(anns, ["vehicle.car"] * 6, {"v4": "4"}, sample_ts=ts(6))
        sugg = fixes.build_suggestions(ctx)
        fx = sugg[("A_5", "TRACK_SIZE_DRIFT")]
        self.assertEqual(fx["kind"], "resize")
        self.assertEqual(fx["basis"], "track_lock")
        self.assertEqual(fx["box"]["size"], [1.9, 4.5, 1.6])
        self.assertFalse(cq._fix_allowed("conservative", fx, {"severity": "ERROR"}))
        self.assertTrue(cq._fix_allowed("all", fx, {"severity": "ERROR"}))

    def test_adapter_carries_occluded_and_frame(self):
        ann = {"shapes": [], "tracks": [{"id": 7, "label_id": 1, "shapes": [
            {"type": "cuboid", "frame": 3, "occluded": True, "outside": False,
             "points": [1, 2, 0, 0, 0, 0, 4.5, 1.9, 1.6] + [0] * 7}]}]}
        job = ca.load_job(ann, {1: "Car"})
        a = job["anns"][0]
        self.assertIs(a["occluded"], True)
        self.assertEqual(a["frame"], 3)


if __name__ == "__main__":
    unittest.main()


class TestBadSizeOnlyOnReferenceKeyframe(unittest.TestCase):
    """Guideline 4.1/7: kich thuoc lay tu keyframe chuan roi khoa; chi keyframe chuan phai nam trong bang 4.3."""

    def setUp(self):
        self._old = qc.BAD_SIZE_REFERENCE_ONLY

    def tearDown(self):
        qc.BAD_SIZE_REFERENCE_ONLY = self._old

    def _bad(self, flag):
        qc.BAD_SIZE_REFERENCE_ONLY = flag
        big = (1.9, 6.5, 1.6)                                    # Car dai 6.5 m: ngoai bang (<= 5.3 +5%)
        anns = [box("A", 0, size=big, pts=90), box("A", 1, size=big, pts=20), box("A", 2, size=big, pts=10)]
        rows, _ = qc.analyze(anns, ["vehicle.car"] * 3, {"v4": "4"})
        return sorted(r[1] for r in rows if r[3] == "BAD_SIZE")

    def test_only_reference_is_reported(self):
        self.assertEqual(self._bad(True), ["A_0"])               # A_1, A_2 bang keyframe chuan nen khong bao rieng

    def test_flag_off_reports_every_keyframe(self):
        self.assertEqual(self._bad(False), ["A_0", "A_1", "A_2"])

    def test_untracked_or_single_keyframe_still_checked(self):
        qc.BAD_SIZE_REFERENCE_ONLY = True
        a = box("A", 0, size=(1.9, 6.5, 1.6), pts=50)
        rows, _ = qc.analyze([a], ["vehicle.car"], {"v4": "4"})
        self.assertIn("BAD_SIZE", {r[3] for r in rows})

    def test_deviating_non_reference_is_still_caught_by_drift(self):
        qc.BAD_SIZE_REFERENCE_ONLY = True
        anns = [box("A", 0, pts=90), box("A", 1, size=(1.9, 7.0, 1.6), pts=10)]
        rows, _ = qc.analyze(anns, ["vehicle.car"] * 2, {"v4": "4"})
        issues = {(r[1], r[3]) for r in rows}
        self.assertIn(("A_1", "TRACK_SIZE_DRIFT"), issues)
        self.assertNotIn(("A_1", "BAD_SIZE"), issues)


class TestSizeLockOnlyForRigidObjects(unittest.TestCase):
    """Nguoi / xe 2 banh co nguoi doi hinh dang (cui, ngoi, len xuong xe): khong khoa kich thuoc theo track."""

    def setUp(self):
        self._old = qc.SIZE_LOCK_RIGID_ONLY

    def tearDown(self):
        qc.SIZE_LOCK_RIGID_ONLY = self._old

    def _flags(self, cat, flag=True):
        qc.SIZE_LOCK_RIGID_ONLY = flag
        anns = [box("A", 0, size=(0.6, 0.6, 1.7), pts=80), box("A", 1, size=(0.6, 0.6, 1.2), pts=20)]    # cao 1.7 -> 1.2 (cui/ngoi)
        return [r[0]["token"] for r in qc.check_track_size(anns, [cat] * 2)]

    def test_pedestrian_is_not_locked(self):
        self.assertEqual(self._flags("human.pedestrian.adult"), [])

    def test_two_wheels_are_not_locked(self):
        self.assertEqual(self._flags("vehicle.motorcycle"), [])
        self.assertEqual(self._flags("vehicle.bicycle"), [])

    def test_rigid_classes_are_locked(self):
        for cat in ("vehicle.car", "vehicle.truck", "vehicle.trailer", "vehicle.bus.rigid", "vehicle.construction",
                    "movable_object.barrier"):
            with self.subTest(cat=cat):
                self.assertEqual(self._flags(cat), ["A_1"])

    def test_switch_off_locks_everything_again(self):
        self.assertEqual(self._flags("human.pedestrian.adult", flag=False), ["A_1"])

    def test_unlocked_pedestrian_still_gets_per_keyframe_size_table_check(self):
        qc.SIZE_LOCK_RIGID_ONLY = True
        anns = [box("A", 0, size=(0.6, 0.6, 1.7), pts=80), box("A", 1, size=(0.6, 0.6, 3.5), pts=20)]       # cao 3.5 m: ngoai bang
        rows, _ = qc.analyze(anns, ["human.pedestrian.adult"] * 2, {"v4": "4"})
        issues = {(r[1], r[3]) for r in rows}
        self.assertIn(("A_1", "BAD_SIZE"), issues)                          # khong co moc khoa nen bang kich thuoc xet tung box
        self.assertNotIn(("A_1", "TRACK_SIZE_DRIFT"), issues)


class TestWrongClassSuggestion(unittest.TestCase):
    """Box nhan Bus nhung kich thuoc cua mot chiec Car: nghi gan sai class, KHONG keo box ve kich thuoc xe buyt."""

    def _fix(self, cat, size):
        from cuboidqc.core import fixes
        a = box("A", 0, size=size, pts=50)
        rng = {cat: (qc.guideline.size_range_wlh(cat), "guideline")}
        med = {cat: [2.7, 10.0, 3.45]}
        return fixes.fix_size(a, cat, rng, med)

    def test_classes_fitting(self):
        from cuboidqc.core import guideline
        self.assertEqual(guideline.classes_fitting((1.92, 4.53, 1.44)), ["Car", "Trailer"])      # ro-moc nho (2-5 m) cung khop
        self.assertEqual(guideline.classes_fitting((1.92, 4.53, 1.44), exclude="Car"), ["Trailer"])
        self.assertEqual(guideline.classes_fitting((9.0, 30.0, 9.0)), [])

    def test_car_sized_bus_gets_a_review_not_a_resize(self):
        f = self._fix("vehicle.bus.rigid", (1.92, 4.53, 1.44))                # w, l, h nhu o job 2876 (#13)
        self.assertEqual(f["kind"], "review")
        self.assertIsNone(f["box"])                                            # khong co box => khong bao gio tu ap dung
        self.assertIn("Car", f["text"])
        self.assertIn("kiểm tra lại class", f["text"])

    def test_size_fitting_no_class_still_gets_the_old_resize(self):
        f = self._fix("vehicle.bus.rigid", (2.5, 30.0, 3.2))                  # dai 30 m: khong khop class nao
        self.assertEqual(f["kind"], "resize")

    def test_not_applied_to_data_sourced_sizes(self):
        old = qc.SIZE_SOURCE
        qc.SIZE_SOURCE = "data"
        try:
            self.assertEqual(self._fix("vehicle.bus.rigid", (1.92, 4.53, 1.44))["kind"], "resize")
        finally:
            qc.SIZE_SOURCE = old
