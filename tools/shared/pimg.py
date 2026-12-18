# -*- coding: utf-8 -*-
"""Emote/FreeMote PSB "pimg" 解包与差分 CG 合成（千恋 / 天使 / LLJ 共用）。

用法：在作品根目录下放一个 `tools.py`（见 tools/tools.py.example），
它把本目录挂成包并导出 sprites / imgutil / pimg / cg；管线脚本里 `import tools`
后使用 `tools.cg` 等。

依赖外部程序（默认路径来自作者环境，可用环境变量覆盖）：
  PSB_DECOMPILE   FreeMote 的 PsbDecompile.exe
  GARBRO          GARbro.Console.exe

差分 CG 引用命名（实测三种）：
  ev101aa / ev101ba   千恋、天使：ev + 编号 + 组 + 变体
  ev105maa / ev153mac LLJ 5 字母：ev + 编号 + 字母 + 组 + 变体
  ev151_aa / ev204_aa 下划线：ev + 编号 + '_' + 组 + 变体
变体文件可能在 evimage/ 下，也可能在 evimage/pimg/ 下（LLJ 补丁版放子目录）；
本模块的 decode() 直接接收 pimg 完整路径，所以两种布局都支持。
"""
import os
import re
import json
import shutil
import subprocess
import tempfile
import collections

from . import imgutil

PSB = os.environ.get("PSB_DECOMPILE",
                     r"E:\文档\桌面\文件\杂项\KRKR解包工具\FreeMoteViewer\PsbDecompile.exe")
GARBRO = os.environ.get("GARBRO",
                        r"E:\文档\桌面\文件\杂项\KRKR解包工具\GARbro2\GARbro.Console.exe")
VAR_RE = re.compile(r"^(ev\d{3})_?([a-z])([a-z])$", re.I)
_CACHE = collections.OrderedDict()
_TMP_ROOT = os.path.join(tempfile.gettempdir(), "pimg_decode")


def parse_variant(cg_name):
    """'ev101ba' → ('ev101', 'B', 'A')；'ev105maa' → ('ev105m', 'M', 'A')；
    'ev151_aa' → ('ev151', 'A', 'A')；'ev310c' → None（单字母变体，由 cg_worker 兜底）。"""
    m = VAR_RE.match(cg_name)
    if m:
        return (m.group(1), m.group(2).upper(), m.group(3).upper())
    m = re.match(r"^(ev\d{3}[a-z])([a-z])([a-z])$", cg_name, re.I)
    if m:
        return (m.group(1), m.group(2).upper(), m.group(3).upper())
    m = re.match(r"^(ev\d{3}_)([a-z])([a-z])$", cg_name, re.I)
    if m:
        return (m.group(1), m.group(2).upper(), m.group(3).upper())
    return None


def pimg_files(ev_dir, base):
    """按 base（如 ev101 / ev105m）找所有分卷 pimg：base+a / base_a / base+b …。
    同时看 ev_dir 与 ev_dir/pimg。返回绝对路径列表（去重、按后缀顺序）。"""
    out = []
    for d in (ev_dir, os.path.join(ev_dir, "pimg")):
        for suf in ("a", "_a", "b", "_b", "c", "_c"):
            p = os.path.join(d, base + suf + ".pimg")
            if os.path.exists(p) and p not in out:
                out.append(p)
    return out


def decode(src_pimg, work_dir=None, max_cache=12):
    """在 work_dir（None 用 LRU 临时缓存）里对副本拆包，不碰原作目录。
    返回 (pdir, layers, W, H)。

    图层坐标表用 FreeMote `-raw` 解析出 <name>.json；图层图片用 GARbro 全量拆出
    <pdir>/<layer_id>.tlg（实际是 WebP，PIL 可直接读）。
    注意：GARbro 能保留“相等资源复用”的多个 layer_id，FreeMote -raw 按资源去重会丢文件，
    所以两者配合使用。
    """
    name = os.path.splitext(os.path.basename(src_pimg))[0]
    key = os.path.abspath(src_pimg)
    if work_dir is None:
        hit = _CACHE.get(key)
        if hit:
            _CACHE.move_to_end(key)
            return hit
        os.makedirs(_TMP_ROOT, exist_ok=True)
        work_dir = tempfile.mkdtemp(prefix="pimg_", dir=_TMP_ROOT)
    work_dir = os.path.abspath(work_dir)
    shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir, exist_ok=True)
    shutil.copy(src_pimg, os.path.join(work_dir, name + ".pimg"))
    r = subprocess.run([PSB, "-raw", name + ".pimg"], cwd=work_dir,
                       capture_output=True, timeout=600)
    jp = os.path.join(work_dir, name + ".json")
    if not os.path.exists(jp):
        raise RuntimeError(f"pimg 解析失败 {name}: "
                           f"{(r.stdout or b'')[-300:]}{(r.stderr or b'')[-300:]}")
    d = json.load(open(jp, encoding="utf-8"))
    pdir = os.path.join(work_dir, "_layers") + os.sep
    os.makedirs(pdir, exist_ok=True)
    g = subprocess.run([GARBRO, "x", "-y", "-o", pdir, os.path.join(work_dir, name + ".pimg")],
                       cwd=work_dir, capture_output=True, timeout=600)
    if not os.listdir(pdir):
        raise RuntimeError(f"pimg 拆图失败 {name}: "
                           f"{(g.stdout or b'')[-300:]}{(g.stderr or b'')[-300:]}")
    res = (pdir, (d.get("layers") or []), d.get("width", 1920), d.get("height", 1080))
    if work_dir.startswith(_TMP_ROOT):
        _CACHE[key] = res
        while len(_CACHE) > max_cache:
            _, old = _CACHE.popitem(last=False)
            shutil.rmtree(old[0].rstrip(os.sep), ignore_errors=True)
    return res


def read_layer(pdir, layer):
    p = os.path.join(pdir, f"{layer['layer_id']}.tlg")
    return p if os.path.exists(p) else None


def group_layers(layers, letter):
    """取差分组 letter（'B'）的全部图层，按 layer_id 升序（底→顶）。"""
    out = [l for l in layers
           if str(l.get("name") or "")[:1].upper() == letter.upper()]
    out.sort(key=lambda l: l["layer_id"])
    return out


def compose(Image, pdir, layers, W, H):
    """按顺序 alpha 叠加成整张画布（RGBA）。"""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for l in layers:
        if not l.get("visible", 1):
            continue
        p = read_layer(pdir, l)
        if not p:
            continue
        im = Image.open(p).convert("RGBA")
        if im.size != (W, H):
            tmp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            tmp.paste(im, (l.get("left", 0), l.get("top", 0)))
            im = tmp
        if l.get("opacity", 255) != 255:
            o = l["opacity"]
            im.putalpha(im.split()[3].point(lambda v: v * o // 255))
        canvas.alpha_composite(im)
    return canvas
