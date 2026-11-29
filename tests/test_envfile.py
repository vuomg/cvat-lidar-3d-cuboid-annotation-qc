"""Doc dang nhap CVAT tu .env.cvat (nguoi dung tu dien): phan tich, thu tu uu tien, khong ro ri, khong vao git."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc import paths  # noqa: E402
from cuboidqc.cvat import client as cc  # noqa: E402
from cuboidqc.cvat import envfile  # noqa: E402


def write(d, text, name=".env.cvat"):
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return p


class TestParse(unittest.TestCase):
    def test_basic_comments_blank_and_quotes(self):
        t = '# ghi chu\n\nCVAT_USER = alice \nCVAT_PASS="p a ss"\nCVAT_HOST=\'http://x:1\'\nexport CVAT_TOKEN=abc\n'
        self.assertEqual(envfile.parse(t), {"CVAT_USER": "alice", "CVAT_PASS": "p a ss", "CVAT_HOST": "http://x:1", "CVAT_TOKEN": "abc"})

    def test_value_may_contain_equals_and_hash_without_space(self):
        self.assertEqual(envfile.parse("CVAT_PASS=a=b#c\n")["CVAT_PASS"], "a=b#c")

    def test_trailing_comment_only_after_space_hash(self):
        self.assertEqual(envfile.parse("CVAT_USER=bob  # tai khoan\n")["CVAT_USER"], "bob")
        self.assertEqual(envfile.parse('CVAT_PASS="x # y"\n')["CVAT_PASS"], "x # y")          # trong nhay thi giu nguyen

    def test_crlf_and_bom(self):
        self.assertEqual(envfile.parse("﻿CVAT_USER=a\r\nCVAT_PASS=b\r\n"), {"CVAT_USER": "a", "CVAT_PASS": "b"})

    def test_garbage_lines_are_ignored(self):
        self.assertEqual(envfile.parse("khong co dau bang\n=khong ten\nCVAT_USER=ok\n"), {"CVAT_USER": "ok"})
        self.assertEqual(envfile.parse(None), {})


class TestRead(unittest.TestCase):
    def test_returns_only_nonempty_cvat_keys(self):
        with tempfile.TemporaryDirectory() as d:
            p = write(d, "PATH=/x\nCVAT_USER=alice\nCVAT_PASS=\nCVAT_HOST=http://h\nLUNG_TUNG=1\n")
            self.assertEqual(envfile.read(p), {"CVAT_USER": "alice", "CVAT_HOST": "http://h"})

    def test_missing_file_is_fine(self):
        self.assertEqual(envfile.read(os.path.join(tempfile.gettempdir(), "khong-co-file.env")), {})

    def test_does_not_touch_os_environ(self):
        with tempfile.TemporaryDirectory() as d:
            p = write(d, "CVAT_USER=alice\nCVAT_PASS=pw\n")
            with mock.patch.dict(os.environ, {}, clear=True):
                envfile.read(p)
                self.assertEqual(dict(os.environ), {})                      # khong ro ri sang tien trinh con


class TestClientFromEnv(unittest.TestCase):
    def _from_env(self, text, environ):
        with tempfile.TemporaryDirectory() as d:
            p = write(d, text)
            with mock.patch.object(envfile, "ENV_FILE", p), mock.patch.dict(os.environ, environ, clear=True):
                return cc.Client.from_env()

    def test_token_and_host_come_from_the_file(self):
        c = self._from_env("CVAT_HOST=http://cvat.local:9\nCVAT_TOKEN=tok123\n", {})
        self.assertEqual((c.token, c.host), ("tok123", "http://cvat.local:9"))

    def test_environment_beats_the_file(self):
        c = self._from_env("CVAT_TOKEN=tu-file\nCVAT_HOST=http://tu-file\n", {"CVAT_TOKEN": "tu-moi-truong", "CVAT_HOST": "http://tu-env"})
        self.assertEqual((c.token, c.host), ("tu-moi-truong", "http://tu-env"))

    def test_from_env_leaves_the_environment_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            p = write(d, "CVAT_TOKEN=tok\n")
            with mock.patch.object(envfile, "ENV_FILE", p), mock.patch.dict(os.environ, {}, clear=True):
                cc.Client.from_env()
                self.assertNotIn("CVAT_TOKEN", os.environ)

    def test_no_credentials_anywhere_exits_with_a_hint(self):
        with self.assertRaises(SystemExit) as cm:
            self._from_env("CVAT_USER=\nCVAT_PASS=\n", {})
        self.assertIn(".env.cvat", str(cm.exception))

    def test_user_and_password_trigger_login_with_those_values(self):
        with tempfile.TemporaryDirectory() as d:
            p = write(d, "CVAT_USER=alice\nCVAT_PASS=pw\n")
            with mock.patch.object(envfile, "ENV_FILE", p), mock.patch.dict(os.environ, {}, clear=True), \
                    mock.patch.object(cc.Client, "login", autospec=True) as login:
                cc.Client.from_env()
        self.assertEqual(login.call_args[0][1:], ("alice", "pw"))


class TestSafety(unittest.TestCase):
    ROOT = str(paths.ROOT)

    def _lines(self, name):
        with open(os.path.join(self.ROOT, name), encoding="utf-8") as f:
            return [ln.strip() for ln in f]

    def test_secret_file_is_ignored_by_git_and_docker(self):
        self.assertIn(".env.cvat", self._lines(".gitignore"))
        self.assertIn(".env.cvat", self._lines(".dockerignore"))

    def test_template_contains_no_credentials(self):
        with open(os.path.join(self.ROOT, ".env.cvat.example"), encoding="utf-8") as f:
            vals = envfile.parse(f.read())
        for k in ("CVAT_USER", "CVAT_PASS", "CVAT_TOKEN"):
            self.assertEqual(vals.get(k, ""), "", k)

    def test_git_would_not_track_the_real_file(self):
        r = subprocess.run(["git", "check-ignore", "-q", ".env.cvat"], cwd=self.ROOT)
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
