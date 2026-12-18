# -*- coding: utf-8 -*-
"""把管线产物同步进快应用工程 src/：
- 剧本_合并/scriptData*.txt → src/common/script/
- 生成 CG 鉴赏 cg_groups.txt 与立绘鉴赏 gallery_characters.txt（紧凑数组）
- 生成 backgrounds.txt（立绘鉴赏背景列表）
- 写入 lct/more 需要的章节/路线数据（页面在运行时读取）
"""
import os
import sys
import json
import glob
import shutil

import config as C

sys.stdout.reconfigure(encoding="utf-8")


def sync_script():
    dst = os.path.join(C.SRC_COMMON, "script")
    shutil.rmtree(dst, ignore_errors=True)
    C.ensure(dst)
    n = 0
    for f in sorted(glob.glob(os.path.join(C.MERGED, "scriptData*.txt"))):
        shutil.copy(f, dst)
        n += 1
    return n




def strip_script_flash():
    """剧本不再输出闪光弹 f；同步后清掉旧合并数据里可能残留的 f。"""
    dst = os.path.join(C.SRC_COMMON, "script")
    n = 0
    for f in glob.glob(os.path.join(dst, "scriptData*.txt")):
        data = json.load(open(f, encoding="utf-8"))
        changed = False
        for v in data.values():
            if v.get("f") is not None:
                v.pop("f", None)
                changed = True
                n += 1
        if changed:
            with open(f, "w", encoding="utf-8", newline="") as fh:
                fh.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    return n


def _load_dedup():
    p = os.path.join(C.MERGED, "_cg_dedup.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def write_gallery():
    """生成 CG 分组（CG 组 + SD 组）与立绘鉴赏紧凑数据（cg_groups.txt / gallery_characters.txt）。"""
    import re
    cd = json.load(open(os.path.join(C.SRC_COMMON, "char_data.txt"), encoding="utf-8"))
    chars = []
    for char, poses in cd.items():
        bodies, faces = [], []
        for pose in sorted(poses, key=int):
            p = poses[pose]
            # "dress|pose" 同一套 dress 只保留第一张
            for dress, b in p.get("bodies", {}).items():
                if any(x["pose"] == pose and x["dress"] == dress for x in bodies):
                    continue
                bodies.append({"pose": pose, "dress": dress, "img": b["img"],
                               "left": b["left"], "top": b["top"], "w": b["w"], "h": b["h"]})
            for fid, f in p.get("faces", {}).items():
                faces.append({"pose": pose, "id": fid, "scale": p.get("scale", 0.35), "img": f["img"],
                              "left": f["left"], "top": f["top"], "w": f["w"], "h": f["h"]})
        first_pose = poses.get("1") or poses[sorted(poses, key=int)[0]]
        chars.append({"name": char, "scale": first_pose.get("scale", 0.35),
                      "bodies": bodies, "faces": faces})

    # CG 分组：ev101aa → 组 "ev101"，变体 "aa"（第一级差分；第二级已由 cg_worker 合并）
    # LLJ 还有 5 字母 ev105maa / 下划线 ev151_aa / 单字母 ev310c
    refs = json.load(open(os.path.join(C.HANDHELD, "_refs.json"), encoding="utf-8"))
    dedup = _load_dedup()
    groups = {}
    for c in refs["cg"]:
        c = dedup.get(c, c)
        m = re.match(r"^(ev\d{3}[a-z]?)([a-z])([a-z])$", c, re.I)
        if m:
            gname, var = m.group(1).lower(), (m.group(2) + m.group(3)).lower()
        else:
            m = re.match(r"^(ev\d{3})_?([a-z])([a-z])$", c, re.I)
            if m:
                gname, var = m.group(1).lower(), (m.group(2) + m.group(3)).lower()
            else:
                m = re.match(r"^(ev\d{3})_?([a-z])$", c, re.I)
                if not m:
                    continue
                gname, var = m.group(1).lower(), m.group(2).lower()
        g = groups.setdefault(gname, {"name": gname, "_files": [], "_vars": []})
        if c.lower() + ".jpg" not in g["_files"]:
            g["_files"].append(c.lower() + ".jpg")
        if var not in g["_vars"]:
            g["_vars"].append(var)
    for g in groups.values():
        g["files"] = sorted(g.pop("_files"))
        g["variants"] = sorted(g.pop("_vars"))

    # SD 鉴赏：接在 CG 组之后。按差分逻辑分组：sd101ab → 组 sd101a，变体 b；
    # 文件内部不做第二级合并，组内所有变体都保留。
    evig = os.path.join(C.SRC_COMMON, "evig")
    sd_map = {}
    if os.path.isdir(evig):
        for f in sorted(os.listdir(evig)):
            if not (f.lower().startswith("sd") and f.lower().endswith(".png")):
                continue
            stem = f[:-4]
            m = re.match(r"^(sd\d+[a-z])([a-z]\d*)$", stem, re.I)
            if m:
                gname, var = m.group(1), m.group(2)
            else:
                gname, var = stem, "1"
            g = sd_map.setdefault(gname, {"name": gname, "files": [], "variants": []})
            g["files"].append(f)
            g["variants"].append(var)
    sd_groups = [sd_map[k] for k in sorted(sd_map)]

    cg_groups = [groups[k] for k in sorted(groups)] + sd_groups
    compact_chars = []
    for c in chars:
        cc = {"n": c["name"]}
        if "scale" in c:
            cc["s"] = c["scale"]
        cc["b"] = [[b.get("pose", "1"), b.get("dress", ""), b["img"],
                    b["left"], b["top"], b["w"], b["h"]] for b in c["bodies"]]
        cc["f"] = [[f.get("pose", "1"), f.get("id", ""), f["img"],
                    f["left"], f["top"], f["w"], f["h"]] for f in c["faces"]]
        compact_chars.append(cc)
    json.dump(cg_groups, open(os.path.join(C.SRC_COMMON, "cg_groups.txt"), "w",
                              encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    json.dump(compact_chars, open(os.path.join(C.SRC_COMMON, "gallery_characters.txt"), "w",
                                  encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return len(cg_groups), len(compact_chars)


def write_image_config():
    """lhview 只需要背景列表；CG/SD/立绘列表运行期没有消费者，不再生成。"""
    refs = json.load(open(os.path.join(C.HANDHELD, "_refs.json"), encoding="utf-8"))
    bgs = [f"/common/bg/{b}.jpg" for b in sorted(refs["bg"])
           if os.path.exists(os.path.join(C.SRC_COMMON, "bg", b + ".jpg"))]
    json.dump(bgs, open(os.path.join(C.SRC_COMMON, "backgrounds.txt"), "w",
                        encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return len(bgs)


def write_nav_data():
    """lct / more 页读取的章节与路线数据。"""
    routes = json.load(open(os.path.join(C.MERGED, "_routes.json"), encoding="utf-8"))
    out = {"routes": [], "common": routes["common"]}
    for r in routes["routes"]:
        out["routes"].append({
            "name": r["name"],
            "chapters": [{"label": ch["title"], "page": ch["page"]} for ch in r["chapters"]],
            "afterstory": r["afterstory_page"],
        })
    json.dump(out, open(os.path.join(C.SRC_COMMON, "nav_data.json"), "w", encoding="utf-8", newline="\n"),
              ensure_ascii=False, indent=1)
    return out


def ensure_title_bgs():
    """index 页会轮播 title_bg0..8；千恋只有一张标题图时复制出其余几张（保持画面不空）。"""
    base = os.path.join(C.SRC_COMMON, "title_bg.jpg")
    if not os.path.exists(base):
        return 0
    n = 0
    for i in range(9):
        p = os.path.join(C.SRC_COMMON, f"title_bg{i}.jpg")
        if not os.path.exists(p):
            shutil.copy(base, p)
            n += 1
    return n


def main():
    print(f"title_bg 补齐: {ensure_title_bgs()}")
    n = sync_script()
    g = write_gallery()
    nb = write_image_config()
    # 运行期不再读取旧文件；若目录里还残留，顺手删掉，避免被打进包
    for old in ("gallery_rules.txt", "image-config.txt"):
        p = os.path.join(C.SRC_COMMON, old)
        if os.path.exists(p):
            os.remove(p)
    nav = write_nav_data()
    print(f"script 分块: {n}")
    print(f"gallery: CG 组 {g[0]}, 角色 {g[1]}")
    print(f"backgrounds: {nb}")
    print(f"nav: 共通 {len(nav['common']['chapters'])} 章, " +
          ", ".join(f"{r['name']}{len(r['chapters'])}" for r in nav["routes"]))


if __name__ == "__main__":
    main()
