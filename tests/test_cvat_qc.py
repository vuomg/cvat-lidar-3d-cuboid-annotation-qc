"""Test cvat_qc: phan tich job + ke hoach ghi nguoc (khong can CVAT that)."""
import json
import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cuboidqc.cvat import adapter as ca  # noqa: E402
from cuboidqc.cvat import runner as cq  # noqa: E402

LABELS = {"Car": 1, "Pedestrian": 2, "QC_SUGGESTION": 9}
ATTRS = {("Car", "qc_issue"): 11, ("Car", "qc_note"): 12, ("Pedestrian", "qc_issue"): 21,
         ("Pedestrian", "qc_note"): 22, ("QC_SUGGESTION", "issue"): 91, ("QC_SUGGESTION", "target"): 92,
         ("QC_SUGGESTION", "note"): 93}
ID2LABEL = {v: k for k, v in LABELS.items()}
EMPTY_PROFILE = {"size_ranges": {}, "pts_expect": [], "size_median": {}}


def shape(frame, x, y, yaw=0.0, size=(2.0, 4.0, 1.6), z=0.8, **kw):
    s = {"type": "cuboid", "frame": frame, "points": ca.box_to_points([x, y, z], size, yaw), "occluded": False,
         "outside": False, "z_order": 0, "rotation": 0.0, "attributes": []}
    s.update(kw)
    return s


def cloud(rng, center, size_wlh, yaw, n):
    w, l, h = size_wlh
    u, v = rng.uniform(-l / 2, l / 2, n), rng.uniform(-w / 2, w / 2, n)
    z = rng.uniform(center[2] - h / 2 + 0.25, center[2] + h / 2, n)
    c, s = math.cos(yaw), math.sin(yaw)
    return np.stack([center[0] + u * c - v * s, center[1] + u * s + v * c, z], axis=1)


def frames(n, speed=0.0):
    return [{"sample_token": "s%d" % i, "timestamp": i * 500000, "ego_translation": [speed * 0.5 * i, 0.0, 0.0],
             "ego_rotation": [1.0, 0.0, 0.0, 0.0], "name": "%06d.pcd" % i} for i in range(n)]


class TestAnalyze(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(1)

    def job(self, tracks, shapes=()):
        return {"version": 0, "tags": [], "shapes": list(shapes), "tracks": tracks}

    def test_shifted_box_flagged_with_suggestion_near_truth(self):
        pts = {0: cloud(self.rng, (10, 0, 0.8), (2, 4, 1.6), 0.0, 300)}
        # box ghi lech ngang 1.6 m
        ann = self.job([{"id": 5, "label_id": 1, "frame": 0, "attributes": [], "shapes": [shape(0, 10, 1.6)]}])
        res = cq.analyze_job(ann, ID2LABEL, frames(1), pts, EMPTY_PROFILE)
        fl = cq.summarize(res)
        self.assertEqual(list(fl), ["t5:0"])
        self.assertIn("BOX_OFFSET", fl["t5:0"]["issues"])
        fx = res["sugg"][("t5:0", "BOX_OFFSET")]
        self.assertEqual(fx["kind"], "refit")
        self.assertAlmostEqual(fx["box"]["translation"][1], 0.0, delta=0.26)

    def test_correct_box_not_flagged(self):
        pts = {0: cloud(self.rng, (10, 0, 0.8), (2, 4, 1.6), 0.0, 300)}
        ann = self.job([{"id": 5, "label_id": 1, "frame": 0, "attributes": [], "shapes": [shape(0, 10, 0.0)]}])
        res = cq.analyze_job(ann, ID2LABEL, frames(1), pts, EMPTY_PROFILE)
        self.assertEqual(cq.summarize(res), {})

    def test_reversed_heading_suggestion_in_ego_frame(self):
        """Xe chay +x 5 m/s trong global; ego dung yen. Yaw ghi nguoc -> goi y lat 180, yaw ket qua ~ 0."""
        fr = frames(3)
        shapes = [shape(i, 10 + 2.5 * i, 0.0, yaw=math.pi) for i in range(3)]
        ann = self.job([{"id": 1, "label_id": 1, "frame": 0, "attributes": [], "shapes": shapes}])
        pts = {i: cloud(self.rng, (10 + 2.5 * i, 0, 0.8), (2, 4, 1.6), 0.0, 200) for i in range(3)}
        res = cq.analyze_job(ann, ID2LABEL, fr, pts, EMPTY_PROFILE)
        fx = res["sugg"][("t1:1", "HEADING_REVERSED")]
        self.assertEqual(fx["kind"], "flip_yaw")
        self.assertAlmostEqual(abs(fx["box"]["yaw"]), 0.0, places=6)

    def test_heading_suggestion_accounts_for_ego_rotation(self):
        """Ego quay 90 do: goi y 'align_yaw' phai tinh theo he ego, khong phai he global."""
        fr = frames(3)
        for f in fr:
            f["ego_rotation"] = ca.quat_from_yaw(math.pi / 2)
        # trong ego, xe chay doc +y (toc do 5 m/s) nhung yaw ghi lech 130 do so voi huong chay (khong gan 180)
        yaw = math.pi / 2 + math.radians(130)
        shapes = [shape(i, 5.0, 10 + 2.5 * i, yaw=yaw) for i in range(3)]
        ann = self.job([{"id": 1, "label_id": 1, "frame": 0, "attributes": [], "shapes": shapes}])
        res = cq.analyze_job(ann, ID2LABEL, fr, {i: np.zeros((0, 3)) for i in range(3)}, EMPTY_PROFILE)
        fx = res["sugg"][("t1:1", "HEADING_REVERSED")]
        self.assertEqual(fx["kind"], "align_yaw")
        # xe chay doc +y trong ego (do ego quay, global khac) -> yaw mong muon ~ 90 do trong ego
        self.assertAlmostEqual(fx["box"]["yaw"], math.pi / 2, places=6)

    def test_no_points_still_runs_other_checks(self):
        ann = self.job([{"id": 1, "label_id": 1, "frame": 0, "attributes": [], "shapes": [shape(0, 10, 0)]}])
        res = cq.analyze_job(ann, ID2LABEL, frames(1), lambda i: None, EMPTY_PROFILE)
        self.assertEqual(cq.summarize(res), {})

    def test_summarize_merges_issues_and_takes_worst_severity(self):
        job = {"refs": {"a": {}}}
        res = {"rows": [("s", "a", "c", "BAD_SIZE", "WARNING", "d1"), ("s", "a", "c", "BOX_OFFSET", "ERROR", "d2"),
                        ("s", "b", "c", "LOW_LIDAR_PTS", "INFO", "d3")], "job": job}
        out = cq.summarize(res)
        self.assertEqual(list(out), ["a"])
        self.assertEqual(out["a"]["severity"], "ERROR")
        self.assertEqual(out["a"]["issues"], ["BAD_SIZE", "BOX_OFFSET"])


class TestTrackSizeFix(unittest.TestCase):
    def ann(self, size, token="x"):
        return {"token": token, "translation": [10, 0, 0.8], "size": list(size), "rotation": ca.quat_from_yaw(0.0)}

    def test_median_of_consistent_track(self):
        from cuboidqc.core import fixes as fixes
        others = [self.ann((0.65, 0.7, 1.75)) for _ in range(5)]
        fx = fixes.fix_size_by_track(self.ann((1.1, 1.2, 2.97)), others)
        self.assertEqual(fx["kind"], "resize")
        self.assertEqual(fx["box"]["size"], [0.65, 0.7, 1.75])
        self.assertEqual(fx["box"]["translation"], [10, 0, 0.8])            # chi doi kich thuoc

    def test_too_few_frames_gives_none(self):
        from cuboidqc.core import fixes as fixes
        self.assertIsNone(fixes.fix_size_by_track(self.ann((1.1, 1.2, 2.97)), [self.ann((0.65, 0.7, 1.75))] * 2))

    def test_inconsistent_track_gives_none(self):
        from cuboidqc.core import fixes as fixes
        others = [self.ann((0.5 + 0.3 * i, 0.7, 1.75)) for i in range(5)]      # kich thuoc nhay lung tung
        self.assertIsNone(fixes.fix_size_by_track(self.ann((1.1, 1.2, 2.97)), others))

    def test_tolerates_a_few_outlier_frames(self):
        from cuboidqc.core import fixes as fixes
        others = [self.ann((0.65, 0.7, 1.75)) for _ in range(9)] + [self.ann((1.2, 1.3, 3.0))]
        fx = fixes.fix_size_by_track(self.ann((1.1, 1.2, 2.97)), others)
        self.assertEqual(fx["box"]["size"], [0.65, 0.7, 1.75])

    def test_already_matching_size_gives_none(self):
        from cuboidqc.core import fixes as fixes
        others = [self.ann((0.65, 0.7, 1.75)) for _ in range(5)]
        self.assertIsNone(fixes.fix_size_by_track(self.ann((0.65, 0.7, 1.75)), others))

    def test_analyze_job_prefers_track_median_over_class_median(self):
        """Nguoi di bo ghi x1.7 o 1 frame: goi y phai ve DUNG kich thuoc track, khong phai trung vi class."""
        prof = {"size_ranges": {"human.pedestrian.adult": {"dims": [[0.3, 1.06], [0.3, 1.2], [1.2, 2.1]], "src": "data"}},
                "pts_expect": [], "size_median": {"human.pedestrian.adult": [0.7, 0.8, 1.6]}}
        shapes = [shape(i, 10, i, size=(0.65, 0.7, 1.75)) for i in range(6)]
        shapes[3] = shape(3, 10, 3, size=(1.1, 1.2, 2.97))
        ann = {"version": 0, "tags": [], "shapes": [], "tracks": [{"id": 4, "label_id": 2, "frame": 0, "attributes": [], "shapes": shapes}]}
        res = cq.analyze_job(ann, ID2LABEL, frames(6), lambda i: None, prof)
        fx = res["sugg"][("t4:3", "BAD_SIZE")]
        self.assertEqual(fx["box"]["size"], [0.65, 0.7, 1.75])


if __name__ == "__main__":
    unittest.main()
