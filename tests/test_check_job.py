"""Test cuboidqc.cvat.check_job: chay checker tren mot job CVAT (CVAT gia trong tien trinh), chi DOC, khong ghi."""
import csv
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc import paths  # noqa: E402
from cuboidqc.core import pcdio  # noqa: E402
from cuboidqc.cvat import check_job as cj  # noqa: E402
from cuboidqc.cvat import client as cc  # noqa: E402

LABELS = [{"id": 1, "name": "Car", "attributes": []}, {"id": 2, "name": "Pedestrian", "attributes": []}]


def cuboid(frame, x, length=4.5):
    return {"type": "cuboid", "frame": frame, "outside": False, "occluded": False, "label_id": 1,
            "points": [x, 5.0, 0.8, 0, 0, 0, length, 1.9, 1.6] + [0] * 7, "attributes": []}


# track gom 3 keyframe: frame 2 co chieu dai 6.5 m (+44% so voi 4.5 m)
ANN = {"shapes": [], "tracks": [{"id": 4, "label_id": 1, "shapes": [cuboid(0, 10.0), cuboid(1, 11.0), cuboid(2, 12.0, 6.5)]}]}


class FakeJobCvat(BaseHTTPRequestHandler):
    log = []
    missing_frame = None

    def _send(self, code, obj=None, raw=None):
        body = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/octet-stream" if raw is not None else "application/vnd.cvat+json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        FakeJobCvat.log.append(("GET", self.path, self.headers.get("Authorization")))
        u = urlparse(self.path)
        if u.path == "/api/jobs/5":
            return self._send(200, {"id": 5, "task_id": 3, "type": "annotation", "state": "in progress"})
        if u.path == "/api/jobs/5/data/meta":
            return self._send(200, {"start_frame": 0, "size": 3, "chunks_updated_date": "t",
                                    "frames": [{"name": "f%d.pcd" % i} for i in range(3)]})
        if u.path == "/api/jobs/5/annotations":
            return self._send(200, ANN)
        if u.path == "/api/labels":
            return self._send(200, {"next": None, "results": LABELS})
        if u.path == "/api/jobs/5/data":
            q = parse_qs(u.query)
            n = int(q["number"][0])
            if n == FakeJobCvat.missing_frame:
                return self._send(404, {"detail": "no frame"})
            pts = np.array([[10 + n + dx * 0.3, 5 + dy * 0.3, 0.8, 1.0] for dx in range(-3, 4) for dy in range(-2, 3)],
                           dtype=np.float32)
            return self._send(200, raw=pcdio.pcd_bytes(pts))
        if u.path == "/api/jobs":
            return self._send(200, {"next": None, "results": [{"id": 5, "task_id": 3, "type": "annotation", "state": "new"}]})
        self._send(404, {"detail": "no"})

    def do_POST(self):
        FakeJobCvat.log.append(("POST", self.path, None))
        self._send(200, {"key": "K"})

    do_PUT = do_PATCH = do_DELETE = do_POST

    def log_message(self, *a):
        pass


class TestCheckJob(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeJobCvat)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        FakeJobCvat.log.clear()
        FakeJobCvat.missing_frame = None
        self.c = cc.Client("http://127.0.0.1:%d" % self.port, token="TESTTOKEN")

    def test_runs_checkers_and_finds_track_size_drift(self):
        res = cj.run(self.c, 5, str(paths.PROFILE))
        self.assertEqual(res["summary"]["cuboids"], 3)
        issues = {i for it in res["items"] for i in it["issues"]}
        self.assertIn("TRACK_SIZE_DRIFT", issues)
        drift = [it for it in res["items"] if "TRACK_SIZE_DRIFT" in it["issues"]]
        self.assertEqual([it["frame"] for it in drift], [2])
        self.assertEqual(drift[0]["track_id"], 4)

    def test_is_read_only(self):
        cj.run(self.c, 5, str(paths.PROFILE))
        self.assertTrue(FakeJobCvat.log)
        self.assertEqual({m for m, _p, _a in FakeJobCvat.log}, {"GET"})                 # khong POST/PUT/PATCH/DELETE
        self.assertTrue(all(a == "Token TESTTOKEN" for _m, _p, a in FakeJobCvat.log))

    def test_downloads_only_frames_that_have_cuboids(self):
        ann = {"shapes": [], "tracks": [{"id": 4, "label_id": 1, "shapes": [cuboid(0, 10.0), cuboid(2, 12.0)]}]}
        old = dict(globals()["ANN"])
        globals()["ANN"].update(ann)
        try:
            cj.run(self.c, 5, str(paths.PROFILE))
        finally:
            globals()["ANN"].update(old)
        got = sorted(p for _m, p, _a in FakeJobCvat.log if "/data?" in p)
        self.assertEqual(len(got), 2)
        self.assertTrue(all("type=frame" in p and "quality=original" in p for p in got))

    def test_missing_point_cloud_is_reported_not_silenced(self):
        FakeJobCvat.missing_frame = 1
        with self.assertRaises(cj.JobError) as cm:
            cj.run(self.c, 5, str(paths.PROFILE))
        self.assertIn("1", str(cm.exception))

    def test_report_text_and_csv(self):
        res = cj.run(self.c, 5, str(paths.PROFILE))
        text = cj.format_report(res, self.c, 5, task_id=3)
        self.assertIn("TRACK_SIZE_DRIFT", text)
        self.assertIn("/tasks/3/jobs/5?frame=2", text)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.csv")
            cj.write_csv(res, self.c, 5, 3, p)
            with open(p, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(list(rows[0]), ["frame", "track_id", "label", "severity", "issues", "dist_m", "note", "url"])
        self.assertTrue(any(r["frame"] == "2" and "TRACK_SIZE_DRIFT" in r["issues"] for r in rows))

    def test_list_jobs(self):
        lines = cj.list_jobs(self.c)
        self.assertEqual(len(lines), 1)
        self.assertIn("5", lines[0])
        self.assertIn("task 3", lines[0])

    def test_token_never_in_report(self):
        res = cj.run(self.c, 5, str(paths.PROFILE))
        self.assertNotIn("TESTTOKEN", cj.format_report(res, self.c, 5, task_id=3))


if __name__ == "__main__":
    unittest.main()
