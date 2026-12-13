#!/usr/bin/env python3
"""Chay detector 3D (OpenPCDet, weight nuScenes) tren cac canh pilot -> file detections cho MISSING_BOX.

Detector doc nuScenes THO (gop 10 sweep nhu luc train, he toa do LiDAR cua keyframe), KHONG doc pcd cua task
(pcd chi 1 sweep, model se kem di nhieu). Box du doan duoc doi sang he ego cua keyframe = he cua pcd trong task.
Ghi: <out>/<scene>/<model>.json  {"model", "frames": {"0": [[x, y, z, l, w, h, yaw, score, class], ...]}}

Can: torch ban CUDA + OpenPCDet da build (khong co trong requirements.txt) -> dung image docker/detector, xem
scripts/run_detectors.ps1. Trong container (thu muc OpenPCDet/tools, vi file cfg dung duong dan tuong doi):
  python -m cuboidqc.evaluation.run_detector --dataroot /nusc --download         # ca 3 model trong MODELS
  python -m cuboidqc.evaluation.run_detector --dataroot /nusc --models centerpoint --scenes scene-0103
"""
import argparse
import json
import math
import os

import numpy as np

from cuboidqc import paths
from cuboidqc.core import lidar as lidar
from cuboidqc.core import qc as qc

PILOT_SCENES = ("scene-0061", "scene-0103", "scene-0553", "scene-0655", "scene-0757", "scene-0796", "scene-0916",
                "scene-1100")
NSWEEPS = 10
NEAR_RADIUS = 1.0          # OpenPCDet bo diem sat xe (than xe) o cac sweep cu: |x| < 1 va |y| < 1 (o vuong)
# model zoo OpenPCDet (README, bang NuScenes): ten -> (file cfg trong tools/, file weight, id Google Drive)
# Ba kieu xu ly diem khac nhau de phieu it trung loi: voxel + transformer, voxel thua, pillar.
# (CenterPoint voxel 0.075, id 1XOHAWm1MPkCKr1gqmc3TWi5AYZgPsgxU, tra 404 tu 12/2026 nen dung ban pillar.)
MODELS = {
    "transfusion_l": ("cfgs/nuscenes_models/transfusion_lidar.yaml", "transfusion_l.pth", "1cuZ2qdDnxSwTCsiXWwbqCGF-uoazTXbz"),
    "voxelnext": ("cfgs/nuscenes_models/cbgs_voxel0075_voxelnext.yaml", "voxelnext_voxel0075.pth",
                  "1IV7e7G9X-61KXSjMGtQo579pzDNbhwvf"),
    "centerpoint_pp": ("cfgs/nuscenes_models/cbgs_dyn_pp_centerpoint.yaml", "centerpoint_pillar.pth",
                       "1UvGm6mROMyJzeSRu7OD1leU_YWoAZG7v"),
}
DRIVE_URL = "https://drive.usercontent.google.com/download?id=%s&export=download&confirm=t"


class Sweeps:
    """Gop sweep LIDAR_TOP quanh moi keyframe theo cach OpenPCDet chuan bi du lieu nuScenes."""

    def __init__(self, root, version):
        self.root = root
        self.sd = {s["token"]: s for s in qc.load_table(root, version, "sample_data")}
        self.ego = {e["token"]: e for e in qc.load_table(root, version, "ego_pose")}
        self.cs = {c["token"]: c for c in qc.load_table(root, version, "calibrated_sensor")}
        self.key = {s["sample_token"]: s for s in self.sd.values()
                    if s.get("is_key_frame") and "LIDAR_TOP" in s.get("filename", "")}

    def _pose(self, s):
        """Ma tran 4x4 lidar -> global cua sample_data s."""
        e, c = self.ego[s["ego_pose_token"]], self.cs[s["calibrated_sensor_token"]]
        return _mat(c["rotation"], c["translation"], ego=(e["rotation"], e["translation"]))

    def lidar_calib(self, sample_token):
        """(R 3x3, t) lidar -> ego cua keyframe."""
        c = self.cs[self.key[sample_token]["calibrated_sensor_token"]]
        return np.array(lidar.quat_to_mat(c["rotation"])), np.array(c["translation"], dtype=np.float64)

    def points(self, sample_token, nsweeps=NSWEEPS):
        """Mang Nx5 float32 (x, y, z, intensity, do tre so voi keyframe giay) trong he LiDAR cua keyframe."""
        k = self.key[sample_token]
        to_key = np.linalg.inv(self._pose(k))
        out, s = [], k
        for i in range(nsweeps):
            raw = np.fromfile(os.path.join(self.root, s["filename"]), dtype="<f4")
            P = raw[:len(raw) // 5 * 5].reshape(-1, 5)[:, :4].astype(np.float64)
            if i > 0:
                P = P[~((np.abs(P[:, 0]) < NEAR_RADIUS) & (np.abs(P[:, 1]) < NEAR_RADIUS))]
                T = to_key @ self._pose(s)
                P[:, :3] = P[:, :3] @ T[:3, :3].T + T[:3, 3]
            lag = (k["timestamp"] - s["timestamp"]) / 1e6
            out.append(np.c_[P, np.full(len(P), lag)])
            if not s.get("prev"):
                break
            s = self.sd[s["prev"]]
        return np.concatenate(out).astype(np.float32)


def _mat(q, t, ego=None):
    T = np.eye(4)
    T[:3, :3] = lidar.quat_to_mat(q)
    T[:3, 3] = t
    if ego is not None:
        E = np.eye(4)
        E[:3, :3] = lidar.quat_to_mat(ego[0])
        E[:3, 3] = ego[1]
        T = E @ T
    return T


def boxes_lidar_to_ego(boxes, R, t):
    """Box OpenPCDet [x, y, z, dx(dai), dy(rong), dz(cao), heading, ...] he LiDAR -> list [x, y, z, l, w, h, yaw] he ego."""
    yaw0 = math.atan2(R[1, 0], R[0, 0])
    out = []
    for b in np.asarray(boxes, dtype=np.float64):
        c = R @ b[:3] + t
        yaw = (b[6] + yaw0 + math.pi) % (2 * math.pi) - math.pi
        out.append([float(c[0]), float(c[1]), float(c[2]), float(b[3]), float(b[4]), float(b[5]), yaw])
    return out


def scene_tokens(root, version, scene):
    scenes = {s["name"]: s for s in qc.load_table(root, version, "scene")}
    samples = {s["token"]: s for s in qc.load_table(root, version, "sample")}
    order, t = [], scenes[scene]["first_sample_token"]
    while t:
        order.append(t)
        t = samples[t]["next"]
    return order


def write(out_dir, scene, model, frames, tokens):
    """tokens: sample_token theo chi so frame (server QC dung de noi voi frame cua job qua meta.json)."""
    path = paths.ensure_parent(os.path.join(out_dir, scene, model + ".json"))
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"model": model, "scene": scene, "tokens": {str(i): t for i, t in enumerate(tokens)},
                   "frames": {str(k): v for k, v in frames.items()}}, f)
    return path


class PcdetDetector:
    """Boc OpenPCDet (import luc dung de cac phan khac chay duoc khi chua cai)."""

    def __init__(self, cfg_file, ckpt):
        import logging
        import torch
        from easydict import EasyDict
        from pcdet.config import cfg_from_yaml_file
        from pcdet.datasets import DatasetTemplate
        from pcdet.models import build_network, load_data_to_gpu
        if not torch.cuda.is_available():
            raise SystemExit("torch khong thay GPU CUDA: can torch ban CUDA de chay OpenPCDet")
        cfg = EasyDict()                  # cfg toan cuc cua pcdet TRON cau hinh: nap model thu hai se dinh khoa cua model truoc
        cfg_from_yaml_file(cfg_file, cfg)
        log = logging.getLogger("run_detector")
        self.ds = DatasetTemplate(dataset_cfg=cfg.DATA_CONFIG, class_names=cfg.CLASS_NAMES, training=False,
                                  root_path=None, logger=log)
        self.model = build_network(model_cfg=cfg.MODEL, num_class=len(cfg.CLASS_NAMES), dataset=self.ds)
        self.model.load_params_from_file(filename=ckpt, logger=log, to_cpu=False)
        self.model.cuda().eval()
        self.names = list(cfg.CLASS_NAMES)
        self._torch, self._to_gpu = torch, load_data_to_gpu

    def __call__(self, points):
        """Nx5 he LiDAR -> (boxes Mx7, scores, class names)."""
        d = self.ds.prepare_data({"points": points, "frame_id": 0})
        d = self.ds.collate_batch([d])
        self._to_gpu(d)
        with self._torch.no_grad():
            pred, _ = self.model.forward(d)
        p = pred[0]
        return (p["pred_boxes"][:, :7].cpu().numpy(), p["pred_scores"].cpu().numpy(),
                [self.names[i - 1] for i in p["pred_labels"].cpu().numpy()])


def run(detector, sweeps, root, version, scene, model, out_dir, score_floor=0.1):
    frames = {}
    tokens = scene_tokens(root, version, scene)
    for i, tok in enumerate(tokens):
        boxes, scores, names = detector(sweeps.points(tok))
        R, t = sweeps.lidar_calib(tok)
        keep = scores >= score_floor
        ego = boxes_lidar_to_ego(boxes[keep], R, t)
        frames[i] = [b + [round(float(s), 4), n] for b, s, n in zip(ego, scores[keep], np.array(names)[keep])]
    return write(out_dir, scene, model, frames, tokens)


def download(ckpt_dir, names):
    """Tai weight con thieu tu Google Drive. File tai ve phai la checkpoint PyTorch (zip, bat dau bang 'PK'),
    khong thi bao loi (Drive tra trang HTML khi file bi go / het luot tai)."""
    import urllib.request
    os.makedirs(ckpt_dir, exist_ok=True)
    for name in names:
        path = os.path.join(ckpt_dir, MODELS[name][1])
        if os.path.exists(path):
            continue
        tmp = path + ".part"
        try:
            urllib.request.urlretrieve(DRIVE_URL % MODELS[name][2], tmp)
        except OSError as e:
            raise SystemExit("Khong tai duoc weight %s: %s" % (name, e))
        with open(tmp, "rb") as f:
            ok = f.read(2) == b"PK"
        if not ok:
            os.remove(tmp)
            raise SystemExit("Weight %s tai ve khong phai checkpoint PyTorch (link Drive hong?)" % name)
        os.replace(tmp, path)
        print("da tai", name, os.path.getsize(path), "byte", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataroot", required=True)
    ap.add_argument("--version", default="v1.0-mini")
    ap.add_argument("--models", nargs="*", default=list(MODELS), choices=list(MODELS))
    ap.add_argument("--ckpt-dir", default=os.path.join(paths.DATA, "detector_ckpt"))
    ap.add_argument("--download", action="store_true", help="tai weight con thieu truoc khi chay")
    ap.add_argument("--scenes", nargs="*", default=list(PILOT_SCENES))
    ap.add_argument("--out", default=os.path.join(paths.DATA, "detections"))
    ap.add_argument("--score-floor", type=float, default=0.1, help="bo du doan diem thap hon (giam dung luong file)")
    args = ap.parse_args()
    if args.download:
        download(args.ckpt_dir, args.models)
    sw = Sweeps(args.dataroot, args.version)
    for name in args.models:                       # lan luot tung model de vua 6 GB VRAM
        cfg_file, ckpt, _ = MODELS[name]
        det = PcdetDetector(cfg_file, os.path.join(args.ckpt_dir, ckpt))
        for scene in args.scenes:
            print(run(det, sw, args.dataroot, args.version, scene, name, args.out, args.score_floor), flush=True)
        del det
        import torch
        torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
