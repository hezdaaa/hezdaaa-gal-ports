# -*- coding: utf-8 -*-
"""cimg 字节级去重（通用，命令行指定项目 src/common）。

用法：python tools/shared/dedupe_cimg.py <项目根目录>

cimg 里 md5 完全相同的文件（同一张图被多个 dress/pose 名引用）只保留
字典序第一个文件，其余删除，并把 char_data.txt 里的 img 名改指向保留文件。
gallery_characters.txt / cg_groups.txt 由 sync_src 从 char_data 重新生成，
不直接改。scriptData 页表不引用 cimg，无需动。
"""
import hashlib
import json
import os
import sys

def main(root):
    CIMG = os.path.join(root, "src", "common", "cimg")
    CHAR_DATA = os.path.join(root, "src", "common", "char_data.txt")
    groups = {}
    for f in os.listdir(CIMG):
        p = os.path.join(CIMG, f)
        h = hashlib.md5(open(p, "rb").read()).hexdigest()
        groups.setdefault(h, []).append(f)

    rename = {}   # 删除文件名 -> 保留文件名
    for h, fs in groups.items():
        if len(fs) < 2:
            continue
        keep = sorted(fs)[0]
        for f in fs:
            if f != keep:
                rename[f] = keep
    if not rename:
        print("cimg 无重复")
        return
    for f in rename:
        os.remove(os.path.join(CIMG, f))

    data = json.load(open(CHAR_DATA, encoding="utf-8"))
    n = 0
    for char in data.values():
        for pose in char.values():
            for d, b in (pose.get("bodies") or {}).items():
                if b.get("img") in rename:
                    b["img"] = rename[b["img"]]
                    n += 1
            for fc, fi in (pose.get("faces") or {}).items():
                if fi.get("img") in rename:
                    fi["img"] = rename[fi["img"]]
                    n += 1
    with open(CHAR_DATA, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"cimg 去重: 删 {len(rename)} 文件, 改引用 {n} 处 -> {list(rename.values())[:4]}...")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        print("用法: python dedupe_cimg.py <项目根目录>"); raise SystemExit(1)
    main(sys.argv[1])
