"""Test cho cuboidqc.evaluation.heldout: tach scene train/test de do muc 'lac quan' cua profile."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.core import qc as qc  # noqa: E402
from cuboidqc.evaluation import heldout as ho  # noqa: E402


# Cac test trong file nay kiem luat theo QUY UOC nuScenes / thong ke tu du lieu; guideline (mac dinh moi) duoc test o test_guideline.py
def setUpModule():
    global _OLD
    _OLD = (qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX)
    qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX = "data", False


def tearDownModule():
    qc.SIZE_SOURCE, qc.RIDER_INSIDE_BOX = _OLD


def make(n, scene, length, prefix, pts=100, dist=5.0, cat="vehicle.car"):
    """n box cung class, chieu dai `length`, w/h co dinh; day du thong tin cho check_lidar."""
    out = []
    for i in range(n):
        out.append({"token": "%s%d" % (prefix, i), "sample_token": "smp-" + scene, "scene": scene,
                    "size": [1.9, length + 0.01 * (i % 5), 1.6], "num_lidar_pts": pts,
                    "visibility_token": "v4", "dist": dist, "cat": cat})
    return out


def dataset(rows):
    anns = [{k: v for k, v in r.items() if k not in ("scene", "dist", "cat")} for r in rows]
    return ho.Data(anns=anns, cats=[r["cat"] for r in rows], scenes=[r["scene"] for r in rows],
                   vis={"v4": "4"}, dist={r["token"]: r["dist"] for r in rows})


class TestFolds(unittest.TestCase):
    def test_partition_is_complete_disjoint_and_deterministic(self):
        scenes = ["s%d" % i for i in range(10)]
        folds = ho.make_folds(scenes, 5)
        self.assertEqual(len(folds), 5)
        flat = [s for f in folds for s in f]
        self.assertEqual(sorted(flat), sorted(scenes))
        self.assertEqual(len(set(flat)), 10)
        self.assertTrue(all(len(f) == 2 for f in folds))
        self.assertEqual(folds, ho.make_folds(list(reversed(scenes)), 5))     # khong phu thuoc thu tu dau vao

    def test_uneven_split(self):
        folds = ho.make_folds(["a", "b", "c", "d", "e"], 2)
        self.assertEqual(sorted(len(f) for f in folds), [2, 3])

    def test_bad_k(self):
        with self.assertRaises(ValueError):
            ho.make_folds(["a", "b"], 3)
        with self.assertRaises(ValueError):
            ho.make_folds(["a", "b"], 1)


class TestNoLeakage(unittest.TestCase):
    def test_profile_ignores_test_scene(self):
        rows = make(60, "tr", 4.0, "a") + make(60, "te", 4.0, "b")
        d1 = dataset(rows)
        rows2 = make(60, "tr", 4.0, "a") + make(60, "te", 9.0, "b", pts=1)    # doi het test scene
        d2 = dataset(rows2)
        r1, e1 = ho.fold_tables(d1, {"tr"})
        r2, e2 = ho.fold_tables(d2, {"tr"})
        self.assertEqual(r1, r2)
        self.assertEqual(e1, e2)

    def test_profile_uses_train_scene(self):
        d = dataset(make(60, "tr", 4.0, "a") + make(60, "te", 4.0, "b"))
        ranges, expect = ho.fold_tables(d, {"tr"})
        self.assertIn("vehicle.car", ranges)
        self.assertTrue(ranges["vehicle.car"][1].startswith("data"))
        self.assertIn(("vehicle.car", 0), expect)


class TestOptimism(unittest.TestCase):
    def setUp(self):
        # train: xe dai 4.0 m; test: xe dai 6.2 m (khac phan phoi). Trong-mau thay ca hai nen khong co gi bat thuong
        self.d = dataset(make(60, "tr", 4.0, "a") + make(60, "te", 6.2, "b"))

    def test_in_sample_hides_what_held_out_flags(self):
        res = ho.evaluate_fold(self.d, train={"tr"}, test={"te"})
        self.assertEqual(res["flags"]["held_out"]["BAD_SIZE"], 60)
        self.assertLess(res["flags"]["in_sample"]["BAD_SIZE"], 60)
        self.assertEqual(res["n_test"], 60)

    def test_same_distribution_flags_equal(self):
        d = dataset(make(60, "tr", 4.0, "a") + make(60, "te", 4.0, "b"))
        res = ho.evaluate_fold(d, train={"tr"}, test={"te"})
        self.assertEqual(res["flags"]["held_out"]["BAD_SIZE"], res["flags"]["in_sample"]["BAD_SIZE"])

    def test_lidar_flags_use_train_expectation(self):
        # train co 100 diem/box; test scene chi co 10 diem/box (thieu < 20% trung vi=100 -> ERROR)
        d = dataset(make(60, "tr", 4.0, "a", pts=100) + make(60, "te", 4.0, "b", pts=10))
        res = ho.evaluate_fold(d, train={"tr"}, test={"te"})
        self.assertEqual(res["flags"]["held_out"]["LOW_LIDAR_PTS"], 60)


class TestInjectionRecall(unittest.TestCase):
    def test_size_recall_levels(self):
        d = dataset(make(60, "tr", 4.0, "a") + make(60, "te", 4.0, "b"))
        res = ho.evaluate_fold(d, train={"tr"}, test={"te"}, seed=0)
        rec = res["recall"]["held_out"]
        self.assertEqual(rec["BAD_SIZE x2.0"], (60, 60))      # (bat duoc, tong): gap doi chieu dai luon ngoai khoang
        self.assertEqual(rec["BAD_SIZE x1.0"][0], 0)           # khong doi gi => khong bat (kiem chung bo do khong gian lan)
        self.assertEqual(rec["LOW_LIDAR_PTS 0 diem"], (60, 60))

    def test_injection_does_not_modify_input(self):
        d = dataset(make(60, "tr", 4.0, "a") + make(60, "te", 4.0, "b"))
        before = [list(a["size"]) for a in d.anns]
        ho.evaluate_fold(d, train={"tr"}, test={"te"}, seed=1)
        self.assertEqual(before, [list(a["size"]) for a in d.anns])

    def test_deterministic_for_seed(self):
        d = dataset(make(60, "tr", 4.0, "a") + make(60, "te", 4.0, "b"))
        self.assertEqual(ho.evaluate_fold(d, {"tr"}, {"te"}, seed=3), ho.evaluate_fold(d, {"tr"}, {"te"}, seed=3))


class TestByClass(unittest.TestCase):
    def test_held_out_flags_are_broken_down_by_class(self):
        rows = (make(60, "tr", 4.0, "a") + make(60, "te", 6.2, "b")
                + make(60, "te", 4.0, "c", cat="vehicle.truck") + make(60, "tr", 4.0, "d", cat="vehicle.truck"))
        res = ho.evaluate_fold(dataset(rows), train={"tr"}, test={"te"})
        by = res["by_class"]
        self.assertEqual(by["vehicle.car"], (60, 60))        # xe test dai 6.2 m, train 4.0 m
        self.assertEqual(by["vehicle.truck"][1], 60)

    def test_totals_are_summed_over_folds_and_rendered(self):
        rows = make(60, "a", 4.0, "x") + make(60, "b", 6.2, "y")
        res = ho.cross_validate(dataset(rows), k=2)
        self.assertEqual(res["total"]["by_class"]["vehicle.car"][1], 120)
        self.assertIn("vehicle.car", ho.render(res))


class TestCrossValidate(unittest.TestCase):
    def test_every_scene_is_tested_once(self):
        rows = []
        for i in range(4):
            rows += make(60, "s%d" % i, 4.0, "p%d_" % i)
        res = ho.cross_validate(dataset(rows), k=2)
        self.assertEqual(len(res["folds"]), 2)
        self.assertEqual(res["total"]["n_test"], 240)           # moi box dung lam test dung mot lan
        seen = [s for f in res["folds"] for s in f["test"]]
        self.assertEqual(sorted(seen), ["s0", "s1", "s2", "s3"])

    def test_render_mentions_both_modes(self):
        rows = make(60, "a", 4.0, "x") + make(60, "b", 4.0, "y")
        text = ho.render(ho.cross_validate(dataset(rows), k=2))
        self.assertIn("trong mau", text)
        self.assertIn("held-out", text)
        self.assertIn("BAD_SIZE", text)


if __name__ == "__main__":
    unittest.main()
