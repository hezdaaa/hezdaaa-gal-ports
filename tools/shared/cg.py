# -*- coding: utf-8 -*-
"""pimg 差分 CG → 手环竖屏 336×480 JPG（千恋 / 天使 / LLJ 共用）。

图层命名是“组+变体”：Ba / Bb / Bc …，引用 ev101ba = 组 B、变体 a = 图层 Ba。
  - 同组里不透明覆盖率 ≥ 0.9 的层（如 Aa / Ca）是整图底图；
  - 同组没有就用字母序在它之前最近的整图（B→A，D→C），再没有就全局找整图；
  - 引用层本身就是整图 → 直接用；
  - 否则 = 底图 + 引用层 alpha_composite（变体图层之间互斥，绝不能把整组都叠上去）。
方向：横屏 CG（宽≥高）顺时针转 90° 后按高 480 缩放、左右裁到 336（cover）；
竖屏 CG（LLJ）不旋转，等比 contain 到 336×480，居中黑底。
"""
import os
import io

from PIL import Image

from . import pimg, imgutil

TW, TH = 336, 480


def _layer_rgba(pdir, l, W, H):
    """按画布坐标把单层贴到整张画布上（GARbro 拆出的图是图层自身的裁切）。"""
    p = pimg.read_layer(pdir, l)
    if not p:
        return None
    im = Image.open(p).convert("RGBA")
    if im.size != (W, H):
        tmp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        tmp.alpha_composite(im, (int(l.get("left", 0)), int(l.get("top", 0))))
        im = tmp
    op = int(l.get("opacity", 255))
    if op != 255:
        im.putalpha(im.split()[3].point(lambda v: v * op // 255))
    return im


def _nonblack(im):
    """缩略图上的非黑像素比例（0..1），用于挑底图。"""
    g = im.convert("L").resize((48, 27))
    px = g.tobytes()
    return sum(1 for v in px if v > 16) / max(1, len(px))


_BASE_CACHE = {}


def pick_base(pdir, layers, W, H, cache_key=None):
    """全屏层（面积 ≥ 画布 60%）里选非黑像素比例最高的底图。"""
    cands = [l for l in layers
             if l.get("visible", 1)
             and int(l.get("width", 0)) * int(l.get("height", 0)) >= 0.6 * W * H]
    if not cands:
        cands = [l for l in layers if l.get("visible", 1)] or layers
    if cache_key is not None and cache_key in _BASE_CACHE:
        return _BASE_CACHE[cache_key]
    best, best_score = None, -1.0
    for l in cands:
        im = _layer_rgba(pdir, l, W, H)
        if im is None:
            continue
        sc = _nonblack(im)
        if sc > best_score:
            best, best_score = l, sc
    if cache_key is not None:
        _BASE_CACHE[cache_key] = best
    return best


def _coverage(pdir, l, W, H):
    """该层的不透明覆盖率（0..1），用于判断“底图”还是“差分”。"""
    im = _layer_rgba(pdir, l, W, H)
    if im is None:
        return 0.0
    a = im.split()[3].resize((48, 27))
    px = a.tobytes()
    return sum(1 for v in px if v > 128) / max(1, len(px))


def _find_group_base(pdir, layers, W, H, group):
    """找整图底图（不透明覆盖率 >= 0.9）。

    - 同组 `Xa` 是不透明整图 → 用它（天使/千恋）；
    - 否则找字母序在它之前最近的 `Ya`；
    - 仍没有（LLJ：Ca 是底图，B 组是人物层）→ 全局找不透明整图。
    """
    def base_of(g):
        return next((l for l in layers
                     if str(l.get("name") or "").upper() == (g + "A").upper()), None)

    def opaque(l):
        return l is not None and _coverage(pdir, l, W, H) >= 0.9

    own = base_of(group)
    if opaque(own):
        return own
    cur = ord(group.upper())
    for c in range(cur - 1, ord("A") - 1, -1):
        b = base_of(chr(c))
        if opaque(b):
            return b
    # 全局：优先名字带 'a' 的整图，其次任意不透明层
    cands = [l for l in layers if opaque(l)]
    if not cands:
        return None
    named = [l for l in cands if str(l.get("name") or "").upper().endswith("A")]
    pool = named or cands
    return max(pool, key=lambda l: int(l.get("width", 0)) * int(l.get("height", 0)))


def compose_variant(pdir, layers, W, H, group, variant, cache_key=None):
    """组 group、变体 variant → 合成整张画布 RGBA。

    天使 pimg 的命名与千恋不同：Aa/Ca 是完整底图，Bb/Bh/Db 等是带透明洞的
    整幅差分。必须 base.alpha_composite(diff)，不能把差分单独当 CG 出图。
    """
    gl = [l for l in layers if str(l.get("name") or "")[:1].upper() == group.upper()]
    if not gl:
        return None
    ref = next((l for l in gl
                if str(l.get("name") or "").upper() == (group + variant).upper()), None)
    if ref is None:
        ref = next((l for l in gl
                    if str(l.get("name") or "").upper().endswith(variant.upper())), None)
    if ref is None:
        # 该组没有这个变体：退回组内底图/最优层
        base = _find_group_base(pdir, layers, W, H, group) or pick_base(
            pdir, gl, W, H, (cache_key, group) if cache_key else None)
        return _layer_rgba(pdir, base, W, H) if base is not None else None

    # 差分自身几乎不透明 → 它本身就是整图
    if _coverage(pdir, ref, W, H) >= 0.9:
        return _layer_rgba(pdir, ref, W, H)

    base = _find_group_base(pdir, layers, W, H, group)
    if base is None or base is ref:
        base = pick_base(pdir, gl, W, H, (cache_key, group) if cache_key else None)
    if base is None or base is ref:
        return _layer_rgba(pdir, ref, W, H)
    out = _layer_rgba(pdir, base, W, H)
    rim = _layer_rgba(pdir, ref, W, H)
    if out is None or rim is None:
        return out if out is not None else rim
    out.alpha_composite(rim)
    return out


def jpeg_bytes(imrgba, quality):
    """横屏 CG：顺时针 90° → 高 480 → 宽补黑到 336；
    竖屏 CG（LLJ）：不旋转，等比 contain 到 336×480，居中黑底。"""
    w, h = imrgba.size
    if h > w:
        r = min(TW / w, TH / h)
        nw, nh = max(1, int(round(w * r))), max(1, int(round(h * r)))
        im = imrgba.resize((nw, nh), Image.LANCZOS)
        canvas = Image.new("RGB", (TW, TH), (0, 0, 0))
        canvas.paste(im.convert("RGB"), ((TW - nw) // 2, (TH - nh) // 2), im.split()[3])
        out = io.BytesIO()
        canvas.save(out, "JPEG", quality=quality, optimize=True)
        return out.getvalue()
    im = imrgba.transpose(Image.ROTATE_270)      # 270° 逆时针 = 90° 顺时针
    w, h = im.size
    nh = TH
    nw = max(1, int(round(w * nh / h)))
    im = im.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGB", (TW, TH), (0, 0, 0))
    if nw <= TW:
        x = (TW - nw) // 2
        canvas.paste(im.convert("RGB"), (x, 0), im.split()[3])
    else:
        left = (nw - TW) // 2
        canvas.paste(im.convert("RGB").crop((left, 0, left + TW, TH)), (0, 0))
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def render_one(ev_dir, cg_name, work_dir, quality=32):
    """cg_name（如 ev101ba）→ JPEG bytes；无法渲染返回 (None, 原因)。"""
    pv = pimg.parse_variant(cg_name)
    if not pv:
        return None, "非差分命名"
    base, group, variant = pv
    # 同一 CG 可能拆成多个分卷：ev701a / ev701b，或 ev202a / ev202_a；
    # LLJ 的补丁版放在 ev_dir/pimg/ 子目录，pimg_files 两处都找。
    cands = pimg.pimg_files(ev_dir, base)
    if not cands:
        return None, f"缺 {base}a.pimg"
    last_err = None
    for p in cands:
        pdir, layers, W, H = pimg.decode(p, None)
        im = compose_variant(pdir, layers, W, H, group, variant, cache_key=p)
        if im is None:
            last_err = f"无差分组 {group}（{len(cands)} 个分卷）"
            continue
        return jpeg_bytes(im, quality), None
    return None, last_err


def identify(ev_dir, cg_name):
    """只检查文件是否存在，确认引用是否有效（组存在）。"""
    pv = pimg.parse_variant(cg_name)
    if not pv:
        return False
    base, _, _ = pv
    return bool(pimg.pimg_files(ev_dir, base))
