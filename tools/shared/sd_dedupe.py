# -*- coding: utf-8 -*-
"""SD 内容级去重（可选步骤；LLJ 首次用于把包体压回 25MB 以内）。

对 evig/ 下全部 sd*.png 按（尺寸, alpha 包围盒）分桶，同桶两两比较：
缩到 84×120 后，max 通道差 > 16 的像素比例 < 阈值（默认 3%）视为同一画面，
被合并的帧删除，映射写入 <merged_dir>/_sd_dedup.json（被删 stem -> 代表 stem）。
之后 merger.py 读该映射改写页表的 sd / sd0 字段（与 _cg_dedup.json 同机制）。

用法（项目根目录，需先有 tools.py 与 tools/config.py）：
  python tools/shared/sd_dedupe.py --evig <项目>/src/common/evig --out <作品>_work/out/剧本_合并 [--th 0.03]

注意：
  - 只能在该作品专用目录上跑；调参才会影响画质，默认阈值实测近乎逐像素相同（LLJ：172 张省 2.34MB）。
  - 删除后若要恢复，可从作品仓库的 new 分支重新拉取（或从 _asset_backup 重跑 cg_worker）。
"""
import argparse
import json
import os
import sys
from collections import defaultdict

import numpy as np
from PIL import Image


def dedupe(evig, th=0.03):
    fs = sorted(f for f in os.listdir(evig) if f.startswith("sd") and f.lower().endswith(".png"))
    ims = {}
    for f in fs:
        ims[f] = np.asarray(Image.open(os.path.join(evig, f)).convert("RGBA").resize((84, 120)),
                            dtype=np.int16)
    buckets = defaultdict(list)
    for f in fs:
        im = Image.open(os.path.join(evig, f))
        buckets[(im.size, im.split()[-1].getbbox())].append(f)

    merged = {}
    for group in buckets.values():
        if len(group) < 2:
            continue
        for i, a in enumerate(group):
            if a in merged:
                continue
            for c in group[i + 1:]:
                if c in merged:
                    continue
                frac = ((np.abs(ims[a] - ims[c]).max(axis=2)) > 16).mean()
                if frac < th:
                    merged[c] = a
    return fs, merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evig", required=True)
    ap.add_argument("--out", required=True, help="剧本_合并 目录（写 _sd_dedup.json）")
    ap.add_argument("--th", type=float, default=0.03)
    ap.add_argument("--dry", action="store_true", help="只报告不删文件")
    a = ap.parse_args()
    fs, merged = dedupe(a.evig, a.th)
    if not merged:
        print("SD 无内容重复")
        return
    def rep(f):
        seen = set()
        while f in merged and f not in seen:
            seen.add(f)
            f = merged[f]
        return f
    final = {c: rep(c) for c in merged}
    if not a.dry:
        for c in final:
            os.remove(os.path.join(a.evig, c))
    out = {os.path.splitext(c)[0]: os.path.splitext(rep_)[0] for c, rep_ in sorted(final.items())}
    os.makedirs(a.out, exist_ok=True)
    if not a.dry:
        json.dump(out, open(os.path.join(a.out, "_sd_dedup.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    print(f"SD 内容去重: 候选 {len(fs)}, {'将删' if a.dry else '删'} {len(final)} 张, 映射 {len(out)} 条")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
