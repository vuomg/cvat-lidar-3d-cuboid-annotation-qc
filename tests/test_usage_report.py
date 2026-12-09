"""Phan tich nhat ky thao tac cua extension: rule nao bao nham nhieu, nguoi dung xu ly bao nhieu, QC mat bao lau."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.evaluation import usage_report as ur  # noqa: E402

HEAD = "time,job,event,issue,class,frame,object_id,n,seconds,detail,rules_id\n"
LOG = HEAD + "\n".join([
    "2026-12-09T01:00:00.000Z,78,run,,,,,32,14.9,boxes=464;run=1,r1",
    "2026-12-09T01:00:00.000Z,78,flag,BAD_SIZE,,,,15,,run=1,r1",
    "2026-12-09T01:00:00.000Z,78,flag,LOW_LIDAR_PTS,,,,12,,run=1,r1",
    "2026-12-09T01:00:00.000Z,78,flag,OVERLAP,,,,5,,run=1,r1",
    "2026-12-09T01:01:00.000Z,78,go,LOW_LIDAR_PTS,Car,7,12,,,,r1",
    "2026-12-09T01:01:10.000Z,78,fp,LOW_LIDAR_PTS,Car,7,12,,,,r1",
    "2026-12-09T01:01:20.000Z,78,fp,LOW_LIDAR_PTS,Car,9,13,,,,r1",
    "2026-12-09T01:01:30.000Z,78,unfp,LOW_LIDAR_PTS,Car,9,13,,,,r1",          # bo danh dau: khong tinh
    "2026-12-09T01:02:00.000Z,78,fp,LOW_LIDAR_PTS,Car,7,12,,,,r1",            # danh dau lai cung box: van chi mot
    "2026-12-09T01:03:00.000Z,78,prune,BAD_SIZE,,,,2,,,r1",
    "2026-12-09T01:05:00.000Z,78,run,,,,,20,16.1,boxes=462;run=2,r1",
    "2026-12-09T01:05:00.000Z,78,flag,BAD_SIZE,,,,8,,run=2,r1",
    "2026-12-09T01:05:00.000Z,78,resolved,BAD_SIZE,,,,5,,run=2,r1",
]) + "\n"


class TestUsageReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "nhat_ky_job78.csv")
        with open(self.path, "w", encoding="utf-8-sig") as f:
            f.write(LOG)

    def test_per_issue_funnel_counts_only_the_first_run_as_flagged(self):
        s = ur.summarize(ur.read_logs([self.path]))
        bad, low = s["issues"]["BAD_SIZE"], s["issues"]["LOW_LIDAR_PTS"]
        self.assertEqual((bad["flagged"], bad["handled"], bad["fp"]), (15, 7, 0))         # 2 bi xoa + 5 het o lan chay sau
        self.assertEqual((low["flagged"], low["fp"], low["opened"]), (12, 1, 1))
        self.assertAlmostEqual(low["fp_rate"], 1 / 12)
        self.assertAlmostEqual(bad["handled_rate"], 7 / 15)
        self.assertEqual(s["issues"]["OVERLAP"]["handled"], 0)

    def test_qc_time_and_runs(self):
        s = ur.summarize(ur.read_logs([self.path]))
        self.assertEqual((s["qc"]["runs"], s["qc"]["jobs"]), (2, 1))
        self.assertAlmostEqual(s["qc"]["total_s"], 31.0)
        self.assertAlmostEqual(s["qc"]["median_s"], 15.5)

    def test_two_people_on_the_same_job_number_are_kept_apart(self):
        other = os.path.join(self.tmp.name, "nhat_ky_job78_b.csv")
        with open(other, "w", encoding="utf-8-sig") as f:
            f.write(LOG)
        s = ur.summarize(ur.read_logs([self.path, other]))
        self.assertEqual(s["issues"]["BAD_SIZE"]["flagged"], 30)                          # moi file la mot luot lam rieng
        self.assertEqual(s["qc"]["jobs"], 2)

    def test_findings_point_at_weak_rules(self):
        rows = ur.read_logs([self.path])
        s = ur.summarize(rows)
        s["issues"]["LOW_LIDAR_PTS"].update(flagged=10, fp=7, fp_rate=0.7)
        self.assertTrue(any("LOW_LIDAR_PTS" in f and "bao nham" in f for f in ur.findings(s)))
        self.assertTrue(any("OVERLAP" in f and "khong xu ly" in f for f in ur.findings(ur.summarize(rows))))

    def test_empty_log(self):
        with open(self.path, "w", encoding="utf-8-sig") as f:
            f.write(HEAD)
        s = ur.summarize(ur.read_logs([self.path]))
        self.assertEqual((s["issues"], s["qc"]["runs"], s["qc"]["median_s"]), ({}, 0, None))


if __name__ == "__main__":
    unittest.main()
