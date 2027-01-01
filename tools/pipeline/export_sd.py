# -*- coding: utf-8 -*-
"""SD 分层 → 实时合成（方案B）。

取代 precomp_sd.py 的 920 张整页预合成（40.3MB）：
  1) 每张唯一 SD 层 cover-fit 成 336×480 PNG（sd_l_<原层名>.png，如 sd_l_sd_a01_base_a.png），只存 161 张唯一源图；
  2) 改写剧本_合并/scriptDataN.txt：分层页 sd=… → sdl=[底层文件名, …, 顶层文件名]
     （按原作 zpos 排序：大 zpos=底 → 负 zpos=顶；无 zpos 的层当最底）；
     删除 sd0/sd_layers。
  3) 删除旧的 sd_pc_*.png 预合成图。

播放器（detail.ux）用 for 循环把每页 sdl 数组按顺序叠放（z-index 递增），
实现与原作品一致的层叠效果，无需预合成。
"""
import os
import sys
import json
import glob

from PIL import Image

try:
    from . import config as C
except ImportError:
    import config as C

sys.stdout.reconfigure(encoding="utf-8")

W, H = 336, 480


def layer_key(low):
    """层名 → 输出文件名 key（与源图索引一致：小写、去下划线）。"""
    return low.lower().replace("_", "")


def find_source(idx, name):
    """按 cg_worker 同一套取图规则找原图；失败返回 None。"""
    if not name:
        return None
    key = layer_key(name)
    src = idx.get(key)
    if not src and key.startswith("sd"):
        for cut in range(len(key) - 1, 5, -1):
            cand = [v for k2, v in idx.items() if k2.startswith(key[:cut])]
            if cand:
                src = sorted(cand, key=lambda x: os.path.basename(x).lower())[0]
                break
    k = key
    while not src and len(k) > 6:
        k = k[:-1]
        src = idx.get(k)
    return src


def build_source_idx(cfg):
    idx = {}
    for d, filt in ((os.path.join(cfg["ev_dir"], "SD"), lambda f: f.lower().endswith(".png")),
                    (cfg["ev_dir"], lambda f: f.lower().startswith("sd") and f.lower().endswith(".png"))):
        if os.path.isdir(d):
            for f in os.listdir(d):
                if filt(f):
                    idx.setdefault(f[:-4].lower().replace("_", ""), os.path.join(d, f))
    if cfg.get("sd_recursive_dir"):
        rd = os.path.join(cfg["ev_dir"], cfg["sd_recursive_dir"])
        if os.path.isdir(rd):
            for root, _dirs, fs in os.walk(rd):
                for f in fs:
                    if f.lower().endswith(".png"):
                        idx.setdefault(f[:-4].lower().replace("_", ""), os.path.join(root, f))
    return idx


def cover_fit(im):
    """16:9 SD 层 → 等比缩成 336×189，居中放进 336×480 透明画布（上下透明）。

    原作 SD 插图（1280×720）在 336×480 屏幕上等比显示为 336×189 横条，
    不是铺满整屏。多层按同一坐标等比缩小后叠放，比例与叠放位置保持原作一致。
    """
    SW, SH = 336, 189
    w0, h0 = im.size
    if w0 <= 0 or h0 <= 0:
        return Image.new("RGBA", (W, H), (0, 0, 0, 0))
    r = min(SW / w0, SH / h0)
    nw, nh = max(1, round(w0 * r)), max(1, round(h0 * r))
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    small = im.convert("RGBA") if im.mode != "RGBA" else im
    if (nw, nh) != (w0, h0):
        small = small.resize((nw, nh), Image.LANCZOS)
    canvas.alpha_composite(small, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def order_layers(layers):
    """按原作 zpos 排序：无 zpos 的层当最底兜底（按 name 稳定排序），有 zpos 的从大到小（底→顶）。"""
    with_z = [(v["zpos"], v) for v in layers if isinstance(v.get("zpos"), (int, float))]
    no_z = [v for v in layers if not isinstance(v.get("zpos"), (int, float))]
    no_z.sort(key=lambda v: str(v.get("name", "")))
    with_z.sort(key=lambda p: p[0], reverse=True)   # 大 zpos 在前（底→顶）
    return no_z + [v for _, v in with_z]


def main():
    cfg = C.CFG
    sidecar = os.path.join(C.MERGED, "_sd_layers.json")
    if not os.path.exists(sidecar):
        print("!! 缺少 _sd_layers.json，先跑 merger")
        return
    stack = json.load(open(sidecar, encoding="utf-8"))
    print(f"SD 分层页: {len(stack)}")

    idx = build_source_idx(cfg)
    print(f"SD 源图索引: {len(idx)} 条")

    evig = os.path.join(C.SRC_COMMON, "evig")
    C.ensure(evig)

    # 1) 收集唯一层，去重 cover-fit 输出
    unique = {}
    for page_s, layers in stack.items():
        for v in layers:
            low = v.get("low")
            if not low:
                continue
            key = layer_key(low)
            if key not in unique:
                unique[key] = low
    print(f"唯一 SD 层: {len(unique)}")

    written = skipped = 0
    name_by_key = {}
    for key, low in unique.items():
        src = find_source(idx, low)
        out_name = f"sd_l_{low}.png"
        name_by_key[key] = out_name
        if not src:
            print(f"  !! 找不到源图: {low}")
            skipped += 1
            continue
        im = Image.open(src).convert("RGBA")
        cf = cover_fit(im)
        cf = cf.quantize(colors=int(cfg.get("sd_quantize_cols", 255)), method=Image.FASTOCTREE)
        out = os.path.join(evig, out_name)
        cf.save(out, "PNG", optimize=True)
        written += 1
    print(f"唯一层输出: {written} 张，跳过: {skipped}")

    # 2) 改写 scriptDataN.txt：分层页 sd=… → sdl=[…]，删 sd0/sd_layers
    changed_pages = 0
    for fp in glob.glob(os.path.join(C.MERGED, "scriptData*.txt")):
        with open(fp, encoding="utf-8") as fp_:
            data = json.load(fp_)
        changed = False
        for page_s, page in sorted(data.items(), key=lambda kv: int(kv[0])):
            if page_s not in stack:
                continue
            ordered = [v for v in order_layers(stack[page_s]) if v.get("low")]
            if not ordered:
                continue
            # 每页的 sdl = 底层 → 顶层 的文件名列表
            sdl = [name_by_key[layer_key(v["low"])] for v in ordered]
            page["sdl"] = sdl
            page.pop("sd", None)
            page.pop("sd0", None)
            page.pop("sd_layers", None)
            changed = True
            changed_pages += 1
        if not changed:
            continue
        body = ("," + chr(10)).join(
            f'"{k}":' + json.dumps(data[k], ensure_ascii=False, separators=(",", ":"))
            for k in sorted(data, key=int))
        with open(fp, "w", encoding="utf-8", newline="\n") as fp_:
            fp_.write("{" + body + "}")
    print(f"页表改写: {changed_pages} 页")

    # 3) 删除旧的 sd_pc_*.png 预合成图
    removed = 0
    for fp in glob.glob(os.path.join(evig, "sd_pc_*.png")):
        os.remove(fp)
        removed += 1
    print(f"删除旧预合成图: {removed} 张")


if __name__ == "__main__":
    main()