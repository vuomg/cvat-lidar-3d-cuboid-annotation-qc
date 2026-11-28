"""Che do may ca nhan (--no-auth): khong token, nhung chi nhan yeu cau tu extension toi loopback."""
import http.client
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cuboidqc import paths  # noqa: E402
from cuboidqc.core import qc as qc  # noqa: E402
from cuboidqc.server import app as qs  # noqa: E402

CLIENT = {"X-QC-Client": qs.CLIENT_ID}


class Base(unittest.TestCase):
    no_auth = True
    token = None

    @classmethod
    def setUpClass(cls):
        cls._saved = ({k: getattr(qc, k) for k in qc.CONFIG_KEYS}, set(qc.DISABLED_CHECKS))
        cls.service = qs.QcService(str(paths.PROFILE))
        cls.httpd = qs.serve(cls.service, cls.token, port=0, quiet=True, no_auth=cls.no_auth)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        for k, v in cls._saved[0].items():
            setattr(qc, k, v)
        qc.DISABLED_CHECKS = cls._saved[1]

    def call(self, method, path, headers=None, body=None, host=None):
        """Dung http.client de dat duoc ca header Host (urllib khong cho gia)."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = dict(headers or {})
            c.putrequest(method, path, skip_host=host is not None)
            if host is not None:
                c.putheader("Host", host)
            data = json.dumps(body).encode() if body is not None else None
            if data is not None:
                h["Content-Type"] = "application/json"
                h["Content-Length"] = str(len(data))
            for k, v in h.items():
                c.putheader(k, v)
            c.endheaders(data)
            r = c.getresponse()
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
        finally:
            c.close()


class TestNoAuth(Base):
    def test_health_reports_no_auth(self):
        code, body = self.call("GET", "/health")
        self.assertEqual((code, body["auth"]), (200, False))

    def test_extension_header_is_enough_no_token_needed(self):
        self.assertEqual(self.call("GET", "/frames?job=j", CLIENT)[0], 200)
        self.assertEqual(self.call("GET", "/rules", CLIENT)[0], 200)

    def test_requests_without_the_extension_header_are_rejected(self):
        self.assertEqual(self.call("GET", "/frames?job=j")[0], 401)
        self.assertEqual(self.call("GET", "/rules")[0], 401)
        self.assertEqual(self.call("GET", "/frames?job=j", {"X-QC-Client": "khac"})[0], 401)
        self.assertEqual(self.call("POST", "/qc", {}, {"job": "j"})[0], 401)
        self.assertEqual(self.call("PUT", "/rules", {}, {"reset": True})[0], 401)

    def test_web_page_origin_is_rejected_even_with_the_header(self):
        for origin in ("https://evil.example", "http://localhost:8080", "null"):
            with self.subTest(origin=origin):
                self.assertEqual(self.call("GET", "/rules", dict(CLIENT, Origin=origin))[0], 401)

    def test_extension_origin_is_accepted(self):
        self.assertEqual(self.call("GET", "/rules", dict(CLIENT, Origin="chrome-extension://abcdef"))[0], 200)

    def test_dns_rebinding_host_is_rejected(self):
        for host in ("evil.example:1836", "127.0.0.1.evil.example", "10.0.0.5:1836"):
            with self.subTest(host=host):
                self.assertEqual(self.call("GET", "/rules", CLIENT, host=host)[0], 401)
        for host in ("127.0.0.1:1836", "localhost:1836", "localhost", "[::1]:1836"):
            with self.subTest(host=host):
                self.assertEqual(self.call("GET", "/rules", CLIENT, host=host)[0], 200)

    def test_token_header_is_not_a_bypass_and_not_required(self):
        self.assertEqual(self.call("GET", "/rules", {"X-QC-Token": "x"})[0], 401)         # co token, thieu header client
        self.assertEqual(self.call("GET", "/rules", dict(CLIENT, **{"X-QC-Token": "bat-ky"}))[0], 200)

    def test_cors_stays_closed(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("OPTIONS", "/rules", headers={"Origin": "https://evil.example",
                                                "Access-Control-Request-Headers": "x-qc-client"})
        r = c.getresponse()
        r.read()
        c.close()
        self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))        # preflight cua trang web khong duoc cho phep


class TestTokenModeUnchanged(Base):
    no_auth = False
    token = "tok-1234567890abcdef"

    def test_health_reports_auth(self):
        self.assertTrue(self.call("GET", "/health")[1]["auth"])

    def test_client_header_alone_does_not_pass(self):
        self.assertEqual(self.call("GET", "/rules", CLIENT)[0], 401)

    def test_token_passes(self):
        self.assertEqual(self.call("GET", "/rules", {"X-QC-Token": self.token})[0], 200)
        self.assertEqual(self.call("GET", "/rules", {"X-QC-Token": "sai"})[0], 401)


if __name__ == "__main__":
    unittest.main()
