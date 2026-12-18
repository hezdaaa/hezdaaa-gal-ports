# -*- coding: utf-8 -*-
"""柚子社（krkrFgiEditor 规则）立绘 → 手环实时拼装数据。

原作立绘 = <角色>.stand（姿势块列表）+ 每个块 <base>.txt（图层坐标表）
         + <base>_info.txt（dress 差分 / face 定义）。

手环模型（与 DR 一致）：
  char_data[角色][pose] = { body, bodies{dress:...}, faces{face:...}, face_map, scale }
  播放器 = 按 char_data 取身体 + 表情差分，按坐标叠加。

本文件只负责“解析 + 合成图片”，尺寸/缩放策略由调用方给定。
"""
import os
import re
import json
import collections

import numpy as np
from PIL import Image

# 画布尺寸行在规则 table 的第 2 行：left/top 为空，width/height 为画布大小
# 规则行：layer_type \t name \t left \t top \t width \t height \t type \t opacity \t visible \t layer_id \t group \t base \t images


class PathUtil:
    """原作目录里同名的 .png / .tlg 都能找到；文件名极多，建一次索引。"""

    def __init__(self, root):
        self.root = root
        self.index = {}
        for base, _dirs, files in os.walk(root):
            for f in files:
                self.index.setdefault(f, os.path.join(base, f))

    def get(self, name):
        return self.index.get(name)


def read_text(path):
    """原作 txt 多为 UTF-16LE（带 BOM），少量 shift_jis，统一读成 str。"""
    b = open(path, "rb").read()
    for enc in ("utf-16", "utf-8-sig", "cp932", "gbk"):
        try:
            t = b.decode(enc)
            if "\x00" not in t:
                return t
        except UnicodeDecodeError:
            continue
    return b.decode("cp932", "replace")


def parse_rule(path):
    """返回 (canvas_w, canvas_h, layers{layer_id: {...}}, rows)。"""
    lines = read_text(path).splitlines()
    rows = []
    canvas = (0, 0)
    for i, ln in enumerate(lines):
        if not ln.strip() or ln.startswith("#"):
            continue
        a = ln.split("\t")
        if i <= 2 and len(a) >= 6 and not a[2].strip() and a[4].strip().isdigit():
            canvas = (int(a[4]), int(a[5]))
            continue
        if len(a) >= 10:
            try:
                rows.append({
                    "layer_type": int(a[0]),
                    "name": a[1].strip(),
                    "left": int(a[2]), "top": int(a[3]),
                    "w": int(a[4]), "h": int(a[5]),
                    "type": int(a[6]), "opacity": int(a[7]),
                    "visible": int(a[8]), "layer_id": int(a[9]),
                    "group": a[10].strip() if len(a) > 10 else "",
                })
            except ValueError:
                continue
    layers = {r["layer_id"]: r for r in rows}
    return canvas[0], canvas[1], layers, rows


def parse_info(path):
    """返回 (face_map{face: [layer_name...]}, dress_map{dress: {diff: [name]}},
    group_rows{layer_type: [rows]})，group_rows 用于递归展开组图层。"""
    t = read_text(path).splitlines()
    face_map = collections.defaultdict(list)
    dress_map = collections.defaultdict(lambda: collections.defaultdict(list))
    for ln in t:
        p = ln.split("\t")
        if len(p) >= 4 and p[0] == "face" and p[2] == "base":
            face_map[p[1].strip()].append(p[3].strip())
        elif len(p) >= 5 and p[0] == "dress" and p[2] == "diff":
            dress_map[p[1].strip()][p[3].strip()].append(p[4].strip())
    return face_map, dress_map


def read_stand(path):
    """[(base, xoffset, yoffset)]，块顺序即 pose 1..N。逐行解析，避免 [ ] 嵌套歧义。"""
    lines = read_text(path).splitlines()
    blocks = []
    cur = None
    for ln in lines:
        t = ln.strip()
        if t.startswith("%["):
            cur = {"filename": None, "xoffset": 0, "yoffset": 0}
        elif cur is not None:
            m = re.match(r"filename\s*:\s*'([^']+)'", t)
            if m:
                cur["filename"] = m.group(1)
            m = re.match(r"(x|y)offset\s*:\s*(-?\d+)", t)
            if m:
                cur[m.group(1) + "offset"] = int(m.group(2))
            if t.startswith("]") and cur.get("filename"):
                blocks.append((cur["filename"], cur["xoffset"], cur["yoffset"]))
                cur = None
    return blocks


def norm_name(s):
    s = s.strip()
    s = re.sub(r"[\s　]+", "", s)
    s = re.sub(r"^[０-９0-9]+", "", s)
    return s


def find_layer(layers_by_name, name):
    """name → [layer_id]：精确 → 按“/”逐段匹配 → 去空格/去编号前缀 后匹配。"""
    if name in layers_by_name:
        return list(layers_by_name[name])
    # info.txt 把图层路径写成“组/层”；图层名里也可能带“/”（如 寂しい/悲しい），
    # 所以按“/”逐段从右往左匹配（先长后短），命中即止
    parts = [p for p in str(name).split("/") if p.strip()]
    for i in range(len(parts)):
        cand = "/".join(parts[i:])
        if cand in layers_by_name:
            return list(layers_by_name[cand])
        nc = norm_name(cand)
        hits = [lid for k, v in layers_by_name.items() if norm_name(k) == nc for lid in v]
        if hits:
            return sorted(set(hits))
    n = norm_name(name)
    return list(layers_by_name.get(n, []))


def build_name_index(layers):
    idx = collections.defaultdict(list)
    for lid, l in layers.items():
        idx[l["name"].strip()].append(lid)
        idx.setdefault(norm_name(l["name"]), []).append(lid)
    return {k: sorted(set(v)) for k, v in idx.items()}


# ---------------------------------------------------------------- 图像加载
def load_layer(path, reduced_ratio=1):
    """读图层 PNG → BGRA。reduced_ratio>1 时用整块缩略解码（IMG reduced），
    半透明像素极少（<2%），INTER_AREA 近似足够精确。"""
    import cv2
    b = np.fromfile(path, dtype=np.uint8)
    if reduced_ratio >= 8:
        im3 = cv2.imdecode(b, cv2.IMREAD_REDUCED_COLOR_8)
        if im3 is not None:
            a = None
            im = cv2.cvtColor(im3, cv2.COLOR_BGR2BGRA)
            return im
    im = cv2.imdecode(b, cv2.IMREAD_UNCHANGED)   # .png / .tlg 都能读
    if im is None:
        return None
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGRA)
    if im.shape[2] == 3:
        im = cv2.cvtColor(im, cv2.COLOR_BGR2BGRA)
    return im  # BGRA


def compose_bgra(items):
    """items: [(bgra, left, top)]，画布取包围盒，按加法顺序 alpha 叠加。返回 (bgra, left, top)。"""
    if not items:
        return None, 0, 0
    left = min(x[1] for x in items)
    top = min(x[2] for x in items)
    right = max(x[1] + x[0].shape[1] for x in items)
    bottom = max(x[2] + x[0].shape[0] for x in items)
    W, H = right - left, bottom - top
    if W <= 0 or H <= 0:
        return None, 0, 0
    canvas = np.zeros((H, W, 4), np.uint8)
    for im, l, t in items:
        x0, y0 = l - left, t - top
        h, w = im.shape[:2]
        roi = canvas[y0:y0 + h, x0:x0 + w]
        # 标准 over：out.rgb = src.rgb + dst.rgb*(1-src.a)；out.a = src.a + dst.a*(1-src.a)
        sa = im[..., 3:4].astype(np.float32) / 255.0
        da = roi[..., 3:4].astype(np.float32) / 255.0
        oa = sa + da * (1 - sa)
        with np.errstate(invalid="ignore", divide="ignore"):
            rgb = (im[..., :3].astype(np.float32) * sa + roi[..., :3].astype(np.float32) * da * (1 - sa))
            rgb = np.where(oa > 0, rgb / np.maximum(oa, 1e-6), 0)
        roi[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
        roi[..., 3:4] = np.clip(oa * 255, 0, 255).astype(np.uint8)
    return canvas, left, top


def bgra_to_rgba(arr):
    return np.ascontiguousarray(arr[..., [2, 1, 0, 3]])


def alpha_bbox(arr):
    a = arr[..., 3]
    ys, xs = np.where(a > 0)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
