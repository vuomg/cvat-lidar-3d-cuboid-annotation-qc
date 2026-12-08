"""QC gate toi thieu: quyet dinh PASS / NEED_REVIEW, khong bao gio PASS khi thieu du lieu, bao cao HTML an toan, chi doc."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.cvat import gate  # noqa: E402


def res(items=(), warnings=()):
    return {"summary": {"cuboids": 5, "flagged": len(items), "by_issue": {}, "by_severity": {}},
            "items": list(items), "warnings": list(warnings), "task_id": 3}


def item(sev="ERROR", note="ghi chu", label="Car"):
    return {"severity": sev, "frame": 2, "kind": "track", "track_id": 7, "shape_id": 1, "label": label,
            "issues": ["BAD_SIZE"], "notes": [note], "dist": 10.0}


class TestDecide(unittest.TestCase):
    def test_pass_only_when_nothing_flagged_and_data_complete(self):
        self.assertEqual(gate.decide(res(), has_pose=True)[0], "PASS")

    def test_any_flag_needs_review_never_auto_return(self):
        for sev in ("ERROR", "WARNING"):
            self.assertEqual(gate.decide(res([item(sev)]), has_pose=True)[0], "NEED_REVIEW")

    def test_missing_pose_or_points_is_not_a_pass(self):
        d, why = gate.decide(res(), has_pose=False)
        self.assertEqual(d, "NEED_REVIEW")
        self.assertIn("ego pose", " ".join(why))
        d, why = gate.decide(res(warnings=["Thiếu point cloud của 2 frame: bỏ qua"]), has_pose=True)
        self.assertEqual(d, "NEED_REVIEW")


class TestPose(unittest.TestCase):
    META = {"frames": [{"name": "a.pcd"}]}

    def test_has_pose_requires_every_frame_with_cuboids(self):
        self.assertTrue(gate.covers(self.META, ["a.pcd"]))
        self.assertFalse(gate.covers(self.META, ["a.pcd", "b.pcd"]))
        self.assertFalse(gate.covers(None, ["a.pcd"]))
        self.assertTrue(gate.covers(self.META, ["", "a.pcd"]))             # dem start_frame


class TestRunAgainstFakeCvat(unittest.TestCase):
    """gate.run tren CVAT gia: dung bo luat n2_04c, chi GET, thieu ego pose khong bao gio PASS."""

    def test_uses_topic_preset_read_only_and_needs_review_without_pose(self):
        import threading
        from http.server import HTTPServer
        from cuboidqc.core import qc, rules
        from cuboidqc.cvat import client as cc
        from tests.test_check_job import FakeJobCvat
        saved = {k: getattr(qc, k) for k in qc.CONFIG_KEYS}
        off = qc.DISABLED_CHECKS
        self.addCleanup(lambda: ([setattr(qc, k, v) for k, v in saved.items()], setattr(qc, "DISABLED_CHECKS", off)))
        srv = HTTPServer(("127.0.0.1", 0), FakeJobCvat)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        FakeJobCvat.log.clear()
        FakeJobCvat.missing_frame = None
        default = rules.DEFAULT_PRESET                         # gate phai ghim bo luat cua de, khong theo mac dinh chung
        rules.DEFAULT_PRESET = "guideline_plus"
        self.addCleanup(setattr, rules, "DEFAULT_PRESET", default)
        res_, decision, why = gate.run(cc.Client("http://127.0.0.1:%d" % srv.server_address[1], token="T"), 5, None)
        self.assertEqual(decision, "NEED_REVIEW")
        self.assertNotIn("TRACK_SIZE_DRIFT", res_["summary"]["by_issue"])      # tat trong n2_04c
        self.assertEqual({m for m, _p, _a in FakeJobCvat.log}, {"GET"})


class TestHtml(unittest.TestCase):
    def test_report_has_decision_link_and_escapes_text(self):
        h = gate.html_report(res([item(note="<script>x</script>", label="<b>")]), "NEED_REVIEW", ["1 cờ"], "http://h:1", 9)
        self.assertIn("NEED_REVIEW", h)
        self.assertIn("http://h:1/tasks/3/jobs/9?frame=2", h)
        self.assertNotIn("<script>x", h)
        self.assertNotIn("<b>", h)


if __name__ == "__main__":
    unittest.main()
