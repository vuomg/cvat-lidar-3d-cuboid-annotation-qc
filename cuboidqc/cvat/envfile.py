"""Doc thong tin dang nhap CVAT tu file `.env.cvat` (nguoi dung TU dien; file nam trong .gitignore va .dockerignore).

Quy tac an toan:
  - Bien moi truong dat san luon thang file (Client.from_env chon bien truoc, file sau).
  - Gia tri rong bi bo qua.
  - Chi doc vao bien cuc bo, KHONG ghi vao os.environ; khong bao gio in gia tri (mat khau, token).
"""
import os

from cuboidqc import paths

ENV_FILE = paths.ROOT / ".env.cvat"
KEYS = ("CVAT_HOST", "CVAT_USER", "CVAT_PASS", "CVAT_TOKEN")


def parse(text):
    """'KEY=value' moi dong; bo dong trong va dong chu thich (#); chap nhan 'export KEY=value', dau nhay don / kep bao quanh."""
    out = {}
    for raw in (text or "").lstrip("﻿").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        elif " #" in val:                       # chu thich cuoi dong (chi khi khong co dau nhay)
            val = val.split(" #", 1)[0].rstrip()
        if key:
            out[key] = val
    return out


def read(path=None):
    """{CVAT_*: gia tri} khong rong trong file; {} neu khong co file. KHONG dua vao os.environ (khong ro ri sang tien trinh con)."""
    try:
        with open(path or ENV_FILE, encoding="utf-8") as f:
            data = parse(f.read())
    except OSError:
        return {}
    return {k: data[k] for k in KEYS if data.get(k)}
