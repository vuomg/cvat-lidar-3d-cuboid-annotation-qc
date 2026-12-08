"""Viewer HTML: nhan ra box doi tac cua co OVERLAP tu chuoi detail do qc.py sinh."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.core import qc  # noqa: E402
from cuboidqc.viewer import build  # noqa: E402


def box(token):
    return {"token": token, "sample_token": "s", "instance_token": token, "translation": [10.0, 0.0, 1.0],
            "size": [2.0, 4.0, 1.5], "rotation": [1.0, 0.0, 0.0, 0.0], "num_lidar_pts": 50, "visibility_token": "4",
            "prev": "", "next": ""}


class TestPartner(unittest.TestCase):
    def _details(self, a, b):
        rows, _ = qc.analyze([box(a), box(b)], ["vehicle.car"] * 2, {})
        return {r[1]: r[5] for r in rows if r[3] == "OVERLAP"}

    def test_partner_is_read_from_the_real_qc_detail(self):
        d = self._details("aaaaaaaa1111", "bbbbbbbb2222")
        self.assertEqual(build.partner_of("OVERLAP", d["aaaaaaaa1111"]), "bbbbbbbb")
        self.assertEqual(build.partner_of("OVERLAP", d["bbbbbbbb2222"]), "aaaaaaaa")

    def test_short_cvat_style_tokens(self):
        d = self._details("t12:3", "s45")
        self.assertEqual(build.partner_of("OVERLAP", d["t12:3"]), "s45")
        self.assertEqual(build.partner_of("OVERLAP", d["s45"]), "t12:3")

    def test_other_issues_have_no_partner(self):
        self.assertIsNone(build.partner_of("BAD_SIZE", "IoU3D=0.5, chứa=90% với abcdefgh (c)"))


if __name__ == "__main__":
    unittest.main()
