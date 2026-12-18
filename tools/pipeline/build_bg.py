# -*- coding: utf-8 -*-
"""背景 → src/common/bg/*.jpg（336×480，与剧本里的 b 字段同名）。

剧本里 b 是原作 stage 文件名（不含扩展名，大小写随机），bgimage/ 里有唯一对应文件。
额外生成：画面_白 / 画面_黒 / 画面_黒_カットイン（纯色），以及页面 UI 底色（ui_bg）。
"""
import os
import sys
import json
from PIL import Image

import config as C
import tools

sys.stdout.reconfigure(encoding="utf-8")

TW, TH = 336, 480
Q = 43  # 在 main() 里被 config.CFG["bg_quality"] 覆盖（千恋 58 / 天使 43 / LLJ 30）


def main():
    cfg = C.CFG
    global Q
    Q = int(cfg.get("bg_quality", Q))
    out_dir = os.path.join(C.SRC_COMMON, "bg")
    C.ensure(out_dir)
    refs = json.load(open(os.path.join(C.HANDHELD, "_refs.json"), encoding="utf-8"))
    names = set(refs["bg"]) | {"画面_白", "画面_黒", "画面_黒_カットイン", cfg["ui_bg"]}

    src_map = {}
    for f in os.listdir(cfg["bg_dir"]):
        if f.lower().endswith((".png", ".jpg", ".jpeg")):
            key = os.path.splitext(f)[0].lower()
            src_map.setdefault(key, os.path.join(cfg["bg_dir"], f))

    def save_solid(name, color):
        Image.new("RGB", (TW, TH), color).save(os.path.join(out_dir, name + ".jpg"),
                                               "JPEG", quality=Q, optimize=True)

    ok = miss = 0
    missing = []
    for name in sorted(names):
        out = os.path.join(out_dir, name + ".jpg")
        low = name.lower()
        if low == "画面_白":
            save_solid(name, (255, 255, 255))
            continue
        if low in ("画面_黒", "画面_黒_カットイン"):
            save_solid(name, (0, 0, 0))
            continue
        if low == "ecall":
            # 章节页专用背景（旧移植工程自带的 Q 版拼图）
            sp = os.path.join(C.WORK, "assets", "ecall.jpg")
            if os.path.exists(sp):
                Image.open(sp).convert("RGB").save(out, "JPEG", quality=Q, optimize=True)
                ok += 1
                continue
        src = src_map.get(low)
        if not src and os.path.isdir(cfg.get("image_dir", "")):
            for f in os.listdir(cfg["image_dir"]):
                if os.path.splitext(f)[0].lower() == low and f.lower().endswith(
                        (".png", ".jpg", ".jpeg")):
                    src = os.path.join(cfg["image_dir"], f)
                    break
        if not src:
            miss += 1
            missing.append(name)
            save_solid(name, (0, 0, 0))
            continue
        im = Image.open(src).convert("RGBA")
        rgb = Image.new("RGB", im.size, (0, 0, 0))
        rgb.paste(im, mask=im.split()[3])
        tools.imgutil.fit_cover(rgb, TW, TH).save(out, "JPEG", quality=Q, optimize=True)
        ok += 1
    # 清掉不再引用的旧背景
    keep = {n + ".jpg" for n in names}
    for f in os.listdir(out_dir):
        if f not in keep:
            os.remove(os.path.join(out_dir, f))
    total = sum(os.path.getsize(os.path.join(out_dir, f)) for f in os.listdir(out_dir))
    print(f"背景: {ok} 张, 缺失 {miss}, {len(os.listdir(out_dir))} 文件, {total / 1024:.0f} KB")
    if missing:
        print("缺失:", missing[:20])


if __name__ == "__main__":
    main()
