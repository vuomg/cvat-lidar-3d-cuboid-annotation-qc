"""Unit test chi tiet cho cac ham loi (core) it duoc kiem truc tiep: khoang cach/bin, nguong LiDAR,
khoang kich thuoc, cap class cho phep chong nhau, huong di chuyen (bien), goi y sua, doc point cloud.
Chay: python -W error::ResourceWarning -m unittest discover -s tests
"""
import math
import os
import struct
import sys
import tempfile
import json
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.core import qc as qc  # noqa: E402
from cuboidqc.core import fixes as fixes  # noqa: E402
from cuboidqc.core import lidar as lidar  # noqa: E402


# Cac test trong file nay kiem luat theo QUY UOC nuScenes / thong ke tu du lieu; guideline (mac dinh moi) duoc test o test_guideline.py
def setUpModule():
    global _OLD
    _OLD = (qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX)
    qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX = "data", False


def tearDownModule():
    qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX = _OLD


def quat(yaw):
    return [math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]


def ann(token, x=0.0, y=0.0, z=0.0, size=(2.0, 4.0, 1.5), yaw=0.0, sample="s0", **kw):
    a = {"token": token, "sample_token": sample, "translation": [x, y, z], "size": list(size),
         "rotation": quat(yaw)}
    a.update(kw)
    return a


class TestHelpers(unittest.TestCase):
    def test_percentile(self):
        self.assertEqual(qc.percentile([5], 50), 5)
        self.assertEqual(qc.percentile([1, 2, 3, 4], 0), 1)
        self.assertEqual(qc.percentile([1, 2, 3, 4], 100), 4)
        self.assertAlmostEqual(qc.percentile([1, 2, 3, 4], 50), 2.5)
        self.assertAlmostEqual(qc.percentile([0, 10], 25), 2.5)

    def test_min_pts_for(self):
        self.assertEqual(qc.min_pts_for("vehicle.car"), 5)
        self.assertEqual(qc.min_pts_for("human.pedestrian.adult"), 3)
        self.assertEqual(qc.min_pts_for("khong.biet"), qc.DEFAULT_MIN_PTS)

    def test_dist_bin_edges(self):
        self.assertEqual(qc.dist_bin(0), 0)
        self.assertEqual(qc.dist_bin(9.99), 0)
        self.assertEqual(qc.dist_bin(10), 1)       # canh thuoc bin tren
        self.assertEqual(qc.dist_bin(49.9), 4)
        self.assertEqual(qc.dist_bin(50), 5)
        self.assertEqual(qc.dist_bin(1000), 5)

    def test_bin_label(self):
        self.assertEqual(qc.bin_label(0), "0-10m")
        self.assertEqual(qc.bin_label(1), "10-20m")
        self.assertEqual(qc.bin_label(4), "40-50m")
        self.assertEqual(qc.bin_label(5), "50+m")

    def test_yaw_and_angle_diff(self):
        self.assertAlmostEqual(qc.yaw_of([1, 0, 0, 0]), 0)
        self.assertAlmostEqual(qc.yaw_of(quat(math.pi / 2)), math.pi / 2)
        self.assertAlmostEqual(qc.yaw_of(quat(-1.0)), -1.0)
        self.assertAlmostEqual(qc.angle_diff(math.pi - 0.1, -math.pi + 0.1), 0.2)   # vong qua +-pi
        self.assertAlmostEqual(qc.angle_diff(0.3, 0.3), 0)
        self.assertAlmostEqual(qc.angle_diff(0, math.pi), math.pi)


class TestPairAllowed(unittest.TestCase):
    def test_allowed_pairs_both_orders(self):
        self.assertTrue(qc.pair_allowed("vehicle.bicycle", "human.pedestrian.adult"))
        self.assertTrue(qc.pair_allowed("human.pedestrian.adult", "vehicle.bicycle"))
        self.assertTrue(qc.pair_allowed("vehicle.trailer", "vehicle.truck"))
        self.assertTrue(qc.pair_allowed("movable_object.barrier", "movable_object.trafficcone"))

    def test_not_allowed_pairs(self):
        self.assertFalse(qc.pair_allowed("vehicle.car", "vehicle.car"))
        self.assertFalse(qc.pair_allowed("vehicle.car", "vehicle.truck"))
        self.assertFalse(qc.pair_allowed("human.pedestrian.adult", "human.pedestrian.adult"))
        self.assertFalse(qc.pair_allowed("vehicle.car", "human.pedestrian.adult"))


class TestLidarExpectation(unittest.TestCase):
    def _data(self, n_boxes, pts, vis_level="4", cat="vehicle.car", d=5.0):
        anns = [{"token": "a%d" % i, "num_lidar_pts": pts, "visibility_token": "vt"} for i in range(n_boxes)]
        dist = {a["token"]: d for a in anns}
        return anns, [cat] * n_boxes, dist, {"vt": vis_level}

    def test_build_needs_min_samples(self):
        anns, cats, dist, vis = self._data(qc.MIN_BIN_SAMPLES - 1, 100)
        self.assertEqual(qc.build_pts_expect(anns, cats, dist, vis), {})

    def test_build_median_and_group_fallback(self):
        anns, cats, dist, vis = self._data(qc.MIN_BIN_SAMPLES, 100)
        e = qc.build_pts_expect(anns, cats, dist, vis)
        self.assertEqual(e[("vehicle.car", 0)], (100, qc.MIN_BIN_SAMPLES, "class"))
        self.assertEqual(e[("vehicle*", 0)], (100, qc.MIN_BIN_SAMPLES, "nhom"))

    def test_build_ignores_occluded_boxes(self):
        anns, cats, dist, vis = self._data(qc.MIN_BIN_SAMPLES, 100, vis_level="1")
        self.assertEqual(qc.build_pts_expect(anns, cats, dist, vis), {})

    def test_build_ignores_missing_distance_or_points(self):
        anns, cats, dist, vis = self._data(qc.MIN_BIN_SAMPLES, 100)
        self.assertEqual(qc.build_pts_expect(anns, cats, {}, vis), {})
        for a in anns:
            a["num_lidar_pts"] = None
        self.assertEqual(qc.build_pts_expect(anns, cats, dist, vis), {})

    def test_lookup_falls_back_to_group(self):
        e = {("vehicle*", 2): (50, 30, "nhom")}
        self.assertEqual(qc.lookup_expect(e, "vehicle.truck", 2), (50, 30, "nhom"))
        self.assertIsNone(qc.lookup_expect(e, "human.pedestrian.adult", 2))
        self.assertIsNone(qc.lookup_expect(e, "vehicle.truck", 3))

    def test_lookup_prefers_class_over_group(self):
        e = {("vehicle.car", 0): (90, 30, "class"), ("vehicle*", 0): (50, 30, "nhom")}
        self.assertEqual(qc.lookup_expect(e, "vehicle.car", 0)[2], "class")


class TestCheckLidar(unittest.TestCase):
    EXPECT = {("vehicle.car", 0): (100, 30, "class")}     # nguong = 0.2 * 100 = 20

    def _check(self, n, level="4", d=5.0, cat="vehicle.car", expect=None):
        a = {"token": "t", "num_lidar_pts": n, "visibility_token": "vt"}
        dist = {} if d is None else {"t": d}
        return qc.check_lidar(a, cat, dist, {"vt": level}, self.EXPECT if expect is None else expect)

    def test_enough_points_ok(self):
        self.assertIsNone(self._check(20))          # bang nguong => khong co
        self.assertIsNone(self._check(500))

    def test_just_below_threshold_visible_is_error(self):
        sev, detail = self._check(19)
        self.assertEqual(sev, "ERROR")
        self.assertIn("19 < 20", detail)

    def test_unknown_visibility_is_warning(self):
        self.assertEqual(self._check(5, level="2")[0], "WARNING")

    def test_occluded_is_info(self):
        self.assertEqual(self._check(5, level="1")[0], "INFO")
        self.assertEqual(self._check(5, level="v0-40")[0], "INFO")

    def test_sparse_region_not_judged(self):
        sparse = {("vehicle.car", 0): (qc.MIN_EXPECTED_MEDIAN - 1, 30, "class")}
        self.assertIsNone(self._check(0, expect=sparse))

    def test_no_num_lidar_pts_is_none(self):
        a = {"token": "t", "visibility_token": "vt"}
        self.assertIsNone(qc.check_lidar(a, "vehicle.car", {"t": 5}, {"vt": "4"}, self.EXPECT))

    def test_fixed_threshold_when_no_distance(self):
        self.assertIsNone(self._check(5, d=None))       # xe: nguong co dinh 5
        sev, detail = self._check(4, d=None)
        self.assertEqual(sev, "ERROR")
        self.assertIn("ngưỡng cố định", detail)

    def test_threshold_never_below_one(self):
        e = {("human.pedestrian.adult", 0): (qc.MIN_EXPECTED_MEDIAN, 30, "class")}   # 0.2*8 = 1.6 -> 2
        self.assertIsNone(self._check(2, cat="human.pedestrian.adult", expect=e))
        self.assertIsNotNone(self._check(1, cat="human.pedestrian.adult", expect=e))


class TestSizeRanges(unittest.TestCase):
    def test_prior_when_few_samples(self):
        r = qc.build_size_ranges([("vehicle.car", 1.9, 4.5, 1.6)] * 3)
        self.assertEqual(r["vehicle.car"][1], "prior")
        self.assertEqual(r["vehicle.car"][0], qc.PRIOR_SIZE["vehicle.car"])

    def test_unknown_class_few_samples_absent(self):
        self.assertEqual(qc.build_size_ranges([("khong.biet", 1, 1, 1)] * 3), {})

    def test_data_driven_range(self):
        rows = [("vehicle.car", 1.9, 4.5, 1.6)] * qc.MIN_SAMPLES_FOR_STATS
        dims, src = qc.build_size_ranges(rows)["vehicle.car"]
        self.assertTrue(src.startswith("data n=%d" % qc.MIN_SAMPLES_FOR_STATS))
        self.assertAlmostEqual(dims[0][0], 1.9)
        self.assertAlmostEqual(dims[1][1], 4.5)

    def test_data_range_padded_and_nonnegative(self):
        rows = [("c", 0.1 + 0.01 * i, 1, 1) for i in range(qc.MIN_SAMPLES_FOR_STATS)]
        lo, hi = qc.build_size_ranges(rows)["c"][0][0]
        self.assertGreaterEqual(lo, 0.0)
        self.assertGreater(hi, 0.1 + 0.01 * (qc.MIN_SAMPLES_FOR_STATS - 1) - 0.02)


class TestTrackCounting(unittest.TestCase):
    """Cac box cung track gan nhu giong het nhau: so VAT THE (track), khong phai so box, quyet dinh co du mau khong."""

    def _rows(self, n_boxes, n_tracks, cat="vehicle.car"):
        return [(cat, 1.9, 4.5, 1.6, "t%d" % (i % n_tracks)) for i in range(n_boxes)]

    def test_many_boxes_few_tracks_falls_back_to_prior(self):
        r = qc.build_size_ranges(self._rows(500, qc.MIN_TRACKS_FOR_STATS - 1))
        self.assertEqual(r["vehicle.car"][1], "prior")
        self.assertEqual(r["vehicle.car"][0], qc.PRIOR_SIZE["vehicle.car"])

    def test_few_tracks_unknown_class_is_absent(self):
        self.assertEqual(qc.build_size_ranges(self._rows(500, 2, cat="khong.biet")), {})

    def test_enough_boxes_and_tracks_uses_data(self):
        src = qc.build_size_ranges(self._rows(500, qc.MIN_TRACKS_FOR_STATS))["vehicle.car"][1]
        self.assertTrue(src.startswith("data n=500"))
        self.assertIn("tracks=%d" % qc.MIN_TRACKS_FOR_STATS, src)

    def test_enough_tracks_but_too_few_boxes_still_prior(self):
        r = qc.build_size_ranges(self._rows(qc.MIN_TRACKS_FOR_STATS, qc.MIN_TRACKS_FOR_STATS))
        self.assertLess(qc.MIN_TRACKS_FOR_STATS, qc.MIN_SAMPLES_FOR_STATS)
        self.assertEqual(r["vehicle.car"][1], "prior")

    def test_rows_without_track_count_as_distinct(self):          # tuong thich nguoc voi dinh dang 4 phan tu
        rows = [("vehicle.car", 1.9, 4.5, 1.6)] * qc.MIN_SAMPLES_FOR_STATS
        self.assertTrue(qc.build_size_ranges(rows)["vehicle.car"][1].startswith("data"))

    def test_class_medians_follow_same_rule(self):
        few = [ann("a%d" % i, size=(2.5, 9.0, 3.0), instance_token="T%d" % (i % 2)) for i in range(200)]
        m = fixes.class_medians(few, ["vehicle.car"] * 200)
        lo, hi = qc.PRIOR_SIZE["vehicle.car"][1]
        self.assertAlmostEqual(m["vehicle.car"][1], (lo + hi) / 2)           # prior, khong phai 9.0
        many = [ann("a%d" % i, size=(2.5, 9.0, 3.0), instance_token="T%d" % (i % qc.MIN_TRACKS_FOR_STATS))
                for i in range(200)]
        self.assertAlmostEqual(fixes.class_medians(many, ["vehicle.car"] * 200)["vehicle.car"][1], 9.0)

    def test_setting_is_configurable(self):
        self.assertIn("MIN_TRACKS_FOR_STATS", qc.CONFIG_KEYS)


class TestCheckSize(unittest.TestCase):
    R = {"c": (((1.0, 2.0), (3.0, 4.0), (1.0, 2.0)), "t")}

    def test_inside_ok(self):
        self.assertEqual(qc.check_size("c", (1.5, 3.5, 1.5), self.R), [])

    def test_boundary_inclusive(self):
        self.assertEqual(qc.check_size("c", (1.0, 4.0, 2.0), self.R), [])

    def test_unknown_class_ignored(self):
        self.assertEqual(qc.check_size("khac", (99, 99, 99), self.R), [])

    def test_warning_vs_error_above(self):
        self.assertEqual(qc.check_size("c", (2.5, 3.5, 1.5), self.R)[0][0], "WARNING")   # 2.5 <= 2*1.5
        self.assertEqual(qc.check_size("c", (3.5, 3.5, 1.5), self.R)[0][0], "ERROR")     # 3.5 > 3.0

    def test_warning_vs_error_below(self):
        self.assertEqual(qc.check_size("c", (0.8, 3.5, 1.5), self.R)[0][0], "WARNING")   # 0.8 >= 1/1.5
        self.assertEqual(qc.check_size("c", (0.5, 3.5, 1.5), self.R)[0][0], "ERROR")

    def test_reports_each_bad_dimension(self):
        issues = qc.check_size("c", (5.0, 9.0, 1.5), self.R)
        self.assertEqual(len(issues), 2)
        self.assertTrue(issues[0][1].startswith("w="))
        self.assertTrue(issues[1][1].startswith("l="))


class TestHeadingBoundaries(unittest.TestCase):
    """Van toc 5 m/s doc +x; yaw cua box duoc xoay de do lech xac dinh."""

    def _track(self, yaw_deg, x_step=2.5, cat="vehicle.car"):
        p = ann("p", 0, sample="s0", prev=None, next="a", instance_token="i")
        a = ann("a", x_step, sample="s1", yaw=math.radians(yaw_deg), prev="p", next="n")
        n = ann("n", 2 * x_step, sample="s2", prev="a", next=None)
        ts = {"s0": 0, "s1": 500000, "s2": 1000000}      # dt (p->n) = 1 s
        return [p, a, n], [cat] * 3, ts

    def _flags(self, *args, **kw):
        anns, cats, ts = self._track(*args, **kw)
        return [r for r in qc.check_heading(anns, cats, ts) if r[0]["token"] == "a"]

    def test_aligned_not_flagged(self):
        self.assertEqual(self._flags(0), [])

    def test_below_threshold_not_flagged(self):
        self.assertEqual(self._flags(qc.HEADING_FLIP_DEG - 1), [])

    def test_at_threshold_flagged(self):
        r = self._flags(qc.HEADING_FLIP_DEG + 1)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0][2], "ERROR")             # toc do 5 >= 3
        self.assertAlmostEqual(r[0][3], qc.HEADING_FLIP_DEG + 1, places=3)
        self.assertAlmostEqual(r[0][4], 5.0)

    def test_full_reverse_flagged(self):
        self.assertEqual(len(self._flags(180)), 1)

    def test_negative_angle_wraps(self):
        self.assertEqual(len(self._flags(-170)), 1)    # lech 170 do

    def test_slow_reverse_is_warning(self):
        r = self._flags(180, x_step=1.0)               # 2 m/s: >= MIN_SPEED, < HEADING_ERR_SPEED
        self.assertEqual(r[0][2], "WARNING")

    def test_too_slow_not_judged(self):
        self.assertEqual(self._flags(180, x_step=0.5), [])    # 1 m/s < MIN_SPEED

    def test_non_moving_class_ignored(self):
        self.assertEqual(self._flags(180, cat="human.pedestrian.adult"), [])

    def test_missing_neighbours_ignored(self):
        a = ann("a", 3, sample="s1", yaw=math.pi)
        self.assertEqual(qc.check_heading([a], ["vehicle.car"], {"s1": 0}), [])

    def test_bad_timestamps_ignored(self):
        anns, cats, _ = self._track(180)
        self.assertEqual(qc.check_heading(anns, cats, {"s0": 5, "s1": 5, "s2": 5}), [])   # dt = 0
        self.assertEqual(qc.check_heading(anns, cats, {}), [])


class TestOverlapFilters(unittest.TestCase):
    def test_far_apart_skipped(self):
        a, b = ann("a", 0), ann("b", 50)
        self.assertEqual(qc.check_overlap([a, b], ["vehicle.car"] * 2), [])

    def test_different_samples_not_compared(self):
        a, b = ann("a", 0, sample="s0"), ann("b", 0, sample="s1")
        self.assertEqual(qc.check_overlap([a, b], ["vehicle.car"] * 2), [])

    def test_identical_boxes_error(self):
        r = qc.check_overlap([ann("a"), ann("b")], ["vehicle.car"] * 2)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0][4], "ERROR")
        self.assertAlmostEqual(r[0][5], 1.0)

    def test_allowed_pair_skipped(self):
        r = qc.check_overlap([ann("a", size=(0.8, 1.8, 1.7)), ann("b", size=(0.5, 0.5, 1.7))],
                             ["vehicle.bicycle", "human.pedestrian.adult"])
        self.assertEqual(r, [])

    def test_touching_boxes_not_flagged(self):
        r = qc.check_overlap([ann("a", 0), ann("b", 0, y=2.0)], ["vehicle.car"] * 2)   # w=2: chi cham canh
        self.assertEqual(r, [])

    def test_vertical_separation_not_flagged(self):
        r = qc.check_overlap([ann("a", z=0), ann("b", z=5)], ["vehicle.car"] * 2)
        self.assertEqual(r, [])

    def test_missing_geometry_skipped(self):
        r = qc.check_overlap([{"token": "a", "sample_token": "s0", "size": [1, 1, 1]}, ann("b")],
                             ["vehicle.car"] * 2)
        self.assertEqual(r, [])

    def test_overlap_3d_symmetry_and_containment(self):
        big, small = ann("a", size=(4, 4, 2)), ann("b", size=(1, 1, 1))
        i1, c1 = qc.overlap_3d(big, small)
        i2, c2 = qc.overlap_3d(small, big)
        self.assertAlmostEqual(i1, i2)
        self.assertAlmostEqual(c1, 1.0)
        self.assertAlmostEqual(i1, 1.0 / 32.0)       # 1 / (32 + 1 - 1)


class TestFixesBasics(unittest.TestCase):
    def test_box_of_uses_given_yaw(self):
        a = ann("a", 1, 2, 3, size=(1, 2, 3), yaw=0.5)
        self.assertAlmostEqual(fixes.box_of(a)["yaw"], 0.5)
        self.assertEqual(fixes.box_of(a, 1.25)["yaw"], 1.25)
        b = fixes.box_of(a)
        b["translation"][0] = 99
        self.assertEqual(a["translation"][0], 1)       # khong tham chieu chung

    def test_class_medians(self):
        anns = [ann("a%d" % i, size=(1, 2 + i, 3)) for i in range(fixes.qc.MIN_SAMPLES_FOR_STATS)]
        m = fixes.class_medians(anns, ["x"] * len(anns))
        self.assertAlmostEqual(m["x"][1], qc.percentile(sorted(2 + i for i in range(len(anns))), 50))
        small = fixes.class_medians([ann("a")] * 3, ["vehicle.car"] * 3)
        lo, hi = qc.PRIOR_SIZE["vehicle.car"][0]
        self.assertAlmostEqual(small["vehicle.car"][0], (lo + hi) / 2)
        self.assertEqual(fixes.class_medians([ann("a")] * 3, ["khong.biet"] * 3), {})

    def test_fix_size_only_changes_bad_dimensions(self):
        ranges = {"c": (((1, 2), (3, 4), (1, 2)), "t")}
        med = {"c": [1.5, 3.5, 1.5]}
        a = ann("a", size=(1.5, 9.0, 1.5))
        f = fixes.fix_size(a, "c", ranges, med)
        self.assertEqual(f["kind"], "resize")
        self.assertEqual(f["box"]["size"], [1.5, 3.5, 1.5])
        self.assertEqual(a["size"], [1.5, 9.0, 1.5])     # khong sua ban goc
        self.assertIsNone(fixes.fix_size(ann("a", size=(1.5, 3.5, 1.5)), "c", ranges, med))
        self.assertIsNone(fixes.fix_size(a, "khac", ranges, med))

    def test_fix_size_by_track_rules(self):
        others = [ann("o%d" % i, size=(2.0, 4.0, 1.5)) for i in range(4)]
        bad = ann("a", size=(2.0, 9.0, 1.5))
        f = fixes.fix_size_by_track(bad, others)
        self.assertEqual(f["basis"], "track")
        self.assertEqual(f["box"]["size"], [2.0, 4.0, 1.5])
        self.assertIsNone(fixes.fix_size_by_track(bad, others[:2]))                     # it frame khac
        self.assertIsNone(fixes.fix_size_by_track(ann("a", size=(2.0, 4.05, 1.5)), others))   # da khop (<=2%)
        mixed = [ann("m%d" % i, size=(2.0, 4.0 + 3 * i, 1.5)) for i in range(4)]
        self.assertIsNone(fixes.fix_size_by_track(bad, mixed))                           # track khong nhat quan

    def test_fix_heading_flip_vs_align(self):
        a = ann("a", yaw=0.3)
        flip = fixes.fix_heading(a, 175, 0.0)
        self.assertEqual(flip["kind"], "flip_yaw")
        self.assertAlmostEqual(flip["box"]["yaw"], 0.3 + math.pi)
        edge = fixes.fix_heading(a, 150, 0.0)
        self.assertEqual(edge["kind"], "flip_yaw")            # |150-180| = 30: van la lat
        align = fixes.fix_heading(a, 140, 1.1)
        self.assertEqual(align["kind"], "align_yaw")
        self.assertAlmostEqual(align["box"]["yaw"], 1.1)

    def test_fix_overlap_duplicate_keeps_more_points(self):
        a, b = ann("a", num_lidar_pts=3), ann("b", num_lidar_pts=50)
        self.assertEqual(fixes.fix_overlap(a, b, "c", "c", 0.9, 0.95)["kind"], "delete")
        self.assertEqual(fixes.fix_overlap(a, b, "c", "c", 0.9, 0.95)["delete"], "a")
        self.assertEqual(fixes.fix_overlap(b, a, "c", "c", 0.9, 0.95)["kind"], "review")

    def test_fix_overlap_exactly_one_side_deleted_on_tie(self):
        a, b = ann("a", num_lidar_pts=7), ann("b", num_lidar_pts=7)
        kinds = sorted([fixes.fix_overlap(a, b, "c", "c", 0.9, 0.95)["kind"],
                        fixes.fix_overlap(b, a, "c", "c", 0.9, 0.95)["kind"]])
        self.assertEqual(kinds, ["delete", "review"])

    def test_fix_overlap_not_duplicate_is_review(self):
        a, b = ann("a"), ann("b")
        self.assertEqual(fixes.fix_overlap(a, b, "x", "y", 0.9, 0.95)["kind"], "review")   # khac class
        self.assertEqual(fixes.fix_overlap(a, b, "c", "c", 0.3, 0.95)["kind"], "review")   # IoU thap

    def test_apply_fix(self):
        a = ann("a", 1, 2, 0, yaw=0.0)
        self.assertIsNone(fixes.apply_fix(a, {"kind": "delete"}))
        self.assertIs(fixes.apply_fix(a, {"kind": "review", "box": None}), a)
        fx = {"kind": "flip_yaw", "box": {"translation": [5, 6, 0], "size": [1, 2, 3], "yaw": 1.2}}
        b = fixes.apply_fix(a, fx)
        self.assertEqual(b["translation"], [5, 6, 0])
        self.assertEqual(b["size"], [1, 2, 3])
        self.assertAlmostEqual(qc.yaw_of(b["rotation"]), 1.2)
        self.assertEqual(a["translation"], [1, 2, 0])      # ban goc khong doi
        self.assertEqual(b["token"], "a")


class TestRefit(unittest.TestCase):
    BOX = dict(size=(2.0, 4.0, 1.5))        # w=2, l=4, h=1.5, tam goc toa do, yaw 0

    def _cluster(self, cx, n_x=6, n_y=5, z=0.0):
        return [(cx - 0.5 + i * 0.2, -0.4 + j * 0.2, z) for i in range(n_x) for j in range(n_y)]

    def test_moves_box_to_dense_cluster(self):
        pts = self._cluster(3.0)
        nb, cur, best = fixes.refit_box(ann("a", **self.BOX), pts)
        self.assertEqual(cur, 0)
        self.assertEqual(best, len(pts))
        self.assertAlmostEqual(nb["translation"][0], 1.5, places=6)    # xa nhat co the: 1.5 m
        self.assertAlmostEqual(nb["translation"][1], 0.0, places=6)
        self.assertEqual(nb["size"], [2.0, 4.0, 1.5])                 # giu size / yaw
        self.assertAlmostEqual(nb["yaw"], 0.0)

    def test_shift_follows_box_yaw(self):
        pts = [(0.0 - v, u, 0.0) for (u, v, _z) in self._cluster(3.0)]   # cum nam doc theo +y
        nb, _cur, _best = fixes.refit_box(ann("a", yaw=math.pi / 2, **self.BOX), pts)
        self.assertAlmostEqual(nb["translation"][0], 0.0, places=6)
        self.assertAlmostEqual(nb["translation"][1], 1.5, places=6)

    def test_too_few_points_no_conclusion(self):
        nb, n, best = fixes.refit_box(ann("a", **self.BOX), [(0, 0, 0)] * (fixes.REFIT_MIN_PTS - 1))
        self.assertIsNone(nb)
        self.assertEqual((n, best), (fixes.REFIT_MIN_PTS - 1, 0))

    def test_already_well_placed_not_moved(self):
        nb, cur, best = fixes.refit_box(ann("a", **self.BOX), self._cluster(0.0))
        self.assertIsNone(nb)
        self.assertEqual(cur, best)

    def test_small_absolute_gain_not_moved(self):
        # 3 diem trong box, 4 diem o cho khac (x1.33 >= REFIT_GAIN nhung chi hon 1 diem < 5): khong dich
        pts = [(-1.5, 0, 0)] * 3 + [(3.4, 0, 0)] * 4 + [(-4.0, 0, 0)] * 2
        nb, cur, best = fixes.refit_box(ann("a", **self.BOX), pts)
        self.assertIsNone(nb)
        self.assertEqual((cur, best), (3, 4))

    def test_ground_points_excluded(self):
        ground = self._cluster(3.0, z=-0.7)     # thap hon day box + 0.15
        nb, n, _ = fixes.refit_box(ann("a", **self.BOX), ground)
        self.assertIsNone(nb)
        self.assertEqual(n, 0)

    def test_fix_lidar_branches(self):
        a = ann("a", **self.BOX)
        self.assertEqual(fixes.fix_lidar(a, None)["kind"], "review")
        self.assertIn("point cloud", fixes.fix_lidar(a, None)["text"])
        empty = fixes.fix_lidar(a, [(30, 30, 0)] * 20)
        self.assertEqual(empty["kind"], "review")
        self.assertIn("ma", empty["text"])
        moved = fixes.fix_lidar(a, self._cluster(3.0))
        self.assertEqual(moved["kind"], "refit")
        self.assertIsNotNone(moved["box"])


class TestBuildSuggestions(unittest.TestCase):
    def test_collects_all_issue_types(self):
        a, b = ann("a", num_lidar_pts=1, size=(2.0, 9.0, 1.5)), ann("b", num_lidar_pts=9)
        box = fixes.box_of(a)
        ctx = {"anns": [a, b], "cats": ["c", "c"],
               "ranges": {"c": (((1, 3), (3, 5), (1, 2)), "t")},
               "headings": [(b, "c", "ERROR", 175.0, 6.0, 0.0)],
               "overlaps": [(a, b, "c", "c", "ERROR", 0.9, 0.95)],
               "offsets": {"b": {"box": box, "shift": 1.0, "cur": 3, "best": 20}}}
        out = fixes.build_suggestions(ctx, medians={"c": [2.0, 4.0, 1.5]})
        self.assertEqual(out[("a", "BAD_SIZE")]["box"]["size"], [2.0, 4.0, 1.5])
        self.assertEqual(out[("b", "HEADING_REVERSED")]["kind"], "flip_yaw")
        self.assertEqual(out[("a", "OVERLAP")]["kind"], "delete")      # a it diem hon
        self.assertEqual(out[("b", "OVERLAP")]["kind"], "review")
        self.assertEqual(out[("b", "BOX_OFFSET")]["kind"], "refit")
        self.assertEqual(len(out), 5)

    def test_delete_suggestion_survives_a_later_non_duplicate_overlap(self):
        a, b, c = ann("a", num_lidar_pts=1), ann("b", num_lidar_pts=9), ann("c", num_lidar_pts=9)
        ctx = {"anns": [a, b, c], "cats": ["c", "c", "c"], "ranges": {}, "headings": [],
               "overlaps": [(a, b, "c", "c", "ERROR", 0.9, 0.95), (a, c, "c", "c", "WARNING", 0.1, 0.2)]}
        for order in (ctx["overlaps"], ctx["overlaps"][::-1]):
            out = fixes.build_suggestions(dict(ctx, overlaps=order), medians={})
            self.assertEqual(out[("a", "OVERLAP")]["kind"], "delete")

    def test_lidar_suggestions_skip_info_and_other_issues(self):
        a = ann("a", sample="s0")
        ctx = {"anns": [a]}
        rows = [(0, "a", 0, "LOW_LIDAR_PTS", "INFO"), (0, "a", 0, "BAD_SIZE", "ERROR")]
        self.assertEqual(fixes.add_lidar_suggestions(ctx, rows, {}, None), {})
        rows = [(0, "a", 0, "LOW_LIDAR_PTS", "ERROR")]
        out = fixes.add_lidar_suggestions(ctx, rows, {}, None)
        self.assertEqual(out[("a", "LOW_LIDAR_PTS")]["kind"], "review")   # khong co point cloud


class TestInBox(unittest.TestCase):
    BOX = {"translation": [10, 0, 1], "size": (2.0, 4.0, 2.0), "yaw": 0.0}     # w=2, l=4, h=2

    def test_inside_returns_local_coordinates(self):
        u, v, dz = lidar.in_box((11, 0.5, 1.2), self.BOX)
        self.assertAlmostEqual(u, 1.0)
        self.assertAlmostEqual(v, 0.5)
        self.assertAlmostEqual(dz, 0.2)

    def test_boundary_inclusive_and_outside(self):
        self.assertIsNotNone(lidar.in_box((12, 1, 2), self.BOX))
        self.assertIsNone(lidar.in_box((12.01, 0, 1), self.BOX))     # qua chieu dai
        self.assertIsNone(lidar.in_box((10, 1.01, 1), self.BOX))     # qua chieu rong
        self.assertIsNone(lidar.in_box((10, 0, 2.01), self.BOX))     # qua chieu cao

    def test_rotated_box(self):
        box = dict(self.BOX, yaw=math.pi / 2)        # chieu dai doc theo +y
        self.assertIsNotNone(lidar.in_box((10, 1.9, 1), box))
        self.assertIsNone(lidar.in_box((11.9, 0, 1), box))


class TestLidarReader(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "v", ), exist_ok=True)
        os.makedirs(os.path.join(self.root, "samples", "LIDAR_TOP"), exist_ok=True)
        sd = [{"is_key_frame": True, "filename": "samples/LIDAR_TOP/%s.pcd.bin" % s, "sample_token": s,
               "ego_pose_token": "e", "calibrated_sensor_token": "c"} for s in ("s1", "s2", "s3")]
        sd.append({"is_key_frame": False, "filename": "sweeps/LIDAR_TOP/x.pcd.bin", "sample_token": "sw",
                   "ego_pose_token": "e", "calibrated_sensor_token": "c"})
        sd.append({"is_key_frame": True, "filename": "samples/CAM_FRONT/x.jpg", "sample_token": "cam",
                   "ego_pose_token": "e", "calibrated_sensor_token": "c"})
        tables = {"sample_data": sd,
                  "ego_pose": [{"token": "e", "rotation": [1, 0, 0, 0], "translation": [10, 20, 0]}],
                  "calibrated_sensor": [{"token": "c", "rotation": [1, 0, 0, 0], "translation": [0, 0, 1.8]}]}
        for name, rows in tables.items():
            with open(os.path.join(self.root, "v", name + ".json"), "w") as f:
                json.dump(rows, f)
        for s in ("s1", "s2"):
            self._write_pcd(s, [(1, 2, 3, 0.5, 1), (0, 0, 0, 0.1, 2)])

    def tearDown(self):
        self.tmp.cleanup()

    def _write_pcd(self, s, pts, extra=b""):
        with open(os.path.join(self.root, "samples", "LIDAR_TOP", s + ".pcd.bin"), "wb") as f:
            for p in pts:
                f.write(struct.pack("<5f", *p))
            f.write(extra)

    def test_quat_to_mat_rotates_about_z(self):
        R = lidar.quat_to_mat(quat(math.pi / 2))
        x, y, _z = lidar._apply(R, (0, 0, 0), (1, 0, 0))
        self.assertAlmostEqual(x, 0, places=9)
        self.assertAlmostEqual(y, 1, places=9)

    def test_only_lidar_keyframes_listed(self):
        L = lidar.Lidar(self.root, "v")
        self.assertEqual(sorted(L.frames), ["s1", "s2", "s3"])
        self.assertTrue(L.available("s1"))
        self.assertFalse(L.available("s3"))        # co ghi nhan nhung thieu file
        self.assertFalse(L.available("sw"))
        self.assertFalse(L.available("khong-co"))

    def test_points_global_transform(self):
        L = lidar.Lidar(self.root, "v")
        pts = L.points_global("s1")
        self.assertEqual(len(pts), 2)
        for got, want in zip(pts[0], (11.0, 22.0, 4.8)):    # +cam (0,0,1.8) roi +ego (10,20,0)
            self.assertAlmostEqual(got, want, places=5)
        self.assertIsNone(L.points_global("s3"))

    def test_truncated_file_ignores_partial_point(self):
        self._write_pcd("s1", [(1, 2, 3, 0, 0)], extra=b"\x00" * 7)
        self.assertEqual(len(lidar.Lidar(self.root, "v").points_global("s1")), 1)

    def test_cache_is_bounded(self):
        L = lidar.Lidar(self.root, "v", cache_size=1)
        L.points_global("s1")
        L.points_global("s2")
        self.assertEqual(list(L._cache), ["s2"])

    def test_numpy_matches_pure_python(self):
        if lidar.np is None:
            self.skipTest("khong co numpy")
        L = lidar.Lidar(self.root, "v")
        P = L.points_np("s1")
        self.assertEqual(P.shape, (2, 3))
        for got, want in zip(P[0], L.points_global("s1")[0]):
            self.assertAlmostEqual(got, want, places=5)
        self.assertIsNone(L.points_np("s3"))

    def test_get_lidar_is_shared(self):
        self.assertIs(lidar.get_lidar(self.root, "v"), lidar.get_lidar(self.root, "v"))


if __name__ == "__main__":
    unittest.main()


class TestMotionNeedsGlobalFrame(unittest.TestCase):
    """Khi job KHONG co ego pose, toa do chi o he ego: van toc suy ra gom ca chuyen dong cua xe thu => khong duoc dung
    de ket luan huong nguoc / chuyen dong vo ly (loi that: 56 co HEADING_REVERSED gia tren job khong co ego pose)."""

    def _track(self):
        # xe chay +x o 5 m/s nhung box quay nguoc 180 do; moi frame nhay 25 m (50 m/s) de co ca IMPLAUSIBLE_MOTION
        anns = [ann("p", 0, sample="s0", prev=None, next="a", instance_token="i"),
                ann("a", 25, sample="s1", yaw=math.pi, prev="p", next="n", instance_token="i"),
                ann("n", 50, sample="s2", prev="a", next=None, instance_token="i")]
        return anns, ["vehicle.car"] * 3, {"s0": 0, "s1": 500000, "s2": 1000000}

    def _issues(self, **kw):
        anns, cats, ts = self._track()
        rows, ctx = qc.analyze(anns, cats, {}, sample_ts=ts, **kw)
        return {r[3] for r in rows}, ctx

    def test_valid_motion_flags_heading_and_speed(self):
        issues, _ = self._issues()                                    # mac dinh: toa do global (nuScenes)
        self.assertIn("HEADING_REVERSED", issues)
        self.assertIn("IMPLAUSIBLE_MOTION", issues)

    def test_ego_only_coordinates_skip_heading_and_speed(self):
        issues, ctx = self._issues(motion_valid=False)
        self.assertNotIn("HEADING_REVERSED", issues)
        self.assertNotIn("IMPLAUSIBLE_MOTION", issues)
        self.assertEqual((ctx["headings"], ctx["speed_jumps"]), ([], []))

    def test_ego_only_coordinates_keep_frame_independent_checks(self):
        anns, cats, ts = self._track()
        anns[1]["size"] = [2.0, 6.0, 1.5]                              # track doi kich thuoc: khong phu thuoc he toa do
        rows, _ = qc.analyze(anns, cats, {}, sample_ts=ts, motion_valid=False)
        self.assertIn("TRACK_SIZE_DRIFT", {r[3] for r in rows})


class TestCompactNotes(unittest.TestCase):
    """Ghi chu ngan, giu dung thuat ngu / ky hieu (pts, IoU, yaw, w/l/h); khong cau dai."""

    def test_lidar_detail_is_key_value(self):
        expect = {("vehicle.car", 2): (22, 983, "class")}
        a = {"token": "t", "num_lidar_pts": 3, "visibility_token": "vt"}
        sev, detail = qc.check_lidar(a, "vehicle.car", {"t": 25.0}, {"vt": "4"}, expect)
        self.assertEqual(sev, "ERROR")
        self.assertTrue(detail.startswith("pts=3 < 4"), detail)
        self.assertIn("d=25 m", detail)
        self.assertIn("trung vị=22", detail)
        self.assertNotIn("num_lidar_pts", detail)

    def test_overlap_note(self):
        anns = [ann("a"), ann("b", x=0.5)]
        rows, _ = qc.analyze(anns, ["vehicle.car"] * 2, {}, sample_ts={"s0": 0})
        det = [r[5] for r in rows if r[3] == "OVERLAP"]
        self.assertTrue(det and det[0].startswith("IoU="), det)
        self.assertIn("chứa", det[0])
        self.assertRegex(det[0], r"với \S{1,8} \(")           # viewer.partner_of can mau nay

    def test_heading_note(self):
        anns = [ann("p", 0, sample="s0", prev=None, next="a", instance_token="i"),
                ann("a", 5, sample="s1", yaw=math.pi, prev="p", next="n", instance_token="i"),
                ann("n", 10, sample="s2", prev="a", next=None, instance_token="i")]
        rows, _ = qc.analyze(anns, ["vehicle.car"] * 3, {}, sample_ts={"s0": 0, "s1": 500000, "s2": 1000000})
        det = [r[5] for r in rows if r[3] == "HEADING_REVERSED"]
        self.assertTrue(det and det[0].startswith("yaw lệch 180°"), det)
        self.assertNotIn("so với vận tốc", det[0])

    def test_fix_text_is_short_and_keeps_key_terms(self):
        text = fixes.fix_lidar({"token": "a"}, None)["text"]
        self.assertLessEqual(len(text), 60, text)
        self.assertIn("point cloud", text)
