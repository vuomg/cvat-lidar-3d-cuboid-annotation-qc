"""Demo quet so voi GT (cuboidqc.evaluation.scan_vs_gt): doi chieu co cua tool voi danh sach loi chen."""
import json
import os
import re
import unittest

import numpy as np

from cuboidqc.evaluation import scan_vs_gt as sv
from cuboidqc.evaluation import scan_vs_gt_html as vh

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENE = os.path.join(ROOT, "data", "demo_scene-0103")


def _shape(frame, x, y=0.0):
    return {"frame": frame, "points": [x, y, 0.8] + [0.0] * 13, "outside": False, "occluded": False}


def _neutral():
    return {"tracks": [
        {"key": "carA", "label": "Car", "shapes": [_shape(0, 10.0), _shape(1, 11.0)]},
        {"key": "pedB", "label": "Pedestrian", "shapes": [_shape(0, 20.0, 5.0)]},
        {"key": "carC", "label": "Car", "shapes": [_shape(1, 30.0)]},
        {"key": "dup01", "label": "Car", "shapes": [_shape(1, 11.5)]},
        {"key": "carD", "label": "Car", "shapes": [_shape(1, 40.0)]},
        {"key": "carE", "label": "Car", "shapes": [_shape(1, 41.0)]},
    ]}


def _item(track_idx, frame, *issues):
    return {"track_id": track_idx + 1, "frame": frame, "issues": list(issues)}


class TestCompare(unittest.TestCase):
    def _status(self, res):
        return {(r["track"], r["frame"]): r["status"] for r in res["rows"]}

    def test_statuses_caught_other_missed(self):
        inj = [{"kind": "heading_flip", "expect_issue": "HEADING_REVERSED", "track": "carA", "frame": 0},
               {"kind": "offset_pedestrian", "expect_issue": "BOX_OFFSET", "track": "pedB", "frame": 0},
               {"kind": "size_car", "expect_issue": "BAD_SIZE", "track": "carC", "frame": 1}]
        items = [_item(0, 0, "HEADING_REVERSED"), _item(1, 0, "LOW_LIDAR_PTS")]
        st = self._status(sv.compare(_neutral(), inj, items))
        self.assertEqual(st[("carA", 0)], sv.CAUGHT)
        self.assertEqual(st[("pedB", 0)], sv.OTHER)
        self.assertEqual(st[("carC", 1)], sv.MISSED)

    def test_flag_on_uninjected_box_is_extra(self):
        inj = [{"kind": "heading_flip", "expect_issue": "HEADING_REVERSED", "track": "carA", "frame": 0}]
        res = sv.compare(_neutral(), inj, [_item(0, 0, "HEADING_REVERSED"), _item(2, 1, "BAD_SIZE")])
        self.assertEqual(res["extra"], [{"track": "carC", "frame": 1, "label": "Car", "issues": ["BAD_SIZE"]}])

    def test_duplicate_flag_on_original_counts_and_is_not_extra(self):
        """Box trung: co OVERLAP nam o box goc ngay canh -> van tinh la bat, va box goc khong bi tinh la co thua."""
        inj = [{"kind": "duplicate_box", "expect_issue": "OVERLAP", "track": "dup01", "frame": 1}]
        res = sv.compare(_neutral(), inj, [_item(0, 1, "OVERLAP")])
        self.assertEqual(self._status(res)[("dup01", 1)], sv.CAUGHT_PARTNER)
        self.assertEqual(res["extra"], [])
        self.assertEqual(res["partner"], 1)

    def test_duplicate_caught_directly_still_excludes_original(self):
        inj = [{"kind": "duplicate_box", "expect_issue": "OVERLAP", "track": "dup01", "frame": 1}]
        res = sv.compare(_neutral(), inj, [_item(0, 1, "OVERLAP"), _item(3, 1, "OVERLAP")])
        self.assertEqual(self._status(res)[("dup01", 1)], sv.CAUGHT)
        self.assertEqual(res["extra"], [])

    def test_far_overlap_is_not_the_duplicate_partner(self):
        """OVERLAP o cap box khac (cach xa box trung) khong duoc tinh la bat box trung, va van la co tren box goc."""
        inj = [{"kind": "duplicate_box", "expect_issue": "OVERLAP", "track": "dup01", "frame": 1}]
        res = sv.compare(_neutral(), inj, [_item(4, 1, "OVERLAP"), _item(5, 1, "OVERLAP")])
        self.assertEqual(self._status(res)[("dup01", 1)], sv.MISSED)
        self.assertEqual({e["track"] for e in res["extra"]}, {"carD", "carE"})

    def test_render_headline_counts_only_topic_checks(self):
        res = dict(sv.compare(_neutral(), [
            {"kind": "heading_flip", "expect_issue": "HEADING_REVERSED", "track": "carA", "frame": 0},
            {"kind": "offset_car", "expect_issue": "BOX_OFFSET", "track": "carC", "frame": 1}],
            [_item(0, 0, "HEADING_REVERSED")]),
            scene="scene-x", frames=2, tracks=6, boxes=7, seconds=0.5, preset="n2_04c", warnings=[])
        md = sv.render([res])
        self.assertIn("**1/1 (100%)**", md)          # 4 kiem tra cua de: 1/1
        self.assertIn("| 1/2 (50%) |", md)           # tat ca loi chen, ke ca BOX_OFFSET (tat trong n2_04c)
        self.assertIn("`n2_04c`", md)


def _cloud(*centers, n=50):
    """Point cloud gia: n diem quanh moi tam (x, y), cao 0.8 m (tren mat dat)."""
    rng = np.random.default_rng(0)
    return np.vstack([np.column_stack([x + rng.uniform(-0.5, 0.5, n), y + rng.uniform(-0.3, 0.3, n), np.full(n, 0.8)])
                      for x, y in centers])


class TestHtml(unittest.TestCase):
    def _result(self):
        neutral = _neutral()
        inj = [{"kind": "offset_car", "expect_issue": "BOX_OFFSET", "track": "carC", "frame": 1, "note": "dich </script> 3 m",
                "original_points": [30.0, 3.0, 0.8] + [0.0] * 13},
               {"kind": "duplicate_box", "expect_issue": "OVERLAP", "track": "dup01", "frame": 1, "note": "box trung"}]
        for t in neutral["tracks"]:                       # box that: dai 4 m, rong 2 m, cao 1.5 m
            for s in t["shapes"]:
                s["points"][6:9] = [4.0, 2.0, 1.5]
        inj[0]["original_points"][6:9] = [4.0, 2.0, 1.5]
        res = sv.compare(neutral, inj, [_item(0, 1, "OVERLAP"), _item(2, 1, "OVERLAP")])
        clouds = [_cloud((10.0, 0.0)), _cloud((30.0, 3.0))]          # frame 1: diem nam o vi tri GT, khong o box lech
        for row, i in zip(res["rows"], inj):
            row["view"] = vh.make_view(clouds[i["frame"]], neutral, i)
        res["player"] = vh.player_scene(clouds, neutral, inj, res)
        res.update(scene="scene-x", frames=2, tracks=6, boxes=7, seconds=0.5, preset="n2_04c", warnings=[])
        return res

    def test_view_counts_points_in_gold_and_current_box(self):
        v = self._result()["rows"][0]["view"]
        self.assertEqual(v["n_gold"], 50)                 # diem nam trong box GT
        self.assertEqual(v["n_cur"], 0)                   # box bi dich ngang 3 m: khong con diem nao
        self.assertIsNone(self._result()["rows"][1]["view"]["gold"])   # box trung khong co GT

    def test_player_marks_flags_errors_and_duplicate_partner(self):
        pl = self._result()["player"]
        self.assertEqual(len(pl["frames"]), 2)
        f1 = {b["k"]: b for b in pl["frames"][1]["b"]}
        self.assertEqual(f1["carC"]["f"], ["OVERLAP"])
        self.assertEqual(f1["carC"]["e"]["st"], sv.OTHER)
        self.assertEqual(f1["dup01"]["e"]["st"], sv.CAUGHT_PARTNER)
        self.assertEqual(f1["carA"].get("p"), 1)          # box goc bi box trung de len: khong tinh la co thua
        self.assertNotIn("p", f1["carC"])
        self.assertEqual(sorted(map(tuple, pl["marks"])), [(1, sv.CAUGHT_PARTNER), (1, sv.OTHER)])
        self.assertEqual(f1["carC"]["b"][5:], [0.8, 1.5])         # 3D: z tam + chieu cao box
        pts = np.frombuffer(__import__("base64").b64decode(pl["frames"][1]["p"]), "<i2").reshape(-1, 3)
        self.assertAlmostEqual(float(np.median(pts[:, 0])) / 10, 30.0, delta=0.2)    # dm -> m, dung vi tri
        self.assertAlmostEqual(float(np.median(pts[:, 1])) / 10, 3.0, delta=0.2)
        self.assertTrue(np.all(pts[:, 2] == 8))                     # z = 0.8 m -> 8 dm

    def test_html_is_self_contained_and_data_parses(self):
        page = vh.render_html([self._result()])
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        self.assertNotIn("http://", page.replace("http://localhost", ""))
        self.assertNotIn("https://", page)                # khong tai gi tu mang
        self.assertEqual(page.count('<article class="card"'), 2)
        self.assertEqual(page.lower().count("</script>"), 4)     # ghi chu co "</script>" khong duoc pha trang
        data = json.loads(re.search(r'<script type="application/json" id="player-data">(.*?)</script>', page, re.S).group(1))
        self.assertEqual([s["scene"] for s in data], ["scene-x"])


@unittest.skipUnless(os.path.isdir(SCENE), "can data/demo_scene-0103 (tao bang cuboidqc.cvat.demo)")
class TestScanRealScene(unittest.TestCase):
    def test_default_preset_catches_every_topic_error_on_real_scene(self):
        from cuboidqc.core import qc as qcrules
        saved = ({k: getattr(qcrules, k) for k in qcrules.CONFIG_KEYS}, set(qcrules.DISABLED_CHECKS))
        self.addCleanup(lambda: ([setattr(qcrules, k, v) for k, v in saved[0].items()],
                                 setattr(qcrules, "DISABLED_CHECKS", saved[1])))    # bo luat doi cau hinh toan cuc: tra lai
        res = sv.scan_scene(SCENE, views=True)
        self.assertEqual(res["preset"], "n2_04c")
        self.assertEqual(len(res["player"]["frames"]), res["frames"])
        self.assertTrue(all(r["view"] for r in res["rows"]))
        topic = [r for r in res["rows"] if r["expect"] in sv.TOPIC_ISSUES]
        self.assertTrue(topic)
        self.assertEqual([r for r in topic if r["status"] not in (sv.CAUGHT, sv.CAUGHT_PARTNER)], [])
        flagged = {i for e in res["extra"] for i in e["issues"]} | {i for r in res["rows"] for i in r["found"]}
        self.assertTrue(flagged <= set(sv.TOPIC_ISSUES), flagged)          # khong co co ngoai 4 kiem tra cua de


if __name__ == "__main__":
    unittest.main()
