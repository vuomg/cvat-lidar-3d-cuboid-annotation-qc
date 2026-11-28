"""Test cho lay mau co de duyet va tinh precision tu decisions.csv."""
import csv
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.evaluation import review_sample as rs  # noqa: E402
from cuboidqc.evaluation import precision as pr  # noqa: E402


def rows(spec):
    """spec: {(issue, sev): n} -> list dong bao cao."""
    out = []
    for (issue, sev), n in spec.items():
        for i in range(n):
            out.append({"sample_token": "s%d" % i, "annotation_token": "%s-%s-%d" % (issue, sev, i),
                        "category": "vehicle.car", "issue": issue, "severity": sev, "detail": "d"})
    return out


class TestAllocate(unittest.TestCase):
    def test_equal_share(self):
        self.assertEqual(rs.allocate({"a": 100, "b": 100}, 20), {"a": 10, "b": 10})

    def test_small_stratum_capped_and_leftover_redistributed(self):
        q = rs.allocate({"a": 3, "b": 100, "c": 100}, 30)
        self.assertEqual(q["a"], 3)
        self.assertEqual(q["b"] + q["c"], 27)
        self.assertEqual(sum(q.values()), 30)

    def test_n_larger_than_population_takes_all(self):
        self.assertEqual(rs.allocate({"a": 3, "b": 4}, 100), {"a": 3, "b": 4})

    def test_empty(self):
        self.assertEqual(rs.allocate({}, 10), {})


class TestSample(unittest.TestCase):
    def setUp(self):
        self.rows = rows({("BAD_SIZE", "WARNING"): 500, ("BAD_SIZE", "ERROR"): 30, ("OVERLAP", "ERROR"): 20,
                          ("LOW_LIDAR_PTS", "INFO"): 800, ("HEADING_REVERSED", "WARNING"): 1})

    def test_excludes_info_and_hits_every_stratum(self):
        chosen, meta = rs.sample(self.rows, 40, seed=1)
        self.assertEqual(len(chosen), 40)
        self.assertNotIn("INFO", {r["severity"] for r in chosen})
        self.assertEqual(set(meta["sampled"]), {"BAD_SIZE|WARNING", "BAD_SIZE|ERROR", "OVERLAP|ERROR",
                                                "HEADING_REVERSED|WARNING"})
        self.assertEqual(meta["population"]["BAD_SIZE|WARNING"], 500)
        self.assertEqual(meta["sampled"]["HEADING_REVERSED|WARNING"], 1)       # co 1 box thi lay 1

    def test_no_duplicates_and_deterministic(self):
        a, _ = rs.sample(self.rows, 40, seed=7)
        b, _ = rs.sample(self.rows, 40, seed=7)
        c, _ = rs.sample(self.rows, 40, seed=8)
        keys = [(r["annotation_token"], r["issue"]) for r in a]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_write_and_read_back(self):
        chosen, meta = rs.sample(self.rows, 10, seed=0)
        with tempfile.TemporaryDirectory() as d:
            rs.write(chosen, meta, os.path.join(d, "sample.csv"), os.path.join(d, "meta.json"))
            with open(os.path.join(d, "sample.csv"), encoding="utf-8-sig", newline="") as f:
                back = list(csv.DictReader(f))
            self.assertEqual(len(back), 10)
            self.assertEqual(list(back[0]), ["sample_token", "annotation_token", "category", "issue", "severity", "detail"])
            with open(os.path.join(d, "meta.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["n"], 10)


class TestMergedStrata(unittest.TestCase):
    """Viewer gop cac dong BAD_SIZE (w, l, h) thanh mot co; tang lay mau phai tinh tren co DA GOP."""

    def test_report_rows_are_merged_per_box_and_issue(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.csv")
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                f.write("sample_token,annotation_token,category,issue,severity,detail" + chr(10)
                        + chr(10).join(["s,t1,c,BAD_SIZE,WARNING,w", "s,t1,c,BAD_SIZE,ERROR,l",
                                        "s,t1,c,BAD_SIZE,WARNING,h", "s,t2,c,LOW_LIDAR_PTS,INFO,x"]) + chr(10))
            merged = rs.read_report(p)
        self.assertEqual(len(merged), 1)                    # 3 dong -> 1 co; INFO bo
        self.assertEqual(merged[0]["severity"], "ERROR")    # lay muc nang nhat
        self.assertIn("w", merged[0]["detail"])


class TestViewerSelection(unittest.TestCase):
    def test_only_restricts_to_sample_and_skips_biased_pick(self):
        from cuboidqc.viewer import build as vb
        merged = [["s", "t%d" % i, "c", "BAD_SIZE", "WARNING", "d"] for i in range(50)]
        only = {("t7", "BAD_SIZE"), ("t41", "BAD_SIZE")}
        got = vb.choose(merged, 5, only)
        self.assertEqual({r[1] for r in got}, {"t7", "t41"})        # khong bi cat o max_items=5
        self.assertEqual(len(vb.choose(merged, 5)), 5)              # khong co only: hanh vi cu

    def test_only_ignores_other_issue_of_same_box(self):
        from cuboidqc.viewer import build as vb
        merged = [["s", "t1", "c", "BAD_SIZE", "WARNING", "d"], ["s", "t1", "c", "OVERLAP", "ERROR", "d"]]
        got = vb.choose(merged, 10, {("t1", "OVERLAP")})
        self.assertEqual([r[3] for r in got], ["OVERLAP"])


class TestWilson(unittest.TestCase):
    def test_known_value(self):
        lo, hi = pr.wilson(5, 10)
        self.assertAlmostEqual(lo, 0.237, places=2)
        self.assertAlmostEqual(hi, 0.763, places=2)

    def test_bounds_and_extremes(self):
        lo, hi = pr.wilson(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertGreater(hi, 0.2)
        lo, hi = pr.wilson(10, 10)
        self.assertLess(lo, 0.8)
        self.assertEqual(hi, 1.0)
        self.assertIsNone(pr.wilson(0, 0))

    def test_more_data_narrower(self):
        a, b = pr.wilson(5, 10), pr.wilson(50, 100)
        self.assertLess(b[1] - b[0], a[1] - a[0])


def dec(issue, sev, yes, no, skip=0):
    out = []
    for i in range(yes + no + skip):
        out.append({"annotation_token": "%s%s%d" % (issue, sev, i), "issue": issue, "severity": sev,
                    "category": "c", "decision": "yes" if i < yes else "no" if i < yes + no else "skip"})
    return out


class TestEstimate(unittest.TestCase):
    POP = {"A|ERROR": 1000, "B|WARNING": 1000}

    def test_per_stratum_and_skips_excluded(self):
        est = pr.estimate(dec("A", "ERROR", 8, 2, skip=5), self.POP)
        s = est["strata"]["A|ERROR"]
        self.assertEqual((s["yes"], s["no"], s["skip"]), (8, 2, 5))
        self.assertAlmostEqual(s["precision"], 0.8)
        self.assertLess(s["lo"], 0.8)
        self.assertGreater(s["hi"], 0.8)

    def test_overall_is_population_weighted(self):
        d = dec("A", "ERROR", 10, 0) + dec("B", "WARNING", 0, 10)
        est = pr.estimate(d, self.POP)
        self.assertAlmostEqual(est["overall"]["precision"], 0.5)
        est2 = pr.estimate(d, {"A|ERROR": 3000, "B|WARNING": 1000})
        self.assertAlmostEqual(est2["overall"]["precision"], 0.75)

    def test_stratum_without_decisions_reported_not_counted(self):
        est = pr.estimate(dec("A", "ERROR", 10, 0), self.POP)
        self.assertIn("B|WARNING", est["missing"])
        self.assertAlmostEqual(est["overall"]["precision"], 1.0)       # chi tinh tang co du lieu
        self.assertAlmostEqual(est["overall"]["coverage"], 0.5)         # nhung bao cao ro chi phu 50% so co

    def test_unknown_stratum_is_error(self):
        with self.assertRaises(ValueError):
            pr.estimate(dec("Z", "ERROR", 1, 1), self.POP)

    def test_no_decisions_at_all(self):
        est = pr.estimate([], self.POP)
        self.assertIsNone(est["overall"]["precision"])

    def test_read_decisions_with_bom(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "decisions.csv")
            with open(p, "w", encoding="utf-8-sig", newline="") as f:     # viewer ghi BOM
                f.write("annotation_token,issue,severity,category,decision\nt1,A,ERROR,c,yes\nt2,A,ERROR,c,no\n")
            got = pr.read_decisions(p)
            self.assertEqual([r["decision"] for r in got], ["yes", "no"])
            self.assertEqual(got[0]["issue"], "A")

    def test_render_states_uncertainty(self):
        text = pr.render(pr.estimate(dec("A", "ERROR", 8, 2), self.POP))
        self.assertIn("A|ERROR", text)
        self.assertIn("95%", text)
        self.assertIn("B|WARNING", text)             # tang chua duyet duoc neu ra


if __name__ == "__main__":
    unittest.main()
