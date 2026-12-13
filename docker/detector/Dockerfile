# Image chay detector 3D (OpenPCDet) cho tinh nang tim box THIEU (cuboidqc/core/missing.py).
# Dung lai image GPU cua CVAT da co tren may (Ubuntu 22.04, Python 3.10, torch 2.6 + CUDA 12.4) de khong tai lai torch;
# chi them nvcc 12.4 (kho apt NVIDIA), spconv va OpenPCDet. Khong sua image goc.
#
#   docker build -t cuboid-qc-detector docker/detector
#   (doi image goc: --build-arg BASE=<image co torch cu124>)
# Chay: xem scripts/run_detectors.ps1
ARG BASE=cvat.pth.facebookresearch.sam2.hiera_large:latest-gpu
FROM ${BASE}

ENV DEBIAN_FRONTEND=noninteractive
RUN curl -fsSL -o /tmp/keyring.deb \
        https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/cuda-keyring_1.1-1_all.deb \
    && dpkg -i /tmp/keyring.deb && rm /tmp/keyring.deb \
    && apt-get update -qq \
    && apt-get install -y -qq --no-install-recommends cuda-nvcc-12-4 cuda-cudart-dev-12-4 cuda-cccl-12-4 \
    && rm -rf /var/lib/apt/lists/*

# header cublas/cusparse/cusolver (ATen can khi build extension) lay tu cac goi pip nvidia-* di kem torch
ENV CUDA_HOME=/usr/local/cuda-12.4 \
    PATH=/usr/local/cuda-12.4/bin:${PATH} \
    NV=/usr/local/lib/python3.10/dist-packages/nvidia \
    TORCH_CUDA_ARCH_LIST="8.9"
ENV CPATH=${NV}/cublas/include:${NV}/cusparse/include:${NV}/cusolver/include:${NV}/curand/include:${NV}/cufft/include

RUN pip install --no-cache-dir spconv-cu124 easydict tensorboardX scikit-image numba pyquaternion gdown

ARG OPENPCDET_REF=master
RUN git clone --depth 1 --branch ${OPENPCDET_REF} https://github.com/open-mmlab/OpenPCDet.git /opt/OpenPCDet \
    && cd /opt/OpenPCDet && git rev-parse HEAD > /opt/OpenPCDet/COMMIT \
    && pip install --no-cache-dir --no-build-isolation -e . \
    && python -c "import torch, pcdet.ops.iou3d_nms.iou3d_nms_cuda, pcdet.ops.roiaware_pool3d.roiaware_pool3d_cuda; print('pcdet ops ok')"

# pcdet.datasets luon nap Argo2Dataset (can goi av2, khong dung toi): chi nap khi co av2
RUN cd /opt/OpenPCDet && python - <<'PY'
p = "pcdet/datasets/__init__.py"
s = open(p).read()
old = "from .argo2.argo2_dataset import Argo2Dataset"
assert old in s
s = s.replace(old, "try:\n    " + old + "\nexcept ImportError:  # can goi av2\n    Argo2Dataset = None")
open(p, "w").write(s)
# numpy 2 bo alias np.int / np.float / np.bool (OpenPCDet van dung): doi sang kieu Python, khong doi hanh vi
import pathlib, re
pat = re.compile(r"\bnp\.(int|float|bool)\b(?![0-9_])")
n = 0
for f in pathlib.Path("pcdet").rglob("*.py"):
    t = f.read_text()
    t2, k = pat.subn(r"\1", t)
    if k:
        f.write_text(t2)
        n += k
print("np alias da doi:", n)
PY

# CenterPoint pillar dong (cbgs_dyn_pp_centerpoint) can torch_scatter: ban dung san cho torch 2.6 + CUDA 12.4
RUN pip install --no-cache-dir torch-scatter -f https://data.pyg.org/whl/torch-2.6.0+cu124.html \
    && python -c "import torch, torch_scatter; print('torch_scatter', torch_scatter.__version__)"

WORKDIR /opt/OpenPCDet/tools
ENV PYTHONPATH=/work
ENTRYPOINT []
CMD ["bash"]
