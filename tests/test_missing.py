import json
import math
import os
import tempfile
import unittest

import numpy as np

from cuboidqc.core import missing as ms
from cuboidqc.cvat import adapter as ca


def det(x, y, score=0.8, cls="car", l=4.5, w=1.9, h=1.6, z=0.8, yaw=0.0):
    return [x, y, z, l, w, h, yaw, score, cls]


def dets(**models):
    """dets(a={0: [...]}, b={0: [...]}) -> {model: {frame: [det dict]}}"""
    return {m: {f: [ms._det(r) for r in rows] for f, rows in fr.items()} for m, fr in models.items()}


def track(key, label, frame_boxes):
    return {"key": key, "label": label, "shapes": [
        {"frame": f, "points": ca.box_to_points([x, y, 0.8], (1.9, 4.5, 1.6), 0.0), "outside": False, "occluded": False}
        for f, (x, y) in frame_boxes.items()]}


class TestVote(unittest.TestCase):
    def test_votes_counted_per_model_not_per_box(self):
        d = dets(a={0: [det(10, 0, 0.9), det(10.3, 0, 0.7)]}, b={0: [det(10.5, 0.2, 0.6)]})
        cl = ms.vote(d, 0)
        top = max(cl, key=lambda c: c["votes"])
        self.assertEqual(top["votes"], 2)
        self.assertEqual(top["models"], ["a", "b"])
        self.assertAlmostEqual(top["score"], 0.75)
        self.assertEqual(top["x"], 10)                     # box cua de xuat diem cao nhat
        self.assertEqual(sum(c["votes"] for c in cl), 3)  # de xuat thu hai cua model a thanh vat rieng

    def test_far_apart_not_merged(self):
        d = dets(a={0: [det(10, 0)]}, b={0: [det(13, 0)]})
        self.assertEqual(sorted(c["votes"] for c in ms.vote(d, 0)), [1, 1])

    def test_small_class_uses_tighter_distance(self):
        d = dets(a={0: [det(10, 0, cls="pedestrian", l=0.7, w=0.7)]}, b={0: [det(11.5, 0, cls="pedestrian", l=0.7, w=0.7)]})
        self.assertEqual(sorted(c["votes"] for c in ms.vote(d, 0)), [1, 1])
        d = dets(a={0: [det(10, 0)]}, b={0: [det(11.5, 0)]})
        self.assertEqual([c["votes"] for c in ms.vote(d, 0)], [2])

    def test_filters_score_class_and_range(self):
        d = dets(a={0: [det(10, 0, 0.2), det(20, 0, cls="traffic_cone"), det(45, 0, cls="pedestrian"),
                        det(45, 5, cls="car"), det(35, 0, cls="barrier")]})
        cl = ms.vote(d, 0)
        self.assertEqual([(c["x"], c["label"]) for c in cl], [(45, "Car")])

    def test_per_model_threshold(self):
        d = dets(a={0: [det(10, 0, 0.25)]}, b={0: [det(10, 0, 0.25)]})
        self.assertEqual([c["votes"] for c in ms.vote(d, 0, score_min={"a": 0.2, "b": 0.3})], [1])

    def test_label_is_score_weighted_majority(self):
        d = dets(a={0: [det(10, 0, 0.9, "truck")]}, b={0: [det(10, 0, 0.85, "car")]}, c={0: [det(10, 0, 0.8, "car")]})
        self.assertEqual(ms.vote(d, 0)[0]["label"], "Car")

    def test_max_range_matches_task_export(self):
        from cuboidqc.cvat import demo
        self.assertEqual(ms.MAX_RANGE, demo.MAX_RANGE)


class TestMissing(unittest.TestCase):
    def test_uncovered_object_with_enough_votes_is_flagged(self):
        d = dets(a={0: [det(10, 0), det(20, 5)]}, b={0: [det(10.2, 0), det(20.3, 5)]})
        tracks = [track("t1", "Car", {0: (10, 0.5)})]
        rows = ms.find_missing(d, tracks)
        self.assertEqual([(r["frame"], r["box"][:2]) for r in rows], [(0, [20, 5])])
        self.assertEqual(rows[0]["issue"], "MISSING_BOX")
        self.assertEqual(rows[0]["severity"], "WARNING")         # de xuat cua model: canh bao, khong chan nop
        self.assertIn("2/2 model", rows[0]["detail"])

    def test_single_vote_not_flagged(self):
        d = dets(a={0: [det(20, 5)]}, b={0: []})
        self.assertEqual(ms.find_missing(d, []), [])
        self.assertEqual(len(ms.find_missing(d, [], min_votes=1)), 1)

    def test_default_needs_every_model(self):
        """Mac dinh: moi model deu phai thay (2/3 bao nham gap ~3 lan tren pilot); van chon duoc so phieu khac."""
        d = dets(a={0: [det(20, 5, 0.9)]}, b={0: [det(20, 5, 0.9)]}, c={0: []})
        self.assertEqual(ms.find_missing(d, []), [])
        self.assertEqual([r["votes"] for r in ms.find_missing(d, [], min_votes=2)], [2])
        d = dets(a={0: [det(20, 5, 0.55)]}, b={0: [det(20, 5, 0.55)]}, c={0: [det(20, 5, 0.55)]})
        self.assertEqual([(r["votes"], r["severity"]) for r in ms.find_missing(d, [])], [(3, "WARNING")])

    def test_default_threshold_is_0_5_for_every_model(self):
        """0,5: bao nham tren 2 canh val giam tu 36 xuong 9 / 100 frame, bat duoc 83% -> 71% (cao hon khong bot bao nham)."""
        self.assertEqual(ms.MODEL_SCORE_MIN, {"transfusion_l": 0.5, "voxelnext": 0.5, "centerpoint_pp": 0.5})
        self.assertEqual(ms.SCORE_MIN, 0.5)                                         # model khac
        d = dets(transfusion_l={0: [det(20, 5, 0.48)]}, centerpoint_pp={0: [det(20, 5, 0.55)]})
        self.assertEqual([c["votes"] for c in ms.vote(d, 0)], [1])
        self.assertEqual([c["votes"] for c in ms.vote(d, 0, score_min=0.3)], [2])   # mot nguong chung van dung duoc

    def test_inside_long_box_counts_as_covered(self):
        bus = {"x": 0.0, "y": 0.0, "l": 12.0, "w": 2.5, "yaw": 0.0, "label": "Bus"}
        self.assertTrue(ms.covered({"x": 4.5, "y": 0.3, "label": "Car"}, [bus]))
        self.assertFalse(ms.covered({"x": 4.5, "y": 3.0, "label": "Car"}, [bus]))

    def test_other_frame_box_does_not_cover(self):
        d = dets(a={1: [det(10, 0)]}, b={1: [det(10, 0)]})
        self.assertEqual(len(ms.find_missing(d, [track("t1", "Car", {0: (10, 0)})])), 1)

    def test_outside_shape_ignored(self):
        t = track("t1", "Car", {0: (10, 0)})
        t["shapes"][0]["outside"] = True
        self.assertEqual(ms.annotated_boxes([t]), {})

    def test_point_filter_ignores_ground_layer(self):
        rng = np.random.default_rng(0)
        ground = np.c_[rng.uniform(18, 22, 200), rng.uniform(4, 6, 200), np.full(200, 0.05)]
        body = np.c_[rng.uniform(19, 21, 30), rng.uniform(4.5, 5.5, 30), rng.uniform(0.5, 1.4, 30)]
        d = dets(a={0: [det(20, 5)]}, b={0: [det(20, 5)]})
        self.assertEqual(ms.find_missing(d, [], clouds=[ground]), [])
        rows = ms.find_missing(d, [], clouds=[np.r_[ground, body]])
        self.assertEqual(rows[0]["pts"], 30)

    def test_load_detections_merges_files(self):
        with tempfile.TemporaryDirectory() as td:
            for name in ("m1", "m2"):
                with open(os.path.join(td, name + ".json"), "w", encoding="utf-8") as f:
                    json.dump({"model": name, "frames": {"0": [det(1, 2)], "3": []}}, f)
            d = ms.load_detections([os.path.join(td, n + ".json") for n in ("m1", "m2")])
        self.assertEqual(sorted(d), ["m1", "m2"])
        self.assertEqual(d["m1"][0][0]["label"], "Car")
        self.assertEqual(d["m2"][3], [])


class TestEval(unittest.TestCase):
    def test_clean_gt_drops_inserted_and_restores_originals(self):
        from cuboidqc.evaluation import missing_eval as me
        orig = ca.box_to_points([10, 0, 0.8], (1.9, 4.5, 1.6), 0.0)
        neutral = {"tracks": [track("t1", "Car", {0: (12, 0)}), track("dup01", "Car", {0: (10, 0)})]}
        inj = [{"kind": "offset_car", "track": "t1", "frame": 0, "original_points": orig},
               {"kind": "duplicate_box", "track": "dup01", "frame": 0, "original_points": None}]
        out = me.clean_gt(neutral, inj)
        self.assertEqual([t["key"] for t in out], ["t1"])
        self.assertEqual(out[0]["shapes"][0]["points"], orig)
        self.assertEqual(neutral["tracks"][0]["shapes"][0]["points"][0], 12)     # khong sua du lieu vao

    def test_leave_one_out(self):
        from cuboidqc.evaluation import missing_eval as me
        boxes = [ms.annotated_boxes([track("a", "Car", {0: (10, 0)})])[0][0],
                 ms.annotated_boxes([track("b", "Car", {0: (30, 0)})])[0][0]]
        clusters = [{"x": 10.3, "y": 0.0, "label": "Car"}, {"x": 20.0, "y": 8.0, "label": "Car"}]
        caught, fa = me.judge_frame(clusters, boxes)
        self.assertEqual(caught, [True, False])
        self.assertEqual(fa, 1)

    def test_neighbour_box_hides_the_gap(self):
        from cuboidqc.evaluation import missing_eval as me
        def peds(gap):
            return [{"x": 10.0, "y": 0.0, "l": 0.7, "w": 0.7, "yaw": 0.0, "label": "Pedestrian"},
                    {"x": 10.0, "y": gap, "l": 0.7, "w": 0.7, "yaw": 0.0, "label": "Pedestrian"}]
        found = [{"x": 10.0, "y": 0.0, "label": "Pedestrian"}]
        self.assertEqual(me.judge_frame(found, peds(0.5))[0], [False, False])   # nguoi ke ben che mat cho trong
        self.assertEqual(me.judge_frame(found, peds(0.8))[0], [True, False])

    def test_configs(self):
        from cuboidqc.evaluation import missing_eval as me
        self.assertEqual([c[0] for c in me.configs(["a", "b"])],
                         ["chỉ a", "chỉ b", "bỏ phiếu ≥1/2", "bỏ phiếu ≥2/2"])
        self.assertEqual(me.configs(["a"]), [("chỉ a", ["a"], 1)])


SCENE = os.path.join(os.path.dirname(__file__), "..", "data", "demo_scene-0103")
LABEL_TO_DET = {"Car": "car", "Truck": "truck", "Trailer": "trailer", "Bus": "bus",
                "Construction_vehicle": "construction_vehicle", "Pedestrian": "pedestrian",
                "Two_wheels": "motorcycle", "Barrier": "barrier"}


@unittest.skipUnless(os.path.isdir(SCENE), "can data/demo_scene-0103")
class TestEvalRealScene(unittest.TestCase):
    def test_gt_as_detections(self):
        """Detector 'hoan hao' (chinh la GT sach) -> khong bao nham; box nhieu diem gan nhu bat het.
        Kiem duong ong: he toa do, doc pcd, dem diem, leave-one-out."""
        from cuboidqc.evaluation import missing_eval as me
        from cuboidqc.evaluation import pilot_kit
        neutral, injected = pilot_kit.load_scene(SCENE)
        boxes = ms.annotated_boxes(me.clean_gt(neutral, injected))
        frames = {str(f): [[b["x"], b["y"], b["z"], b["l"], b["w"], b["h"], b["yaw"], 0.9, LABEL_TO_DET[b["label"]]]
                           for b in bs] for f, bs in boxes.items()}
        with tempfile.TemporaryDirectory() as td:
            paths_ = []
            for m in ("m1", "m2"):
                paths_.append(os.path.join(td, m + ".json"))
                with open(paths_[-1], "w", encoding="utf-8") as f:
                    json.dump({"model": m, "frames": frames}, f)
            res = me.eval_scene(SCENE, paths_)
        s = res["configs"]["bỏ phiếu ≥2/2"]
        self.assertEqual(s["fa"], 0)
        a, b = s["by"]["pts:≥20 điểm"]
        self.assertGreater(b, 100)
        self.assertGreaterEqual(a / b, 0.9)
        self.assertEqual(s["by"]["pts:0 điểm"][0], 0)
        self.assertIn("Bắt được", me.render([res], 0.3, 5))


NUSC = "V:/data/nuscenes"


class TestDetectorGlue(unittest.TestCase):
    def test_box_lidar_to_ego(self):
        from cuboidqc.evaluation import run_detector as rd
        R = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])         # lidar quay 90 do so voi xe
        out = rd.boxes_lidar_to_ego([[1.0, 0.0, 0.0, 4.5, 1.9, 1.6, 0.0, 9.9]], R, np.array([0.9, 0.0, 1.8]))
        x, y, z, l, w, h, yaw = out[0]
        self.assertAlmostEqual(x, 0.9)
        self.assertAlmostEqual(y, 1.0)
        self.assertAlmostEqual(z, 1.8)
        self.assertEqual((l, w, h), (4.5, 1.9, 1.6))
        self.assertAlmostEqual(yaw, math.pi / 2)

    @unittest.skipUnless(os.path.isdir(os.path.join(NUSC, "v1.0-mini")) and os.path.isdir(SCENE), "can nuScenes mini tho")
    def test_sweeps_match_task_pcd(self):
        """Keyframe doi sang he ego phai trung pcd cua task; 10 sweep co do tre 0..~0,5 s."""
        from cuboidqc.cvat import demo as cvat_demo
        from cuboidqc.evaluation import run_detector as rd
        sw = rd.Sweeps(NUSC, "v1.0-mini")
        tok = rd.scene_tokens(NUSC, "v1.0-mini", "scene-0103")[5]
        one = sw.points(tok, nsweeps=1)
        self.assertEqual(one.shape[1], 5)
        self.assertTrue((one[:, 4] == 0).all())
        R, t = sw.lidar_calib(tok)
        ego = one[:, :3].astype(np.float64) @ R.T + t
        pcd = cvat_demo.read_pcd(os.path.join(SCENE, "frames", "000005.pcd"))
        np.testing.assert_allclose(ego, np.asarray(pcd)[:, :3], atol=1e-3)
        ten = sw.points(tok)
        self.assertGreater(len(ten), 5 * len(one))
        self.assertGreater(ten[:, 4].max(), 0.3)
        self.assertLess(ten[:, 4].max(), 0.6)


class TestInterpolation(unittest.TestCase):
    def test_cvat_track_keyframes_are_interpolated(self):
        t = {"id": 7, "label_id": 1, "shapes": [
            {"type": "cuboid", "frame": 0, "outside": False, "points": ca.box_to_points([10, 0, 0.8], (1.9, 4.5, 1.6), 0.0)},
            {"type": "cuboid", "frame": 4, "outside": False, "points": ca.box_to_points([10, 8, 0.8], (1.9, 4.5, 1.6), 0.0)},
            {"type": "cuboid", "frame": 6, "outside": True, "points": ca.box_to_points([10, 8, 0.8], (1.9, 4.5, 1.6), 0.0)}]}
        b = ms.annotated_boxes([t], n_frames=9, label_of={1: "Car"}.get)
        self.assertEqual(sorted(b), [0, 1, 2, 3, 4, 5])               # outside o frame 6 ket thuc track
        self.assertAlmostEqual(b[2][0]["y"], 4.0)
        self.assertAlmostEqual(b[5][0]["y"], 8.0)
        self.assertEqual(b[0][0]["track"], "t7")

    def test_last_keyframe_runs_to_end_of_job_and_suggestions_ignored(self):
        t = {"id": 1, "label_id": 1, "shapes": [
            {"type": "cuboid", "frame": 2, "outside": False, "points": ca.box_to_points([5, 0, 0.8], (1.9, 4.5, 1.6), 0.0)}]}
        sug = dict(t, id=2, label_id=9)
        b = ms.annotated_boxes([t, sug], n_frames=5, label_of={1: "Car", 9: "QC_SUGGESTION"}.get)
        self.assertEqual({f: len(v) for f, v in b.items()}, {2: 1, 3: 1, 4: 1})

    def test_link_groups_follows_moving_object(self):
        rows = [{"frame": f, "label": "Car", "box": [10 + 4 * f, 0, 0, 4, 2, 1.6, 0]} for f in range(3)]
        rows.append({"frame": 1, "label": "Car", "box": [-20, 0, 0, 4, 2, 1.6, 0]})
        ms.link_groups(rows)
        self.assertEqual([r["group"] for r in rows], [1, 1, 1, 2])


class TestSettingsAtCallTime(unittest.TestCase):
    """Tham so chinh trong the Luat (core/rules.py) doi bien cua module missing: phai co hieu luc ngay khi chay,
    khong bi dong bang luc dinh nghia ham (gia tri mac dinh cua tham so ham)."""

    def setUp(self):
        self._saved = (ms.MIN_VOTES, ms.MIN_PTS, dict(ms.MODEL_SCORE_MIN), dict(ms.COVER_DIST))

    def tearDown(self):
        ms.MIN_VOTES, ms.MIN_PTS, ms.MODEL_SCORE_MIN, ms.COVER_DIST = self._saved

    def test_default_is_three_models(self):
        self.assertEqual(ms.MIN_VOTES, 3)

    def test_min_votes_is_read_when_running(self):
        d = dets(a={0: [det(20, 5, 0.9)]}, b={0: [det(20, 5, 0.9)]}, c={0: []})
        self.assertEqual(ms.find_missing(d, []), [])
        ms.MIN_VOTES = 2
        self.assertEqual([r["votes"] for r in ms.find_missing(d, [])], [2])

    def test_min_votes_above_model_count_means_every_model(self):
        ms.MIN_VOTES = 5
        d = dets(a={0: [det(20, 5, 0.9)]}, b={0: [det(20, 5, 0.9)]})
        self.assertEqual([r["votes"] for r in ms.find_missing(d, [])], [2])
        d = dets(a={0: [det(20, 5, 0.9)]}, b={0: []})
        self.assertEqual(ms.find_missing(d, []), [])

    def test_min_pts_is_read_when_running(self):
        d = dets(a={0: [det(20, 5, 0.9)]})
        cloud = np.array([[20.0, 5.0, 0.8], [20.5, 5.2, 1.0], [19.6, 4.8, 1.2]])        # 3 diem trong box
        self.assertEqual(ms.find_missing(d, [], clouds=[cloud]), [])
        ms.MIN_PTS = 3
        self.assertEqual([r["pts"] for r in ms.find_missing(d, [], clouds=[cloud])], [3])

    def test_cover_distance_is_read_when_running(self):
        d = dets(a={0: [det(20, 5, 0.9, cls="pedestrian", l=0.7, w=0.7, h=1.7)]})
        near = {0: [{"x": 20.0, "y": 5.8, "l": 0.7, "w": 0.7, "yaw": 0.0, "label": "Pedestrian"}]}   # cach 0,8 m
        self.assertEqual(len(ms.find_missing(d, boxes=near)), 1)
        ms.COVER_DIST = dict(ms.COVER_DIST, small=1.0)
        self.assertEqual(ms.find_missing(d, boxes=near), [])


class TestView(unittest.TestCase):
    """Khung nhin tu tren xuong quanh cho nghi thieu box (panel ve): cat diem trong o vuong, giam diem co dinh."""

    def test_crop_is_a_square_around_the_spot(self):
        P = np.array([[20.0, 5.0, 1.0], [31.9, 5.0, 0.2], [20.0, -6.9, 0.5], [32.5, 5.0, 1.0], [20.0, 17.5, 1.0]])
        pts, n = ms.view_points(P, 20.0, 5.0, 12.0)
        self.assertEqual(n, 3)
        self.assertEqual(pts.tolist(), P[:3].tolist())

    def test_downsampled_to_a_cap_but_reports_the_total(self):
        rng = np.random.default_rng(0)
        P = np.c_[rng.uniform(-5, 5, 9000), rng.uniform(-5, 5, 9000), rng.uniform(0, 2, 9000)]
        pts, n = ms.view_points(P, 0.0, 0.0, 12.0, max_pts=1000)
        self.assertEqual(n, 9000)
        self.assertLessEqual(len(pts), 1000)
        self.assertGreater(len(pts), 900)
        again, _ = ms.view_points(P, 0.0, 0.0, 12.0, max_pts=1000)
        self.assertEqual(pts.tolist(), again.tolist())                   # moi lan ve giong nhau

    def test_extra_columns_dropped_and_empty_cloud_ok(self):
        pts, n = ms.view_points(np.array([[1.0, 1.0, 0.5, 7.0]]), 0.0, 0.0, 12.0)
        self.assertEqual((pts.tolist(), n), ([[1.0, 1.0, 0.5]], 1))
        pts, n = ms.view_points(np.zeros((0, 3)), 0.0, 0.0, 12.0)
        self.assertEqual((len(pts), n), (0, 0))


class TestBuildTrack(unittest.TestCase):
    """Track CVAT dung tu mot nhom muc thieu box (nut "Them box vao CVAT")."""

    def items(self):
        return [{"frame": 3, "box": [11.0, 2.0, 0.8, 4.6, 1.9, 1.6, 0.1]},
                {"frame": 2, "box": [10.0, 2.0, 0.8, 4.4, 2.0, 1.5, 0.1]},
                {"frame": 4, "box": [12.0, 2.0, 0.8, 4.5, 1.8, 1.7, 0.1 + math.pi]}]     # model doi dau mui o frame 4

    def test_keyframes_constant_size_and_outside_after_the_group(self):
        t = ms.build_track(self.items(), label_id=7, n_frames=10)
        self.assertEqual((t["label_id"], t["frame"], t["source"]), (7, 2, "auto"))
        self.assertEqual([(s["frame"], s["outside"]) for s in t["shapes"]], [(2, False), (3, False), (4, False), (5, True)])
        for s in t["shapes"]:
            (x, y, z), (w, l, h), yaw = ca.points_to_box(s["points"])
            self.assertEqual((round(l, 2), round(w, 2), round(h, 2)), (4.5, 1.9, 1.6))      # trung vi, giu suot track
            self.assertAlmostEqual(yaw, 0.1)                                                 # mui xe khong lat giua track
            self.assertEqual(s["type"], "cuboid")
        self.assertEqual(ca.points_to_box(t["shapes"][0]["points"])[0], [10.0, 2.0, 0.8])

    def test_no_outside_when_the_group_reaches_the_last_frame(self):
        t = ms.build_track(self.items(), label_id=7, n_frames=5)
        self.assertEqual([s["frame"] for s in t["shapes"]], [2, 3, 4])
        self.assertFalse(any(s["outside"] for s in t["shapes"]))


class TestServerMissing(unittest.TestCase):
    """Server QC: doc thu muc detections, noi frame cua job qua sample_token (meta), tra muc kind='missing'."""

    def setUp(self):
        from cuboidqc.core import qc
        self._disabled = set(qc.DISABLED_CHECKS)
        self.td = tempfile.TemporaryDirectory()
        names = ["a.pcd", "b.pcd", "c.pcd", "d.pcd"]
        self.names = names
        self.meta = {"frames": [{"name": n, "sample_token": "T%d" % i, "timestamp": i * 500000,
                                 "ego_translation": [0.0, 0.0, 0.0], "ego_rotation": [1.0, 0.0, 0.0, 0.0]}
                                for i, n in enumerate(names)]}
        os.makedirs(os.path.join(self.td.name, "det", "scene-x"))
        frames = {str(i): [det(20, 5), det(10, 2 * i)] for i in range(4)}      # xe (20, 5) chua gan; xe (10, 2i) da gan
        for m in ("m1", "m2"):
            with open(os.path.join(self.td.name, "det", "scene-x", m + ".json"), "w", encoding="utf-8") as f:
                json.dump({"model": m, "tokens": {str(i): "T%d" % i for i in range(4)}, "frames": frames}, f)
        self.ann = {"shapes": [], "tracks": [{"id": 3, "label_id": 1, "frame": 0, "attributes": [], "shapes": [
            {"type": "cuboid", "frame": f, "outside": False, "attributes": [], "occluded": False,
             "points": ca.box_to_points([10, 2 * f, 0.8], (1.9, 4.5, 1.6), 0.0)} for f in (0, 3)]}]}   # keyframe 0 va 3
        rng = np.random.default_rng(1)
        self.cloud = np.c_[rng.uniform(19, 21, 60), rng.uniform(4.5, 5.5, 60), rng.uniform(0.5, 1.4, 60)]

    def tearDown(self):
        from cuboidqc.core import qc
        qc.DISABLED_CHECKS = self._disabled
        self.td.cleanup()

    def service(self):
        from cuboidqc.server import app as qs
        svc = qs.QcService({"size_ranges": {}, "pts_expect": [], "size_median": {}}, self.meta,
                           rules_file=os.path.join(self.td.name, "rules.json"), detections=os.path.join(self.td.name, "det"))
        for i in range(4):
            svc.cache.put("j", i, 1, self.cloud)
        return svc

    def run_qc(self, svc, names=None):
        labels = [{"id": 1, "name": "Car", "attributes": []}]
        return svc.run({"job": "j", "annotations": self.ann, "labels": labels, "frame_names": names or self.names})

    def test_missing_items_from_detections(self):
        out = self.run_qc(self.service())
        miss = [it for it in out["items"] if it["kind"] == "missing"]
        self.assertEqual([it["frame"] for it in miss], [0, 1, 2, 3])        # frame 1, 2: box noi suy da che xe (10, 2i)
        self.assertEqual({it["pos"][0] for it in miss}, {20.0})
        self.assertEqual({it["group"] for it in miss}, {1})
        it = miss[0]
        self.assertEqual((it["issues"], it["severity"], it["label"], it["track_id"]), (["MISSING_BOX"], "WARNING", "Car", None))
        self.assertTrue(it["notes"][0].startswith("MISSING_BOX: 2/2 model thấy Car"))
        self.assertIn("Thêm box Car", it["fix"]["text"])
        self.assertEqual(out["summary"]["missing"], 4)

    def test_items_carry_job_and_nearby_boxes_for_the_view(self):
        miss = [it for it in self.run_qc(self.service())["items"] if it["kind"] == "missing"]
        self.assertEqual({it["job"] for it in miss}, {"j"})
        near = miss[0]["near"]                                                # frame 0: xe da gan o (10, 0)
        self.assertEqual(len(near), 1)
        x, y, l, w, yaw, label = near[0]
        self.assertEqual((round(x, 1), round(y, 1), round(l, 1), round(w, 1), label), (10.0, 0.0, 4.5, 1.9, "Car"))

    def test_view_endpoint_returns_points_around_the_spot(self):
        import sys
        import threading
        from cuboidqc.server import app as qs
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_qc_server import Http, TOKEN
        svc = self.service()
        httpd = qs.serve(svc, TOKEN, port=0, quiet=True)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        http = Http(httpd.server_address[1])
        code, body, _ = http.call("GET", "/view?job=j&frame=1&x=20&y=5&r=12")
        self.assertEqual(code, 200)
        self.assertEqual((body["n"], len(body["points"])), (60, 180))        # 60 diem x (x, y, z), phang
        self.assertEqual((body["frame"], body["r"]), (1, 12.0))
        self.assertTrue(all(19 <= v <= 21 for v in body["points"][0::3]))
        self.assertEqual(http.call("GET", "/view?job=j&frame=1&x=20&y=5&r=12", token=None)[0], 401)
        code, body, _ = http.call("POST", "/propose", {"job": "j", "annotations": self.ann, "frame_names": self.names,
                                                       "labels": [{"id": 1, "name": "Car", "attributes": []}],
                                                       "items": [{"frame": 1, "box": [20, 5, 0.8, 4.5, 1.9, 1.6, 0], "label": "Car"}]})
        self.assertEqual((code, body["ok"]), (200, True))
        self.assertEqual(http.call("POST", "/propose", {"job": "j"}, token=None)[0], 401)
        code, body, _ = http.call("GET", "/view?job=khac&frame=1&x=20&y=5&r=12")
        self.assertEqual(code, 404)
        self.assertIn("Chạy QC", body["error"])
        for bad in ("frame=x&x=20&y=5", "frame=1&x=20", "frame=1&x=20&y=5&r=500", "frame=-1&x=20&y=5", "frame=1&x=nan&y=5"):
            with self.subTest(bad=bad):
                self.assertEqual(http.call("GET", "/view?job=j&" + bad)[0], 400)

    def propose(self, svc, items, names=None):
        labels = [{"id": 1, "name": "Car", "attributes": []}]
        return svc.propose({"job": "j", "annotations": self.ann, "labels": labels, "frame_names": names or self.names,
                            "items": items})

    def test_propose_runs_qc_on_the_new_track_before_writing(self):
        svc = self.service()
        miss = [it for it in self.run_qc(svc)["items"] if it["kind"] == "missing"]
        out = self.propose(svc, [{"frame": it["frame"], "box": it["box"], "label": it["label"]} for it in miss])
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["track"]["label_id"], 1)
        self.assertEqual([s["frame"] for s in out["track"]["shapes"]], [0, 1, 2, 3])
        self.assertFalse([i for i in out["issues"] if i["severity"] == "ERROR"])
        self.assertNotIn("id", out["track"])                                    # CVAT tu cap id
        self.assertEqual(self.ann["tracks"][0]["id"], 3)                       # nhan goc khong bi sua
        self.assertEqual(len(self.ann["tracks"]), 1)

    def test_propose_blocks_a_box_on_top_of_an_existing_one(self):
        svc = self.service()
        out = self.propose(svc, [{"frame": 0, "box": [10.2, 0.1, 0.8, 4.5, 1.9, 1.6, 0.0], "label": "Car"}])
        self.assertFalse(out["ok"])
        self.assertTrue(any("OVERLAP" in i["issues"] and i["severity"] == "ERROR" for i in out["issues"]))

    def test_propose_always_checks_the_four_topic_rules_even_if_turned_off(self):
        """Chot an toan truoc khi ghi: tat OVERLAP trong the Luat van khong cho them box chong len box co san."""
        from cuboidqc.core import qc
        svc = self.service()
        svc.ruleset.set({}, ["OVERLAP", "BAD_SIZE", "LOW_LIDAR_PTS", "HEADING_REVERSED"], save=False)
        out = self.propose(svc, [{"frame": 0, "box": [10.2, 0.1, 0.8, 4.5, 1.9, 1.6, 0.0], "label": "Car"}])
        self.assertFalse(out["ok"])
        self.assertTrue(any("OVERLAP" in i["issues"] for i in out["issues"]))
        self.assertIn("OVERLAP", qc.DISABLED_CHECKS)                           # luat cua nguoi dung giu nguyen sau khi xet
        self.assertEqual(out["forced"], ["BAD_SIZE", "HEADING_REVERSED", "LOW_LIDAR_PTS", "OVERLAP"])

    def test_propose_asks_for_missing_point_clouds_and_checks_the_label(self):
        from cuboidqc.server import app as qs
        svc = qs.QcService({"size_ranges": {}, "pts_expect": [], "size_median": {}}, self.meta,
                           rules_file=os.path.join(self.td.name, "rules.json"), detections=os.path.join(self.td.name, "det"))
        for i in (0, 3):
            svc.cache.put("j", i, 1, self.cloud)
        out = self.propose(svc, [{"frame": 1, "box": [20, 5, 0.8, 4.5, 1.9, 1.6, 0.0], "label": "Car"}])
        self.assertEqual(out, {"missing_frames": [1]})                        # frame 2 chi la keyframe outside
        with self.assertRaises(ValueError):
            self.propose(self.service(), [{"frame": 1, "box": [20, 5, 0.8, 4.5, 1.9, 1.6, 0.0], "label": "Bus"}])
        with self.assertRaises(ValueError):
            self.propose(self.service(), [])

    def test_disabled_check_and_unknown_frames(self):
        svc = self.service()
        svc.ruleset.set({}, ["MISSING_BOX"])
        self.assertFalse([it for it in self.run_qc(svc)["items"] if it["kind"] == "missing"])
        svc.ruleset.set({}, [])
        out = self.run_qc(svc, names=["x.pcd", "y.pcd", "z.pcd", "w.pcd"])
        self.assertFalse([it for it in out["items"] if it["kind"] == "missing"])
        self.assertTrue(any("thiếu box" in w for w in out["warnings"]))

    def test_settings_in_rules_tab_change_results_and_reset(self):
        from cuboidqc.core import rules as rl
        saved = {k: rl.get_value(k) for k in rl.TARGET}
        self.addCleanup(lambda: [rl.set_value(k, v) for k, v in saved.items()])
        # chi model m1 thay vat o (30, -6): mac dinh (moi model) khong bao, ha xuong 1 model thi bao
        for m, extra in (("m1", [det(30, -6, 0.9)]), ("m2", [])):
            path = os.path.join(self.td.name, "det", "scene-x", m + ".json")
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            d["frames"] = {k: v + extra for k, v in d["frames"].items()}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(d, f)
        rng = np.random.default_rng(2)
        self.cloud = np.vstack([self.cloud, np.c_[rng.uniform(29, 31, 40), rng.uniform(-6.5, -5.5, 40), rng.uniform(0.5, 1.4, 40)]])
        svc = self.service()
        base = svc.ruleset.rules_id()
        far = lambda out: [it for it in out["items"] if it["kind"] == "missing" and it["pos"][0] == 30.0]   # noqa: E731
        self.assertFalse(far(self.run_qc(svc)))
        svc.ruleset.set({"MISSING_MIN_VOTES": 1}, [])
        self.assertEqual(len(far(self.run_qc(svc))), 4)
        self.assertTrue(svc.ruleset.modified)
        self.assertNotEqual(svc.ruleset.rules_id(), base)
        svc.ruleset.set({"MISSING_MIN_VOTES": 1, "MISSING_SCORE_TRANSFUSION_L": 0.95}, [])   # m1 khong phai transfusion_l
        self.assertEqual(len(far(self.run_qc(svc))), 4)
        svc.ruleset.reset()
        self.assertFalse(far(self.run_qc(svc)))
        self.assertEqual(svc.ruleset.rules_id(), base)

    def test_settings_are_listed_under_the_missing_check_and_validated(self):
        from cuboidqc.core import rules as rl
        from cuboidqc.server import app as qs
        spec = qs.describe_rules(self.service())["editable"]
        mine = {k for k, v in spec.items() if v["check"] == "MISSING_BOX"}
        self.assertEqual(mine, {"MISSING_MIN_VOTES", "MISSING_MIN_PTS", "MISSING_SCORE_TRANSFUSION_L", "MISSING_SCORE_VOXELNEXT",
                                "MISSING_SCORE_CENTERPOINT_PP", "MISSING_COVER_SMALL_M", "MISSING_COVER_LARGE_M"})
        self.assertEqual((spec["MISSING_MIN_VOTES"]["default"], spec["MISSING_SCORE_CENTERPOINT_PP"]["default"],
                          spec["MISSING_COVER_SMALL_M"]["default"]), (3, 0.5, 0.6))
        for bad in ({"MISSING_MIN_VOTES": 0}, {"MISSING_SCORE_VOXELNEXT": 1.5}, {"MISSING_MIN_PTS": "5"},
                    {"MISSING_COVER_LARGE_M": 0.0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rl.validate(bad, [])

    def test_switching_preset_restores_missing_defaults(self):
        from cuboidqc.core import rules as rl
        saved = {k: rl.get_value(k) for k in rl.TARGET}
        self.addCleanup(lambda: [rl.set_value(k, v) for k, v in saved.items()])
        from cuboidqc.core import qc
        keep = {k: getattr(qc, k) for k in qc.CONFIG_KEYS}
        self.addCleanup(lambda: [setattr(qc, k, v) for k, v in keep.items()])
        svc = self.service()
        svc.ruleset.set({"MISSING_MIN_VOTES": 1, "MISSING_COVER_SMALL_M": 1.5}, [], save=False)
        svc.select_preset("vinfast_test")
        self.assertEqual((ms.MIN_VOTES, ms.COVER_DIST["small"]), (3, 0.6))
        self.assertEqual(svc.ruleset.defaults["MISSING_MIN_VOTES"], 3)
        self.assertFalse(svc.ruleset.modified)

    def test_rules_describe_missing_check(self):
        from cuboidqc.server import app as qs
        chk = {c["id"]: c for c in qs.describe_rules(self.service())["checks"]}["MISSING_BOX"]
        self.assertTrue(chk["enabled"])
        self.assertEqual(chk["params"]["MODELS"], ["m1", "m2"])
        self.assertEqual(chk["source"], "tool")
        flags = {c["id"]: c["experimental"] for c in qs.describe_rules(self.service())["checks"]}
        self.assertEqual({k for k, v in flags.items() if v}, {"MISSING_BOX"})       # dang thu nghiem, cac luat khac khong


if __name__ == "__main__":
    unittest.main()
