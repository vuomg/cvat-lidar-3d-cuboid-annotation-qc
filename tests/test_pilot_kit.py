"""Bo cong cu pilot nho: ke hoach can bang, gold, reviewer tu dong, dem vong tra lai, luong dau-cuoi voi CVAT gia."""
import copy
import csv
import io
import json
import zipfile
import math
import os
import sys
import tempfile
import unittest
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.evaluation import pilot_kit as pk  # noqa: E402


def pts(x, y=0.0, rz=0.0, size=(4.5, 1.9, 1.6)):
    return [x, y, 0.8, 0, 0, rz, size[0], size[1], size[2]] + [0] * 7


def shape(frame, points):
    return {"frame": frame, "points": points, "occluded": False, "outside": False}


def make_scene(d):
    """Hai track that (A co loi chen kich thuoc o frame 1; B dung) + mot box trung (dup) + mot box ma (ghost)."""
    os.makedirs(os.path.join(d, "frames"))
    with open(os.path.join(d, "frames", "f0.pcd"), "wb") as f:
        f.write(b"x")
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"scene": "s", "frames": [{"name": "f%d.pcd" % i, "sample_token": "t%d" % i, "timestamp": i,
                                             "ego_translation": [i, 0, 0], "ego_rotation": [1, 0, 0, 0]} for i in range(3)]}, f)
    with open(os.path.join(d, "labels.json"), "w", encoding="utf-8") as f:
        json.dump([{"name": "Car", "attributes": []}], f)
    a_good = [pts(10), pts(11), pts(12)]
    a_bad = copy.deepcopy(a_good)
    a_bad[1] = pts(11, size=(7.2, 1.9, 1.6))                                # chen: dai 7.2 m
    neutral = {"tracks": [
        {"key": "A", "label": "Car", "shapes": [shape(i, p) for i, p in enumerate(a_bad)]},
        {"key": "B", "label": "Car", "shapes": [shape(i, pts(30 + i)) for i in range(3)]},
        {"key": "dup1", "label": "Car", "shapes": [shape(1, pts(11.2))]},
        {"key": "ghost1", "label": "Car", "shapes": [shape(2, pts(50))]},
    ]}
    injected = [{"kind": "size_car", "expect_issue": "BAD_SIZE", "track": "A", "frame": 1, "original_points": a_good[1]},
                {"kind": "duplicate_box", "expect_issue": "OVERLAP", "track": "dup1", "frame": 1, "original_points": None},
                {"kind": "ghost_box", "expect_issue": "LOW_LIDAR_PTS", "track": "ghost1", "frame": 2, "original_points": None}]
    with open(os.path.join(d, "annotations.json"), "w", encoding="utf-8") as f:
        json.dump(neutral, f)
    with open(os.path.join(d, "injected.json"), "w", encoding="utf-8") as f:
        json.dump(injected, f)
    return neutral, injected


def annotations_of(neutral, drop=()):
    """Gia lap annotations CVAT tra ve ngay sau khi tai nhan len: id tang dan theo thu tu track."""
    tracks = [{"id": i + 1, "label_id": 1, "shapes": copy.deepcopy(t["shapes"])} for i, t in enumerate(neutral["tracks"])
              if t["key"] not in drop]
    return {"version": 0, "tags": [], "shapes": [], "tracks": tracks}


class TestPlan(unittest.TestCase):
    SCENES = ["s%d" % i for i in range(6)]

    def test_each_scene_in_both_groups_by_different_people(self):
        rows = pk.plan(self.SCENES, ["A1", "A2"])
        for s in self.SCENES:
            mine = [r for r in rows if r["scene"] == s]
            self.assertEqual(sorted(r["group"] for r in mine), ["baseline", "tool"])
            self.assertEqual(len({r["annotator"] for r in mine}), 2)

    def test_balanced_per_annotator(self):
        rows = pk.plan(self.SCENES, ["A1", "A2"])
        self.assertEqual(Counter((r["annotator"], r["group"]) for r in rows),
                         {("A1", "baseline"): 3, ("A1", "tool"): 3, ("A2", "baseline"): 3, ("A2", "tool"): 3})
        rows3 = pk.plan(self.SCENES, ["A1", "A2", "A3"])
        self.assertEqual(set(Counter((r["annotator"], r["group"]) for r in rows3).values()), {2})

    def test_deterministic_and_seed_changes_order_only(self):
        self.assertEqual(pk.plan(self.SCENES, ["A1", "A2"], 1), pk.plan(self.SCENES, ["A1", "A2"], 1))
        a, b = pk.plan(self.SCENES, ["A1", "A2"], 1), pk.plan(self.SCENES, ["A1", "A2"], 2)
        self.assertEqual(Counter(r["group"] for r in a), Counter(r["group"] for r in b))

    def test_needs_two_annotators_and_task_names_unique(self):
        with self.assertRaises(ValueError):
            pk.plan(self.SCENES, ["A1"])
        rows = pk.plan(self.SCENES, ["A1", "A2"])
        self.assertEqual(len({r["task"] for r in rows}), len(rows))


class TestGoldAndIou(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.neutral, self.injected = make_scene(self.tmp.name)

    def test_gold_uses_original_points_for_injected_boxes_and_marks_removals(self):
        gold, bad, remove = pk.gold_of(self.neutral, self.injected)
        self.assertEqual(gold[("A", 1)], pts(11))                          # lay lai points goc, khong phai box bi chen
        self.assertEqual(bad, {("A", 1)})
        self.assertEqual(remove, {"dup1", "ghost1"})
        self.assertNotIn(("dup1", 1), gold)
        self.assertEqual(len(gold), 6)                                     # 3 + 3 box that

    def test_oriented_iou(self):
        self.assertAlmostEqual(pk.oriented_iou(pts(10), pts(10)), 1.0, places=6)
        self.assertEqual(pk.oriented_iou(pts(10), pts(10, rz=math.pi)), 0.0)         # lat 180 do: IoU thuan = 1 nhung la sai
        self.assertLess(pk.oriented_iou(pts(10), pts(10.8)), 1.0)
        self.assertGreater(pk.oriented_iou(pts(10), pts(10.2)), 0.9)
        self.assertEqual(pk.oriented_iou(pts(10), pts(40)), 0.0)

    def test_match_tracks_by_content_even_with_identical_boxes(self):
        n = copy.deepcopy(self.neutral)
        n["tracks"].append({"key": "dup2", "label": "Car", "shapes": copy.deepcopy(n["tracks"][2]["shapes"])})     # trung hoan toan dup1
        ann = annotations_of(n)
        m = pk.match_tracks(n, ann)
        self.assertEqual(len(set(m.values())), 5)                          # moi track ghep voi mot id rieng
        self.assertEqual(m["A"], 1)


def add_offset(d, neutral, injected):
    """Chen them mot loi dich box (4 rule cua de khong kiem) vao track B frame 0."""
    good = neutral["tracks"][1]["shapes"][0]["points"]
    neutral["tracks"][1]["shapes"][0]["points"] = pts(33)
    injected.append({"kind": "offset_car", "expect_issue": "BOX_OFFSET", "track": "B", "frame": 0, "original_points": good})
    for name, obj in (("annotations.json", neutral), ("injected.json", injected)):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            json.dump(obj, f)


class TestPilotScope(unittest.TestCase):
    """Pilot giu CA loi ngoai 4 rule (neu khong thi thien vi tool); ten frame phai rieng theo canh."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_errors_outside_the_four_rules_are_kept_and_counted_apart(self):
        d = os.path.join(self.tmp.name, "demo_scene-0002")
        neutral, injected = make_scene(d)
        add_offset(d, neutral, injected)
        n2, inj2 = pk.load_scene(d)
        self.assertEqual(n2["tracks"][1]["shapes"][0]["points"], pts(33))          # loi van con trong task
        self.assertIn("BOX_OFFSET", {i["expect_issue"] for i in inj2})
        self.assertIn(("B", 0), pk.gold_of(n2, inj2)[1])
        ann = annotations_of(n2)
        r = pk.evaluate(n2, inj2, pk.match_tracks(n2, ann), ann)
        self.assertEqual(r["missed"], {"rule": 3, "other": 1, "damaged": 0})

    def test_damaged_good_box_is_counted_as_damage_not_as_missed_error(self):
        d = os.path.join(self.tmp.name, "demo_scene-0002")
        neutral, injected = make_scene(d)
        ann = annotations_of(neutral, drop=("dup1", "ghost1"))
        ids = pk.match_tracks(neutral, annotations_of(neutral))
        ann["tracks"][0]["shapes"][1]["points"] = pts(11)
        ann["tracks"][1]["shapes"][0]["points"] = pts(34)
        self.assertEqual(pk.evaluate(neutral, injected, ids, ann)["missed"], {"rule": 0, "other": 0, "damaged": 1})

    def test_plan_warnings(self):
        few = pk.plan_warnings(4, 4)
        self.assertTrue(any("p<0,05" in w for w in few), few)
        self.assertTrue(any("p<0,05" in w for w in pk.plan_warnings(5, 2)))
        self.assertFalse(any("p<0,05" in w for w in pk.plan_warnings(6, 2)))
        self.assertTrue(any("khong deu" in w for w in pk.plan_warnings(6, 4)))
        self.assertEqual(pk.plan_warnings(8, 4), [])

    def test_pilot_issues_are_the_checks_enabled_by_the_preset(self):
        from cuboidqc import paths
        from cuboidqc.core import rules
        with open(paths.CONFIGS / "presets" / "n2_04c.json", encoding="utf-8") as f:
            off = set(json.load(f)["disabled"])
        self.assertEqual(set(pk.PILOT_ISSUES), set(rules.CHECKS) - off)

    def test_merged_meta_has_unique_scene_prefixed_names(self):
        dirs = {}
        for s in ("scene-1", "scene-2"):
            dirs[s] = os.path.join(self.tmp.name, "demo_" + s)
            make_scene(dirs[s])
        extra = os.path.join(self.tmp.name, "demo_data")
        make_scene(extra)
        m = pk.merged_meta([("scene-1", dirs["scene-1"]), ("scene-2", dirs["scene-2"])], extra)
        names = [f["name"] for f in m["frames"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("scene-1_f0.pcd", names)
        self.assertIn("scene-2_f2.pcd", names)
        self.assertIn("f0.pcd", names)                                     # job demo cu giu ten goc

    def test_merged_meta_rejects_duplicate_names(self):
        d = os.path.join(self.tmp.name, "demo_scene-1")
        make_scene(d)
        with self.assertRaises(ValueError):
            pk.merged_meta([("a", d), ("a", d)], None)

    def test_plan_prefix(self):
        self.assertTrue(all(r["task"].startswith("demo2|") for r in pk.plan(["s1", "s2"], ["A1", "A2"], prefix="demo2")))


class TestEvaluate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.neutral, self.injected = make_scene(self.tmp.name)
        self.ann = annotations_of(self.neutral)
        self.ids = pk.match_tracks(self.neutral, self.ann)

    def ev(self, ann=None):
        return pk.evaluate(self.neutral, self.injected, self.ids, ann or self.ann)

    def test_as_uploaded_is_returned_with_all_three_problems(self):
        r = self.ev()
        self.assertFalse(r["accepted"])
        why = Counter(b["why"] for b in r["bad"])
        self.assertEqual(why["box chua khop nhan dung"], 1)
        self.assertEqual(why["box thua (ma / trung) chua xoa"], 2)
        a = next(b for b in r["bad"] if b["key"] == "A")
        self.assertEqual((a["frame"], a["object_id"]), (1, 1))             # doi tuong #1 trong CVAT, frame 1

    def test_fixed_and_removed_is_accepted(self):
        ann = annotations_of(self.neutral, drop=("dup1", "ghost1"))
        ann["tracks"][0]["shapes"][1]["points"] = pts(11.05)               # sua gan dung (khong can chinh xac tuyet doi)
        r = pk.evaluate(self.neutral, self.injected, self.ids, ann)
        self.assertTrue(r["accepted"], r["bad"])
        self.assertGreater(r["iou3d_mean"], 0.95)

    def test_only_removing_boxes_is_not_enough(self):
        ann = annotations_of(self.neutral, drop=("dup1", "ghost1"))
        self.assertFalse(pk.evaluate(self.neutral, self.injected, self.ids, ann)["accepted"])      # con loi kich thuoc

    def test_damaging_a_good_box_is_returned(self):
        ann = annotations_of(self.neutral, drop=("dup1", "ghost1"))
        ann["tracks"][0]["shapes"][1]["points"] = pts(11)
        ann["tracks"][1]["shapes"][0]["points"] = pts(34)                  # phá box dung cua track B
        r = pk.evaluate(self.neutral, self.injected, self.ids, ann)
        self.assertFalse(r["accepted"])
        self.assertEqual([b["why"] for b in r["bad"]], ["box dung bi sua hong"])

    def test_flipped_heading_counts_as_wrong_even_though_plain_iou_is_one(self):
        ann = annotations_of(self.neutral, drop=("dup1", "ghost1"))
        ann["tracks"][0]["shapes"][1]["points"] = pts(11, rz=math.pi)
        self.assertFalse(pk.evaluate(self.neutral, self.injected, self.ids, ann)["accepted"])

    def test_deleted_real_track_gives_zero_iou_and_is_returned(self):
        ann = annotations_of(self.neutral, drop=("dup1", "ghost1", "B"))
        r = pk.evaluate(self.neutral, self.injected, self.ids, ann)
        self.assertFalse(r["accepted"])
        self.assertLess(r["iou3d_mean"], 0.7)

    def test_thresholds_are_boundaries(self):
        ann = annotations_of(self.neutral, drop=("dup1", "ghost1"))
        ann["tracks"][0]["shapes"][1]["points"] = pts(11)
        self.assertTrue(pk.evaluate(self.neutral, self.injected, self.ids, ann)["accepted"])
        ann["tracks"][0]["shapes"][1]["points"] = pts(11, size=(7.2, 1.9, 1.6))          # dung nhu loi chen
        self.assertFalse(pk.evaluate(self.neutral, self.injected, self.ids, ann)["accepted"])


class TestRoundLog(unittest.TestCase):
    def rows(self):
        def r(task, rnd, ok, iou, t):
            return {"task": task, "round": str(rnd), "accepted": str(ok), "iou3d_mean": str(iou), "iou_err": str(round(iou - 0.3, 4)),
                    "unresolved": "0", "time": str(t)}
        return [r("T1", 1, 0, 0.5, 100), r("T1", 2, 0, 0.7, 200), r("T1", 3, 1, 0.9, 300),     # tra lai 2 lan
                r("T2", 1, 1, 0.95, 400),                                                       # nhan ngay
                r("T3", 1, 0, 0.4, 500)]                                                        # chua duoc nhan

    def test_rounds_returned_and_first_vs_final_iou(self):
        s = pk.log_rounds(self.rows())
        self.assertEqual((s["T1"]["rounds_returned"], s["T1"]["iou_first"], s["T1"]["iou_final"]), (2, 0.5, 0.9))
        self.assertEqual(s["T2"]["rounds_returned"], 0)
        self.assertFalse(s["T3"]["accepted"])

    def test_log_only_has_accepted_tasks_with_first_submission_iou(self):
        plan = [{"task": "T1", "scene": "s1", "annotator": "A1", "group": "baseline"},
                {"task": "T2", "scene": "s1", "annotator": "A2", "group": "tool"},
                {"task": "T3", "scene": "s2", "annotator": "A1", "group": "tool"}]
        log = pk.build_log(plan, self.rows(), started={"T1": 40})
        self.assertEqual([r["group"] for r in log], ["baseline", "tool"])                        # T3 chua nhan: khong co trong log
        self.assertEqual(log[0]["iou3d_mean"], 0.5)                                              # IoU lan nop DAU TIEN
        self.assertEqual(log[0]["iou_final"], 0.9)
        self.assertEqual(log[0]["minutes"], 1.0)                                                 # (100 - 40) / 60
        self.assertEqual(log[1]["minutes"], "")
        self.assertEqual(log[0]["task_id"], "s1")                                                # ghep cap theo canh

    def test_unaccepted_task_is_never_closed_and_is_reported_separately(self):
        rows = [{"task": "T4", "round": str(i + 1), "accepted": "0", "iou3d_mean": str(0.5 + i / 10), "iou_err": "0.1", "unresolved": "2",
                 "miss_rule": "1", "miss_other": "1", "damaged": "0", "time": str(100 + i)} for i in range(5)]
        s = pk.log_rounds(rows)["T4"]
        self.assertEqual((s["done"], s["accepted"], s["rounds_returned"]), (False, False, 5))   # khong gioi han lan nop: chua nhan = chua xong
        plan = [{"task": "T4", "scene": "s1", "annotator": "A1", "group": "baseline"},
                {"task": "T5", "scene": "s2", "annotator": "A1", "group": "tool"}]
        self.assertEqual(pk.build_log(plan, rows), [])                     # chua xong: khong vao bang so sanh
        self.assertEqual(pk.unfinished(plan, rows), [("T4", 5), ("T5", 0)])  # bao rieng kem so lan da nop

    def test_error_only_iou_log(self):
        plan = [{"task": "T1", "scene": "s1", "annotator": "A1", "group": "baseline"}]
        log = pk.build_log(plan, self.rows(), on="err")
        self.assertEqual((log[0]["iou3d_mean"], log[0]["iou_final"]), (0.2, 0.6))               # 0.5 - 0.3, 0.9 - 0.3


class TestGroupsAndTiming(unittest.TestCase):
    def test_committed_plan_matches_the_generator_and_is_balanced(self):
        from cuboidqc import paths
        rows = pk.read_csv(str(paths.CONFIGS / "pilot_plan.csv"))
        scenes = sorted({r["scene"] for r in rows})
        self.assertEqual(len(scenes), 8)
        self.assertEqual(sorted({r["annotator"] for r in rows}), ["A1", "A2", "A3", "A4"])
        self.assertEqual(Counter((r["annotator"], r["group"]) for r in rows), {(a, g): 2 for a in ("A1", "A2", "A3", "A4") for g in ("baseline", "tool")})
        prefix = rows[0]["task"].split("|")[0]
        self.assertEqual([dict(r) for r in rows], pk.plan(scenes, ["A1", "A2", "A3", "A4"], 1, prefix))
        for s in scenes:
            self.assertEqual(sorted(r["group"] for r in rows if r["scene"] == s), ["baseline", "tool"])

    def test_total_minutes_run_from_start_to_the_last_round(self):
        rows = [{"task": "T1", "round": str(i + 1), "accepted": str(int(i == 2)), "iou3d_mean": "0.5", "iou_err": "0.1", "unresolved": "1",
                 "miss_rule": "0", "miss_other": "0", "damaged": "0", "time": str(1000 + 600 * i)} for i in range(3)]
        plan = [{"task": "T1", "scene": "s1", "annotator": "A1", "group": "tool"}]
        log = pk.build_log(plan, rows, started={"T1": 1000 - 120})
        self.assertEqual((log[0]["minutes"], log[0]["minutes_total"]), (2.0, 22.0))        # 120 s toi lan nop dau; 1320 s toi khi duoc nhan
        self.assertEqual(pk.build_log(plan, rows)[0]["minutes_total"], "")                 # khong bam gio: de trong, khong doan

    def test_time_summary_counts_tasks_without_a_timer(self):
        log = [{"group": "baseline", "minutes": 10.0, "minutes_total": 30.0}, {"group": "baseline", "minutes": 20.0, "minutes_total": 40.0},
               {"group": "baseline", "minutes": "", "minutes_total": ""}, {"group": "tool", "minutes": 8.0, "minutes_total": 20.0}]
        s = pk.time_summary(log)
        self.assertEqual(s["baseline"], {"n": 3, "timed": 2, "median_first": 15.0, "median_total": 35.0})
        self.assertEqual(s["tool"]["timed"], 1)

    def test_qc_time_summary(self):
        rows = [{"task": "a", "boxes": 100, "frames": 10, "seconds": 2.0}, {"task": "b", "boxes": 300, "frames": 30, "seconds": 6.0},
                {"task": "c", "boxes": 200, "frames": 20, "seconds": 4.0}]
        s = pk.qc_time_summary(rows)
        self.assertEqual((s["n"], s["median_s"], s["max_s"]), (3, 4.0, 6.0))
        self.assertAlmostEqual(s["s_per_100_boxes"], 2.0)
        self.assertIsNone(pk.qc_time_summary([])["median_s"])


class FakeCvat:
    host = "http://fake"

    def __init__(self):
        self.zips = []
        self.projects, self.tasks, self.ann = {}, {}, {}
        self.n = 0

    def find_project(self, name):
        return self.projects.get(name)

    def create_project(self, name, labels):
        self.projects[name] = {"id": 7, "labels": labels}
        return self.projects[name]

    def labels(self, project_id=None):
        return [{"id": 1, "name": "Car", "attributes": []}]

    def create_task(self, name, pid):
        self.n += 1
        self.tasks[self.n] = name
        return {"id": self.n}

    def upload_task_data(self, tid, files):
        self.zips.append(zipfile.ZipFile(io.BytesIO(files[0][1])).namelist())

    def task_jobs(self, tid):
        return [{"id": 100 + tid}]

    deleted_jobs = ()

    def job_exists(self, jid):
        return jid not in self.deleted_jobs

    def put_annotations(self, jid, payload):
        tracks = [dict(t, id=i + 1) for i, t in enumerate(payload["tracks"])]
        self.ann[jid] = {"version": 1, "tags": [], "shapes": [], "tracks": tracks}

    def get_annotations(self, jid):
        return copy.deepcopy(self.ann[jid])

    def job_url(self, tid, jid):
        return "%s/tasks/%d/jobs/%d" % (self.host, tid, jid)


class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.scene = os.path.join(root, "demo_scene-0001")
        self.neutral, self.injected = make_scene(self.scene)
        self._old = (pk.PILOT_DIR, pk.scene_dir)
        pk.PILOT_DIR = type(pk.PILOT_DIR)(os.path.join(root, "pilot"))
        pk.scene_dir = lambda s: self.scene
        self.addCleanup(lambda: (setattr(pk, "PILOT_DIR", self._old[0]), setattr(pk, "scene_dir", self._old[1])))

    def test_plan_setup_review_report(self):
        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        plan = pk.read_csv(str(pk.PILOT_DIR / "plan.csv"))
        self.assertEqual(sorted(r["group"] for r in plan), ["baseline", "tool"])
        cvat = FakeCvat()
        tasks = pk.cmd_setup(A, client=cvat)
        self.assertEqual(len(tasks), 2)
        self.assertEqual(cvat.zips[0], ["scene-0001_f0.pcd"])               # ten frame tai len co tien to canh
        with open(str(pk.PILOT_DIR / "meta.json"), encoding="utf-8") as f:
            self.assertIn("scene-0001_f0.pcd", [x["name"] for x in json.load(f)["frames"]])
        self.assertEqual(len(cvat.projects), 1)                            # chi dung project demo, khong tao project khac
        name = plan[0]["task"]

        class R:
            task = name
        r1 = pk.cmd_review(R, client=cvat)                                 # vong 1: nop nguyen ban tai len -> tra lai
        self.assertFalse(r1["accepted"])
        job = tasks[name]["job_id"]
        ann = cvat.ann[job]
        ann["tracks"] = [t for t in ann["tracks"] if t["id"] in (1, 2)]    # xoa box trung / ma
        ann["tracks"][0]["shapes"][1]["points"] = pts(11)                  # sua kich thuoc
        r2 = pk.cmd_review(R, client=cvat)                                 # vong 2: nhan
        self.assertTrue(r2["accepted"])
        with self.assertRaises(SystemExit):
            pk.cmd_review(R, client=cvat)                                  # da nhan: khong cham them
        log = pk.build_log(plan, pk.read_csv(str(pk.PILOT_DIR / "rounds.csv")))
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["rounds_returned"], 1)
        self.assertLess(log[0]["iou3d_mean"], log[0]["iou_final"])         # lan nop dau thap hon ban cuoi
        err = pk.build_log(plan, pk.read_csv(str(pk.PILOT_DIR / "rounds.csv")), on="err")
        self.assertLess(err[0]["iou3d_mean"], log[0]["iou3d_mean"])        # rieng box bi chen loi: thap hon (nhay hon) so voi trung binh moi box

    def test_review_does_not_reveal_where_the_errors_are_and_never_closes_the_task(self):
        import contextlib

        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        cvat = FakeCvat()
        pk.cmd_setup(A, client=cvat)

        class R:
            task = pk.read_csv(str(pk.PILOT_DIR / "plan.csv"))[0]["task"]
        for i in range(5):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                pk.cmd_review(R, client=cvat)
            out = buf.getvalue()
            self.assertIn("con 3 box sai", out)
            for leak in ("frame", "#", "IoU", "box thua", "chua khop"):
                self.assertNotIn(leak, out)
        self.assertIn("Vong 5: TRA LAI", out)                             # nop lai bao nhieu lan cung duoc cham
        self.assertNotIn("DONG TASK", out)
        self.assertEqual(len(pk.read_csv(str(pk.PILOT_DIR / "rounds.csv"))), 5)
        row = pk.read_csv(str(pk.PILOT_DIR / "rounds.csv"))[0]
        self.assertEqual((row["miss_rule"], row["miss_other"], row["damaged"]), ("3", "0", "0"))

    def test_start_keeps_the_first_timer_and_review_warns_when_missing(self):
        import contextlib

        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        cvat = FakeCvat()
        pk.cmd_setup(A, client=cvat)

        class R:
            task = pk.read_csv(str(pk.PILOT_DIR / "plan.csv"))[0]["task"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pk.cmd_review(R, client=cvat)
        self.assertIn("chua bam gio", buf.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            pk.cmd_start(R)
            first = json.load(open(str(pk.PILOT_DIR / "started.json"), encoding="utf-8"))[R.task]
            pk.cmd_start(R)                                                # bam nham lan hai: khong duoc ghi de
        self.assertEqual(json.load(open(str(pk.PILOT_DIR / "started.json"), encoding="utf-8"))[R.task], first)

    def test_reset_restores_original_labels_and_clears_timer_and_rounds_of_that_task_only(self):
        import contextlib

        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        cvat = FakeCvat()
        tasks = pk.cmd_setup(A, client=cvat)
        mine, other = [r["task"] for r in pk.read_csv(str(pk.PILOT_DIR / "plan.csv"))]

        class R:
            task = mine

        class O:
            task = other
        with contextlib.redirect_stdout(io.StringIO()):
            pk.cmd_start(R)
            pk.cmd_start(O)
            pk.cmd_review(R, client=cvat)
            pk.cmd_review(O, client=cvat)
            job = tasks[mine]["job_id"]
            cvat.ann[job]["tracks"] = cvat.ann[job]["tracks"][:1]              # nguoi lam xoa het va sua
            pk.cmd_reset(R, client=cvat)
        self.assertEqual(len(cvat.ann[job]["tracks"]), len(self.neutral["tracks"]))   # nhan ve ban dau
        started = json.load(open(str(pk.PILOT_DIR / "started.json"), encoding="utf-8"))
        self.assertEqual(list(started), [other])                           # chi xoa gio cua task bi reset
        self.assertEqual({r["task"] for r in pk.read_csv(str(pk.PILOT_DIR / "rounds.csv"))}, {other})
        ids = pk.load_tasks()[mine]["tracks"]
        self.assertEqual(sorted(ids), sorted(t["key"] for t in self.neutral["tracks"]))   # ghep lai track sau khi CVAT cap id moi
        with contextlib.redirect_stdout(io.StringIO()):
            res = pk.cmd_review(R, client=cvat)
        self.assertFalse(res["accepted"])                                  # lam lai tu dau: con nguyen loi chen
        self.assertEqual(len([r for r in pk.read_csv(str(pk.PILOT_DIR / "rounds.csv")) if r["task"] == mine]), 1)

    def test_reset_refuses_unknown_task_and_deleted_job_without_writing(self):
        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        cvat = FakeCvat()
        tasks = pk.cmd_setup(A, client=cvat)
        name = next(iter(tasks))

        class Bad:
            task = "khong-co"
        with self.assertRaises(SystemExit):
            pk.cmd_reset(Bad, client=cvat)
        cvat.deleted_jobs = {tasks[name]["job_id"]}
        cvat.ann.clear()

        class R:
            task = name
        with self.assertRaises(SystemExit) as cm:
            pk.cmd_reset(R, client=cvat)
        self.assertIn("setup", str(cm.exception))
        self.assertEqual(cvat.ann, {})                                     # khong ghi gi len CVAT

    def test_setup_recreates_tasks_that_were_deleted_on_cvat(self):
        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        cvat = FakeCvat()
        first = pk.cmd_setup(A, client=cvat)
        gone = next(iter(first.values()))["job_id"]
        cvat.deleted_jobs = {gone}                                         # ai do xoa task tren CVAT, tasks.json van con
        second = pk.cmd_setup(A, client=cvat)
        self.assertEqual(len(cvat.tasks), 3)                               # chi tao lai dung task da mat
        self.assertNotIn(gone, [v["job_id"] for v in second.values()])
        self.assertEqual(len(second), 2)

    def test_setup_stops_before_touching_cvat_when_a_scene_is_missing(self):
        pk.scene_dir = lambda s: os.path.join(self.tmp.name, "khong-co")

        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        cvat = FakeCvat()
        with self.assertRaises(SystemExit) as cm:
            pk.cmd_setup(A, client=cvat)
        self.assertIn("scene-0001", str(cm.exception))
        self.assertEqual((cvat.tasks, cvat.projects), ({}, {}))

    def test_setup_prints_a_link_per_person(self):
        import contextlib

        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pk.cmd_setup(A, client=FakeCvat())
        out = buf.getvalue()
        self.assertIn("Tao 2 task, da co 0", out)
        for who in ("A1", "A2"):
            self.assertIn(who, out)

    def test_setup_is_idempotent(self):
        class A:
            annotators, scenes, seed = "A1,A2", "scene-0001", 1
        pk.cmd_plan(A)
        cvat = FakeCvat()
        pk.cmd_setup(A, client=cvat)
        n = len(cvat.tasks)
        pk.cmd_setup(A, client=cvat)
        self.assertEqual(len(cvat.tasks), n)                               # chay lai khong tao task trung

    def test_report_writes_both_logs_and_results(self):
        import contextlib
        import io
        plan = pk.plan(["s1", "s2", "s3", "s4"], ["A1", "A2"])
        pk.write_csv(str(pk.PILOT_DIR / "plan.csv"), pk.PLAN_COLS, plan)
        rounds = []
        for i, p in enumerate(plan):
            tool = p["group"] == "tool"
            first_iou = 0.97 if tool else 0.90
            rounds.append({"task": p["task"], "round": 1, "accepted": int(tool and i % 2 == 0), "iou3d_mean": first_iou,
                           "iou_err": first_iou - 0.4, "unresolved": 0 if tool else 3, "time": 1000 + i})
            if not (tool and i % 2 == 0):
                rounds.append({"task": p["task"], "round": 2, "accepted": 1, "iou3d_mean": 0.999, "iou_err": 0.99, "unresolved": 0, "time": 2000 + i})
        pk.write_csv(str(pk.PILOT_DIR / "rounds.csv"), pk.ROUND_COLS, rounds)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pk.cmd_report(None)
        for f in ("pilot_log.csv", "pilot_log_err.csv"):
            self.assertEqual(len(pk.read_csv(str(pk.PILOT_DIR / f))), 8, f)
        err = {r["task_id"] + r["group"]: float(r["iou3d_mean"]) for r in pk.read_csv(str(pk.PILOT_DIR / "pilot_log_err.csv"))}
        allb = {r["task_id"] + r["group"]: float(r["iou3d_mean"]) for r in pk.read_csv(str(pk.PILOT_DIR / "pilot_log.csv"))}
        self.assertTrue(all(err[k] < allb[k] for k in err))                # rieng box bi chen loi thap hon trung binh moi box
        self.assertIn("pilot_log_err.csv", buf.getvalue())
        self.assertIn("ngoai 4 rule", buf.getvalue())
        self.assertTrue(os.path.exists(str(pk.PILOT_DIR / "pilot_log_result.md")))

    def test_report_lists_unfinished_tasks(self):
        import contextlib
        import io
        plan = pk.plan(["s1", "s2"], ["A1", "A2"])
        pk.write_csv(str(pk.PILOT_DIR / "plan.csv"), pk.PLAN_COLS, plan)
        rounds = [{"task": plan[0]["task"], "round": r, "accepted": 0, "iou3d_mean": 0.9, "iou_err": 0.5, "unresolved": 2, "time": 1000 + r}
                  for r in (1, 2)]
        pk.write_csv(str(pk.PILOT_DIR / "rounds.csv"), pk.ROUND_COLS, rounds)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pk.cmd_report(None)
        out = buf.getvalue()
        self.assertIn("CHUA XONG", out)
        self.assertIn("%d/%d task" % (len(plan), len(plan)), out)
        self.assertIn("da nop 2 lan", out)
        self.assertEqual(out.count("chua nop"), len(plan) - 1)

    def test_review_unknown_task_exits(self):
        class R:
            task = "khong-co"
        with self.assertRaises(SystemExit):
            pk.cmd_review(R, client=FakeCvat())


class TestMultiMachine(unittest.TestCase):
    """Moi nguoi chay CVAT tren may minh: goi rieng (bundle), goi ket qua (pack), gop ve mot cho (merge)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.src = {s: os.path.join(root, "src", "demo_scene-" + s) for s in ("0001", "0002")}
        self.inj = {s: make_scene(d)[1] for s, d in self.src.items()}
        self._old = (pk.PILOT_DIR, pk.scene_dir)
        pk.PILOT_DIR = type(pk.PILOT_DIR)(os.path.join(root, "pilot"))
        pk.scene_dir = lambda sc: self.src[sc.replace("scene-", "")]
        self.addCleanup(lambda: (setattr(pk, "PILOT_DIR", self._old[0]), setattr(pk, "scene_dir", self._old[1])))
        self.plan = os.path.join(root, "plan.csv")
        pk.write_csv(self.plan, pk.PLAN_COLS, [
            {"task": "p|scene-0001|A1|baseline", "scene": "scene-0001", "annotator": "A1", "group": "baseline"},
            {"task": "p|scene-0002|A1|tool", "scene": "scene-0002", "annotator": "A1", "group": "tool"},
            {"task": "p|scene-0001|A2|tool", "scene": "scene-0001", "annotator": "A2", "group": "tool"}])

    def bundle(self, who):
        class A:
            annotator, plan, out = who, self.plan, os.path.join(self.tmp.name, "out")
        return pk.cmd_bundle(A)

    def test_bundle_has_only_own_scenes_and_plan_and_hides_the_answer_key(self):
        z = zipfile.ZipFile(self.bundle("A1"))
        names = z.namelist()
        self.assertIn("data/demo_scene-0001/annotations.json", names)
        self.assertIn("data/demo_scene-0002/frames/f0.pcd", names)
        self.assertFalse([n for n in names if n.endswith("injected.json")])      # khong de dap an dang doc duoc
        self.assertIn("data/demo_scene-0002/injected.key", names)
        self.assertNotIn(b"BAD_SIZE", z.read("data/demo_scene-0002/injected.key"))
        rows = list(csv.DictReader(io.StringIO(z.read("data/pilot_plan_A1.csv").decode("utf-8-sig"))))
        self.assertEqual([r["annotator"] for r in rows], ["A1", "A1"])            # chi task cua A1
        dest = os.path.join(self.tmp.name, "may_A1")
        z.extractall(dest)
        neutral, injected = pk.load_scene(os.path.join(dest, "data", "demo_scene-0002"))
        self.assertEqual(injected, self.inj["0002"])                              # reviewer van doc duoc dap an
        self.assertEqual(len(neutral["tracks"]), 4)

    def test_bundle_only_ships_scenes_of_that_person(self):
        names = zipfile.ZipFile(self.bundle("A2")).namelist()
        self.assertTrue([n for n in names if "demo_scene-0001" in n])
        self.assertFalse([n for n in names if "demo_scene-0002" in n])

    def test_bundle_unknown_annotator_exits(self):
        with self.assertRaises(SystemExit):
            self.bundle("A9")

    def write_results(self, started, rounds):
        pk.PILOT_DIR.mkdir(parents=True, exist_ok=True)
        with open(str(pk.PILOT_DIR / "started.json"), "w", encoding="utf-8") as f:
            json.dump(started, f)
        pk.write_csv(str(pk.PILOT_DIR / "rounds.csv"), pk.ROUND_COLS, rounds)

    def rnd(self, task, n, ok):
        return {"task": task, "round": n, "accepted": ok, "iou3d_mean": 0.9, "iou_err": 0.5, "unresolved": 0 if ok else 2,
                "miss_rule": 0, "miss_other": 0, "damaged": 0, "time": 100 + n}

    def test_pack_then_merge_collects_results_from_every_machine(self):
        a1 = os.path.join(self.tmp.name, "kq_A1.zip"); a2 = os.path.join(self.tmp.name, "kq_A2.zip")
        self.write_results({"t1": 10.0}, [self.rnd("t1", 1, 0), self.rnd("t1", 2, 1)])
        pk.cmd_pack(type("A", (), {"out": a1}))
        self.write_results({"t2": 20.0}, [self.rnd("t2", 1, 1)])
        pk.cmd_pack(type("A", (), {"out": a2}))
        self.write_results({}, [])                                               # may nguoi chay pilot: chua co gi
        m = type("A", (), {"sources": [a1, a2]})
        pk.cmd_merge(m)
        pk.cmd_merge(m)                                                          # gop lai lan nua khong nhan doi
        started = json.load(open(str(pk.PILOT_DIR / "started.json"), encoding="utf-8"))
        rounds = pk.read_csv(str(pk.PILOT_DIR / "rounds.csv"))
        self.assertEqual(started, {"t1": 10.0, "t2": 20.0})
        self.assertEqual(sorted((r["task"], r["round"]) for r in rounds), [("t1", "1"), ("t1", "2"), ("t2", "1")])

    def test_merge_refuses_conflicting_results(self):
        a1 = os.path.join(self.tmp.name, "kq.zip")
        self.write_results({"t1": 10.0}, [self.rnd("t1", 1, 0)])
        pk.cmd_pack(type("A", (), {"out": a1}))
        self.write_results({"t1": 99.0}, [self.rnd("t1", 1, 0)])                 # cung task, gio bat dau khac
        with self.assertRaises(SystemExit):
            pk.cmd_merge(type("A", (), {"sources": [a1]}))


if __name__ == "__main__":
    unittest.main()
