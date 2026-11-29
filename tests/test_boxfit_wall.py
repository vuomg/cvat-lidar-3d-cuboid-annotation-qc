"""BOX_OFFSET khong duoc bao nham khi xe dau sat tuong: dich box ve phia tuong 'chua nhieu diem hon' vi co diem cua tuong.
Loi that tren job 2876 (#7 Truck frame 86): 'dich ~1.8 m se chua 514 diem thay vi 242' - da kiem tra bang mat: box khong lech."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cuboidqc.core import boxfit, qc  # noqa: E402


class Restore(unittest.TestCase):
    def setUp(self):
        self._saved = {k: getattr(qc, k) for k in qc.CONFIG_KEYS}

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(qc, k, v)


def grid(x0, x1, y0, y1, z0, z1, step):
    xs, ys, zs = np.arange(x0, x1, step), np.arange(y0, y1, step), np.arange(z0, z1, step)
    X, Y, Z = np.meshgrid(xs, ys, zs)
    return np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])


def truck_box():
    return {"token": "t", "sample_token": "s", "translation": [0.0, 0.0, 1.5], "size": [2.4, 9.0, 3.0], "rotation": [1, 0, 0, 0]}


def vehicle_points():
    """Mat ben + dau xe: cac diem nam trong box (x in +-4.5, y in +-1.2, z 0.3..3.0)."""
    return grid(-4.4, 4.4, -1.2, 1.2, 0.3, 3.0, 0.7)          # ~200 diem: thua nhu LiDAR that


def wall_points(y=1.7, top=7.0):
    """Tuong thang dung sat xe (0.5 m, trong tam dich +-1.5 m), cao hon noc xe, song song voi truc dai cua xe; day diem hon xe."""
    return grid(-6.0, 6.0, y, y + 0.1, 0.0, top, 0.2)


class TestWall(Restore):
    def _res(self, P):
        return boxfit.fit_box(truck_box(), P)

    def test_box_correct_next_to_a_wall_is_not_flagged(self):
        P = np.vstack([vehicle_points(), wall_points()])
        res = self._res(P)
        self.assertGreater(res["best"], 3 * res["cur"])                    # tuong keo "best" len (dung la ca bao nham that)
        self.assertGreater(res["above_best"], qc.FIT_ABOVE_PTS)            # cho de nghi dich toi nam duoi tuong
        self.assertEqual(res["above_cur"], 0)                              # con vi tri hien tai (xe) thi khong
        self.assertIsNone(boxfit.judge(res))

    def test_the_wall_alone_would_have_been_flagged_without_the_filter(self):
        P = np.vstack([vehicle_points(), wall_points()])
        qc.FIT_ABOVE_PTS = 10 ** 9                                         # tat bo loc
        self.assertEqual(boxfit.judge(self._res(P)), "WARNING")            # khong co bo loc thi bao nham, nhu tren job that

    def test_a_really_displaced_vehicle_is_still_flagged(self):
        P = vehicle_points() + np.array([0.0, 1.2, 0.0])                   # xe that nam lech ngang 1.2 m, khong co tuong
        res = self._res(P)
        self.assertEqual(res["above_best"], 0)
        self.assertIsNotNone(boxfit.judge(res))

    def test_a_displaced_vehicle_with_a_wall_far_away_is_still_flagged(self):
        P = np.vstack([vehicle_points() + np.array([0.0, 1.2, 0.0]), wall_points(y=9.0)])
        self.assertIsNotNone(boxfit.judge(self._res(P)))

    def test_low_curb_not_above_the_roof_does_not_trigger_the_filter(self):
        P = np.vstack([vehicle_points() + np.array([0.0, 1.2, 0.0]), wall_points(y=3.0, top=2.5)])    # bo thap hon noc xe
        res = self._res(P)
        self.assertEqual(res["above_best"], 0)

    def test_tall_structure_above_both_positions_is_not_an_exception(self):
        """Cay / bien bao ngay tren xe (co o ca vi tri hien tai): bo loc chi dung khi vi tri de nghi co NHIEU HON han."""
        res = {"cur": 100, "best": 300, "shift": 1.5, "compact": 1.0, "above_cur": 60, "above_best": 70}
        self.assertEqual(boxfit.judge(res), "ERROR")                          # dich 1.5 m va gap 3 lan diem: van la loi
        res["above_cur"] = 1
        self.assertIsNone(boxfit.judge(res))

    def test_threshold_boundary(self):
        base = {"cur": 100, "best": 300, "shift": 1.5, "compact": 1.0, "above_cur": 0}
        self.assertIsNotNone(boxfit.judge(dict(base, above_best=qc.FIT_ABOVE_PTS - 1)))
        self.assertIsNone(boxfit.judge(dict(base, above_best=qc.FIT_ABOVE_PTS)))


if __name__ == "__main__":
    unittest.main()
