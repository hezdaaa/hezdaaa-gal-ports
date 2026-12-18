# -*- coding: utf-8 -*-
"""图片通用处理：cover 裁切、竖屏转换、预乘安全缩放。"""
from PIL import Image

TW, TH = 336, 480


def fit_cover(im, tw=TW, th=TH, method=Image.LANCZOS):
    """等比放大到完全覆盖 tw×th，再居中裁切。"""
    iw, ih = im.size
    scale = max(tw / iw, th / ih)
    nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
    im = im.resize((nw, nh), method)
    x = (nw - tw) // 2
    y = (nh - th) // 2
    return im.crop((x, y, x + tw, y + th))


def fit_contain(im, tw=TW, th=TH, pad=(0, 0, 0, 0)):
    """等比缩放到完全放进 tw×th，居中贴到透明底。"""
    iw, ih = im.size
    scale = min(tw / iw, th / ih)
    nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
    im = im.resize((nw, nh), Image.LANCZOS)
    out = Image.new("RGBA", (tw, th), pad)
    out.alpha_composite(im, ((tw - nw) // 2, (th - nh) // 2))
    return out


def to_rgb(im, bg=(0, 0, 0)):
    if im.mode == "RGBA":
        base = Image.new("RGB", im.size, bg)
        base.paste(im, mask=im.split()[3])
        return base
    return im.convert("RGB")


def premult_resize(im, size):
    """RGBA 预乘后缩放，避免透明边缘出现黑边。"""
    import numpy as np
    arr = np.asarray(im).astype(np.float32)
    a = arr[..., 3:4] / 255.0
    rgb = arr[..., :3] * a
    pm = Image.fromarray(np.concatenate([rgb, arr[..., 3:4]], -1).astype(np.uint8))
    pm = pm.resize(size, Image.LANCZOS)
    arr2 = np.asarray(pm).astype(np.float32)
    a2 = np.where(arr2[..., 3:4] > 0, arr2[..., 3:4] / 255.0, 1.0)
    out = np.concatenate([np.clip(arr2[..., :3] / a2, 0, 255), arr2[..., 3:4]], -1)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def alpha_trim(im):
    """裁掉全透明边（保留原坐标信息时不要用）。"""
    bb = im.split()[3].getbbox() if im.mode == "RGBA" else None
    return im.crop(bb) if bb else im


def pngquant_file(path, quality="65-90", nofs=False):
    """用 pngquant 重压 PNG（保留 alpha）；失败时保留原文件。返回是否替换。"""
    import os
    import shutil
    import subprocess
    import tempfile
    exe = os.environ.get("PNGQUANT", r"C:\Program Files (x86)\pngquant\pngquant.exe")
    if not os.path.exists(exe):
        w = shutil.which("pngquant")
        if w:
            import re as _re
            m = _re.match(r"^/([a-zA-Z])/(.*)$", w)
            w = (m.group(1).upper() + ":/" + m.group(2)) if m else w
            if os.path.exists(w):
                exe = w
    if not os.path.exists(exe):
        return False
    tmp = path + ".q.png"      # 必须与目标同盘，os.replace 才能原子替换
    try:
        args = [exe, "--quality=" + quality, "--speed", "1", "--strip"]
        if nofs:
            args.append("--nofs")
        r = subprocess.run(args + ["--force", "--output", tmp, path],
                           capture_output=True, timeout=120)
        if r.returncode == 0 and os.path.getsize(tmp) > 0:
            old = os.path.getsize(path)
            if os.path.getsize(tmp) < old:
                os.replace(tmp, path)
                return True
    except Exception:
        pass
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return False
