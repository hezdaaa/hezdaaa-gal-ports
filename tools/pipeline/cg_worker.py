# -*- coding: utf-8 -*-
"""生成全部 CG / 道具图 / SD 小人到 src/common/evig（通用基线，源自 LLJ cg_worker）。

压缩参数在 config.CFG（CFG.get 兜底）：
  cg_quality        CG JPEG 质量（千恋/天使 40/26 → LLJ 18）
  sd_quantize_cols  SD 调色板色数（LLJ 24；缺省 255）
  sd_pngquant       SD 再过一轮 pngquant 的质量档（LLJ "20-40"；None 关闭）
  sd_max_w          竖版 SD 预缩放宽度（LLJ 148×211；缺省不缩）
  ev_pimg_subdir    CG pimg 是否可能在 ev_dir/pimg（pimg.pimg_files 已两处都找）

- pimg 差分 CG：ev101aa → 组 A/B/C 叠加 → 竖屏 336×480 JPG（evig/）
- image/ 下的道具图：透明 PNG → 336×480 PNG（evig/），叠加在背景上
- SD 小人：evimage/SD/*.png → 336×480 P 模式 PNG（evig/）
可中断续跑：已存在的文件跳过。
"""
import os
import sys
import json
import time
import glob
import re

from PIL import Image

import config as C
import tools

sys.stdout.reconfigure(encoding="utf-8")
cg = tools.cg

Q_CG = 18  # 在 main() 里被 config.CFG["cg_quality"] 覆盖


def idx_key(p):
    return os.path.basename(p).lower()


def render_fallback(ev_dir, name, quality):
    """render_one 的兜底（天使特有命名）：
    - ev502_a 这类单层/非差分图：取该 pimg 里面积最大的可见层直接出图；
    - ev111ma 这类引用组在 pimg 中缺失：用同一 pimg 里同变体字母的组代替。
    """
    from tools import pimg as P
    pv = P.parse_variant(name)
    p = os.path.join(ev_dir, name + ".pimg")
    if not os.path.exists(p) and os.path.exists(os.path.join(ev_dir, "pimg", name + ".pimg")):
        p = os.path.join(ev_dir, "pimg", name + ".pimg")
    if os.path.exists(p):
        pdir, layers, W, H = P.decode(p, None)
        vis = [l for l in layers if l.get("visible", 1)]
        if vis:
            base = max(vis, key=lambda l: int(l.get("width", 0)) * int(l.get("height", 0)))
            im = tools.cg._layer_rgba(pdir, base, W, H)
            if im is not None:
                return tools.cg.jpeg_bytes(im, quality), "single"
    if not pv:
        # LLJ 还有 ev310c 这种“单字母变体”：pimg 为 ev310a，图层名就是 C
        m = re.match(r"^(ev\d{3})_?([a-z])$", name or "", re.I)
        if m:
            base, var = m.group(1).lower(), m.group(2).upper()
            for suf in ("a", "_a"):
                q = os.path.join(ev_dir, base + suf + ".pimg")
                if not os.path.exists(q):
                    continue
                pdir, layers, W, H = P.decode(q, None)
                ref = next((l for l in layers
                            if str(l.get("name") or "").upper() == var), None)
                if ref is None:
                    continue
                if tools.cg._coverage(pdir, ref, W, H) >= 0.9:
                    return tools.cg.jpeg_bytes(tools.cg._layer_rgba(pdir, ref, W, H), quality), "single-layer"
                base_l = tools.cg._find_group_base(pdir, layers, W, H, var)
                if base_l is None:
                    base_l = tools.cg.pick_base(pdir, layers, W, H)
                out = tools.cg._layer_rgba(pdir, base_l, W, H)
                rim = tools.cg._layer_rgba(pdir, ref, W, H)
                if out is not None and rim is not None:
                    out.alpha_composite(rim)
                    return tools.cg.jpeg_bytes(out, quality), "single+base"
        return None, "非差分命名"
    base_name, group, variant = pv
    cands = P.pimg_files(ev_dir, base_name)
    for q in cands:
        pdir, layers, W, H = P.decode(q, None)
        groups = {}
        for l in layers:
            n = str(l.get("name") or "")
            if len(n) >= 2:
                groups.setdefault(n[0].upper(), []).append(l)
        if not groups:
            continue
        pick = None
        for g, ls in groups.items():
            if any(str(x.get("name") or "").upper() == g + variant for x in ls):
                pick = g
        if pick is None:
            pick = sorted(groups)[-1]
        im = tools.cg.compose_variant(pdir, layers, W, H, pick, variant)
        if im is not None:
            return tools.cg.jpeg_bytes(im, quality), f"group {group}->{pick}"
    return None, "fallback 无效"


def main():
    cfg = C.CFG
    global Q_CG
    Q_CG = int(cfg.get("cg_quality", Q_CG))
    evig = os.path.join(C.SRC_COMMON, "evig")
    C.ensure(evig)
    refs = json.load(open(os.path.join(C.HANDHELD, "_refs.json"), encoding="utf-8"))
    work = os.path.join(cfg["ev_dir"], "..", "_cg_work")
    work = os.path.abspath(work)

    # ---------------- CG ----------------
    dedup_path = os.path.join(C.MERGED, "_cg_dedup.json")
    # 第一级差分去重（用户规则）：ev101ba/bb/bc → ev101b，只保留该组第一个变体渲染。
    CANON_RE = re.compile(r"^(ev\d{3})_?([a-z])([a-z])$", re.I)
    canon_map, first_ref = {}, {}
    for c in sorted(refs["cg"]):
        m = CANON_RE.match(c)
        canon = (m.group(1) + m.group(2)).lower() if m else c.lower()
        canon_map[c] = canon
        first_ref.setdefault(canon, c)
    names = sorted(first_ref)

    if os.environ.get("FORCE") == "1":
        for f in os.listdir(evig):
            if f.startswith("ev") and f.endswith(".jpg"):
                os.remove(os.path.join(evig, f))
    if os.environ.get("FORCE_SD") == "1":
        for f in os.listdir(evig):
            if f.lower().startswith("sd") and f.lower().endswith(".png"):
                os.remove(os.path.join(evig, f))
    ok = skip = fail = 0
    fails = []
    t0 = time.time()
    for i, name in enumerate(names, 1):
        out = os.path.join(evig, name + ".jpg")
        if os.path.exists(out) and os.path.getsize(out) > 2000:
            skip += 1
            continue
        try:
            data, err = cg.render_one(cfg["ev_dir"], first_ref[name], work, Q_CG)
        except Exception as ex:   # 单张坏文件不中断整批
            data, err = None, f"exception {ex}"
        if not data:
            try:
                data, err2 = render_fallback(cfg["ev_dir"], first_ref[name], Q_CG)
                if data:
                    err = f"fallback {err2} (原: {err})"
            except Exception as ex:
                err = f"{err}; fallback exception {ex}"
        if data:
            open(out, "wb").write(data)
            ok += 1
        else:
            fail += 1
            fails.append((name + "<-" + first_ref[name], err))
        if i % 50 == 0:
            print(f"CG {i}/{len(names)}  ok={ok} skip={skip} fail={fail}  "
                  f"{time.time() - t0:.0f}s", flush=True)
    print(f"CG 完成: 新生成 {ok}, 跳过 {skip}, 失败 {fail}（第一级差分 {len(names)} 组）", flush=True)
    for n, e in fails[:30]:
        print("  !!", n, e, flush=True)

    # 清掉不在第一级集合里的旧变体图
    for f in os.listdir(evig):
        if f.startswith("ev") and f.endswith(".jpg") and f[:-4] not in first_ref:
            os.remove(os.path.join(evig, f))

    json.dump(canon_map, open(dedup_path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    print(f"CG 引用映射: {len(canon_map)} → {len(names)}（写 _cg_dedup.json）", flush=True)
    # 合并页表里的 cg 引用同步改写（merger 重跑时也会读这张表）
    n_fix = 0
    for fp in glob.glob(os.path.join(C.MERGED, "scriptData*.txt")):
        pages = json.load(open(fp, encoding="utf-8"))
        changed = False
        for v in pages.values():
            c = v.get("cg")
            if not c:
                continue
            stem = c.lower().split(".")[0]
            canon = canon_map.get(stem, stem)
            if canon + ".jpg" != c:
                v["cg"] = canon + ".jpg"
                changed = True
                n_fix += 1
        if changed:
            body = ("," + chr(10)).join(
                f'"{k}":' + json.dumps(pages[k], ensure_ascii=False, separators=(",", ":"))
                for k in sorted(pages, key=int))
            with open(fp, "w", encoding="utf-8") as fo:
                fo.write("{" + body + "}")
    print(f"页表 cg 引用改写: {n_fix}", flush=True)

    # ---------------- 道具图（image/） ----------------
    ok2 = 0
    for name in sorted(refs["image_cg"]):
        src = os.path.join(cfg["image_dir"], name + ".png")
        if not os.path.exists(src):
            cands = [f for f in os.listdir(cfg["image_dir"])
                     if os.path.splitext(f)[0].lower() == name.lower()]
            if not cands:
                print("  !! 缺道具图", name, flush=True)
                continue
            src = os.path.join(cfg["image_dir"], cands[0])
        im = Image.open(src).convert("RGBA")
        if im.size[0] < im.size[1] * 0.9:
            # 竖长的道具条：等比放进屏幕
            im = tools.imgutil.fit_contain(im, pad=(0, 0, 0, 0))
        else:
            im = tools.imgutil.fit_contain(im, pad=(0, 0, 0, 0))
        im.save(os.path.join(evig, name + ".png"), optimize=True)
        ok2 += 1
    print(f"道具图: {ok2}", flush=True)

    # ---------------- SD 小人 ----------------
    # SD 素材位置：evimage/SD/*.png（LLJ、千恋）与 evimage/sd*.png（天使）两处都收录
    idx = {}
    for d, filt in ((os.path.join(cfg["ev_dir"], "SD"), lambda f: f.lower().endswith(".png")),
                    (cfg["ev_dir"], lambda f: f.lower().startswith("sd") and f.lower().endswith(".png"))):
        if os.path.isdir(d):
            for f in os.listdir(d):
                if filt(f):
                    idx.setdefault(f[:-4].lower().replace("_", ""), os.path.join(d, f))
    ok3 = fail3 = 0
    for name in sorted(refs["sd"]):
        key = name.lower().replace("_", "")
        # 剧本里有 sd006bb2 这类带差分后缀的引用：先全名，再逐级去掉尾部编号/变体字母
        src = idx.get(key)
        if not src and key.startswith("sd"):
            # 原文可能引用不存在的差分（如 sd008bc，实际只有 ba/bb）：退到同编号最后一帧
            for cut in range(len(key) - 1, 5, -1):
                cand = [v for k2, v in idx.items() if k2.startswith(key[:cut])]
                if cand:
                    src = sorted(cand, key=lambda x: idx_key(x))[0]
                    break
        k = key
        while not src and len(k) > 6:
            k = k[:-1]           # 去掉末尾字符（变体字母/编号）继续找
            src = idx.get(k)
        if not src:
            fail3 += 1
            continue
        im = Image.open(src).convert("RGBA")
        w0, h0 = im.size
        if w0 / h0 > 1.2:
            # 横版 SD 插画（如 LLJ 的 1125×675）：等比 contain 到 336×480，居中透明底
            r = min(336 / w0, 480 / h0)
            nw, nh = max(1, round(w0 * r)), max(1, round(h0 * r))
            canvas = Image.new("RGBA", (336, 480), (0, 0, 0, 0))
            canvas.alpha_composite(im.resize((nw, nh), Image.LANCZOS),
                                   ((336 - nw) // 2, (480 - nh) // 2))
            canvas.quantize(colors=int(cfg.get("sd_quantize_cols", 255)), method=Image.FASTOCTREE).save(
                os.path.join(evig, name + ".png"), "PNG", optimize=True)
            ok3 += 1
            continue
        # 文档 §6.2：以图像中心构造 7:10 画布 → 水平居中、垂直居中 → 上移 15px → 缩到 336×480
        if w0 / h0 > 0.7:
            Wmid, Hmid = w0, int(round(w0 / 0.7))
        else:
            Wmid, Hmid = int(round(h0 * 0.7)), h0
        mid = Image.new("RGBA", (Wmid, Hmid), (0, 0, 0, 0))
        mid.alpha_composite(im, ((Wmid - w0) // 2, (Hmid - h0) // 2))
        mid = mid.resize((336, 480), Image.LANCZOS)
        canvas = Image.new("RGBA", (336, 480), (0, 0, 0, 0))
        canvas.alpha_composite(mid, (0, -15))     # 上移 15px，避免脚部贴底
        if cfg.get("sd_max_w"):                    # LLJ 包体：预缩到 148×211，播放器仍按 336×480 拉伸
            canvas = canvas.resize((int(cfg["sd_max_w"]), int(round(cfg["sd_max_w"] * 480 / 336))),
                                   Image.LANCZOS)
        # P 模式压缩（透明 + 256 色）
        q = canvas.quantize(colors=int(cfg.get("sd_quantize_cols", 255)), method=Image.FASTOCTREE)
        q.save(os.path.join(evig, name + ".png"), "PNG", optimize=True)
        ok3 += 1
    # 原文引用但游戏包里根本没有的差分：用同编号下最接近的一帧补齐，保证画面不空
    missing_sd = []
    for name in sorted(refs["sd"]):
        if os.path.exists(os.path.join(evig, name + ".png")):
            continue
        key = name.lower().replace("_", "")
        cand = sorted((v for k2, v in idx.items() if k2.startswith(key[:5])), key=idx_key)
        if cand:
            src = cand[min(len(cand) - 1, max(0, int(key[5:7], 16) if False else 0))]
            for c in cand:
                if c.lower().endswith(os.path.basename(src).lower()):
                    pass
            # 取与请求字符最接近的一帧（按字母序位置）
            req = key[5:7]
            c = min(cand, key=lambda v: abs(sum(map(ord, os.path.basename(v).lower()[5:7])) - sum(map(ord, req))))
            im = Image.open(c).convert("RGBA")
            w0, h0 = im.size
            if w0 / h0 > 0.7:
                Wmid, Hmid = w0, int(round(w0 / 0.7))
            else:
                Wmid, Hmid = int(round(h0 * 0.7)), h0
            mid = Image.new("RGBA", (Wmid, Hmid), (0, 0, 0, 0))
            mid.alpha_composite(im, ((Wmid - w0) // 2, (Hmid - h0) // 2))
            mid = mid.resize((336, 480), Image.LANCZOS)
            canvas = Image.new("RGBA", (336, 480), (0, 0, 0, 0))
            canvas.alpha_composite(mid, (0, -15))
            if cfg.get("sd_max_w"):
                canvas = canvas.resize((int(cfg["sd_max_w"]), int(round(cfg["sd_max_w"] * 480 / 336))),
                                       Image.LANCZOS)
            canvas.quantize(colors=int(cfg.get("sd_quantize_cols", 255)), method=Image.FASTOCTREE).save(
                os.path.join(evig, name + ".png"), "PNG", optimize=True)
            missing_sd.append((name, os.path.basename(c)))
    if missing_sd:
        print("SD 补帧:", missing_sd, flush=True)
    # SD 再用 pngquant 压一轮（alpha 保留，窄档以减小包体）
    n_q = 0
    for f in os.listdir(evig):
        if f.lower().startswith("sd") and f.lower().endswith(".png"):
            path = os.path.join(evig, f)
            try:
                im = Image.open(path).convert("RGBA")
                q = im.quantize(colors=int(cfg.get("sd_quantize_cols", 255)), method=Image.FASTOCTREE)
                tmp = path + ".q.png"
                q.save(tmp, "PNG", optimize=True)
                if os.path.getsize(tmp) < os.path.getsize(path):
                    os.replace(tmp, path)
                    n_q += 1
                elif os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass
            if cfg.get("sd_pngquant") and tools.imgutil.pngquant_file(path, cfg["sd_pngquant"]):
                n_q += 1
    print(f"SD: {ok3}, 缺 {fail3}, pngquant {n_q}", flush=True)

    total = sum(os.path.getsize(os.path.join(evig, f)) for f in os.listdir(evig))
    print(f"evig 共 {len(os.listdir(evig))} 个文件, {total / 1024 / 1024:.1f} MB", flush=True)
    if fails:
        json.dump(fails, open(os.path.join(C.MERGED, "_cg_fail.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
