"""Vote nhieu detector: doc file ket qua chuan nuScenes, so voi nhan, chi bao khi cac model dong y."""
import math
import unittest

from cuboidqc.core import ensemble as en
from cuboidqc.cvat import adapter as ca
from cuboidqc.cvat import demo, vote as vt


def det(x, y, name="car", score=0.9, yaw=0.0, size=(2.0, 4.5, 1.7)):
    return {"translation": [x, y, 0.0], "size": list(size), "rotation": ca.quat_from_yaw(yaw),
            "detection_name": name, "detection_score": score}


def model(name, *dets, sample="s0"):
    return en.parse_submission({"results": {sample: list(dets)}}, name)


def box(token="b1", x=10.0, y=0.0, label="Car", yaw=0.0, size=(2.0, 4.5, 1.7), sample="s0"):
    return {"token": token, "sample": sample, "label": label, "t": [x, y, 0.0], "size": list(size), "yaw": yaw}


EGO = {"s0": (0.0, 0.0)}
kinds = lambda r: sorted(f["kind"] for f in r["flags"])


class TestParse(unittest.TestCase):
    def test_maps_classes_and_drops_low_score_and_unknown(self):
        m = model("a", det(1, 0, "bicycle"), det(2, 0, "traffic_cone"), det(3, 0, "car", score=0.1), det(4, 0, "pedestrian"))
        self.assertEqual([b["label"] for b in m["boxes"]["s0"]], ["Two_wheels", "Pedestrian"])

    def test_rejects_file_that_is_not_a_nuscenes_submission(self):
        with self.assertRaises(ValueError):
            en.parse_submission({"frames": []}, "a")

    def test_labeling_range_matches_the_demo_data(self):
        self.assertEqual(en.RANGE_M, demo.MAX_RANGE)


class TestVote(unittest.TestCase):
    def test_agreeing_box_is_not_flagged(self):
        r = en.vote([box()], [model(n, det(10.1, 0)) for n in "abc"], EGO)
        self.assertEqual((r["flags"], r["missing"]), ([], []))

    def test_offset_needs_a_majority(self):
        one = [model("a", det(11.2, 0)), model("b", det(10, 0)), model("c", det(10, 0))]
        self.assertEqual(kinds(en.vote([box()], one, EGO)), [])
        two = [model("a", det(11.2, 0)), model("b", det(11.1, 0)), model("c", det(10, 0))]
        flag = en.vote([box()], two, EGO)["flags"][0]
        self.assertEqual((flag["kind"], flag["votes"], flag["models"], flag["token"]), ("MODEL_OFFSET", 2, ["a", "b"], "b1"))

    def test_models_disagreeing_with_each_other_are_not_a_vote(self):
        r = en.vote([box()], [model("a", det(11.2, 0)), model("b", det(8.8, 0)), model("c", det(10, 0))], EGO)
        self.assertEqual(kinds(r), [])

    def test_size_in_the_same_direction(self):
        big = (2.0, 7.0, 1.7)
        r = en.vote([box(size=big)], [model(n, det(10, 0)) for n in "abc"], EGO)
        self.assertEqual(kinds(r), ["MODEL_SIZE"])

    def test_reversed_heading_by_majority_only_for_directed_classes(self):
        ms = [model(n, det(10, 0, yaw=math.pi)) for n in "ab"] + [model("c", det(10, 0))]
        self.assertEqual(kinds(en.vote([box()], ms, EGO)), ["MODEL_HEADING"])
        ped = [model(n, det(10, 0, "pedestrian", yaw=math.pi, size=(0.7, 0.7, 1.7))) for n in "abc"]
        self.assertEqual(kinds(en.vote([box(label="Pedestrian", size=(0.7, 0.7, 1.7))], ped, EGO)), [])

    def test_no_object_only_when_every_model_sees_nothing(self):
        none = [model(n) for n in "abc"]
        self.assertEqual(kinds(en.vote([box()], none, EGO)), ["MODEL_NO_OBJECT"])
        self.assertEqual(kinds(en.vote([box()], none[:2] + [model("c", det(10, 0))], EGO)), [])
        other_class = [model(n, det(10, 0, "truck")) for n in "abc"]
        r = en.vote([box()], other_class, EGO)
        self.assertEqual((kinds(r), r["missing"]), ([], []))          # co vat o do, khac class: khong bao

    def test_missing_box_needs_majority_and_labeling_range(self):
        ms = [model("a", det(20, 0), det(80, 0)), model("b", det(20.4, 0), det(80, 0)), model("c", det(10, 0), det(30, 5))]
        r = en.vote([box()], ms, EGO)
        self.assertEqual(len(r["missing"]), 1)
        m = r["missing"][0]
        self.assertEqual((m["label"], m["votes"], m["sample"]), ("Car", 2, "s0"))
        self.assertAlmostEqual(m["t"][0], 20.2, places=1)

    def test_single_model_works_with_one_vote(self):
        self.assertEqual(kinds(en.vote([box()], [model("a", det(11.2, 0))], EGO)), ["MODEL_OFFSET"])

    def test_frame_absent_from_a_model_file_is_skipped_not_voted(self):
        ms = [model("a"), model("b", sample="khac")]
        r = en.vote([box()], ms, EGO)
        self.assertEqual((r["flags"], r["uncovered"]), ([], ["s0"]))

    def test_fused_yaw_follows_the_majority_direction(self):
        out = en.fuse([{"label": "Car", "t": [0, 0, 0], "size": [2, 4, 1.5], "yaw": y, "score": 0.5}
                       for y in (0.1, math.pi - 0.1 + 0.1, 0.3)])
        self.assertAlmostEqual(out["yaw"], 0.2, places=2)


class TestJob(unittest.TestCase):
    def test_boxes_are_compared_in_global_coordinates(self):
        ann = {"shapes": [], "tracks": [{"id": 7, "label_id": 1, "shapes": [
            {"type": "cuboid", "frame": 0, "points": ca.box_to_points([10, 0, 0], (2.0, 4.5, 1.7), 0.0)}]}]}
        frames = [{"sample_token": "s0", "timestamp": 0, "ego_translation": [100.0, 50.0, 0.0], "ego_rotation": [1, 0, 0, 0]}]
        res = vt.run(ann, {1: "Car"}, frames, [model("a", det(110, 50))])
        self.assertEqual((res["flags"], res["missing"]), ([], []))
        res = vt.run(ann, {1: "Car"}, frames, [model("a", det(130, 50))])
        self.assertEqual([f["kind"] for f in res["flags"]], ["MODEL_NO_OBJECT"])
        self.assertEqual((res["flags"][0]["frame"], res["flags"][0]["track_id"]), (0, 7))
        self.assertEqual((res["missing"][0]["frame"], res["missing"][0]["xy_from_car"]), (0, [30.0, 0.0]))

    def test_refuses_to_run_without_ego_pose(self):
        with self.assertRaises(ValueError):
            vt.run({"shapes": [], "tracks": []}, {}, [{"sample_token": "frame0"}], [model("a")])


if __name__ == "__main__":
    unittest.main()
