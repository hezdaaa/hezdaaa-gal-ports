# -*- coding: utf-8 -*-
"""逐剧本页表 → 全局线性页表（500 页/块 scriptDataN.txt）。

- 剧本顺序 = config.ORDER（共通线 → 各路线 → 日谈）
- 每页 label → 全局页；选项目标/跳转目标在此解析成全局页
- 多立绘按说话人缩减为一个（手环一屏只放一个立绘）
- 输出：
    剧本_合并/scriptDataN.txt
    剧本_合并/_info.json（顺序、偏移、总页数）
    剧本_合并/_chapters.json（全局章节）
    剧本_合并/_routes.json（路线 → 文件/章节/后日谈）
"""
import os
import sys
import json
import glob

try:
    from . import config as C
except ImportError:
    import config as C

sys.stdout.reconfigure(encoding="utf-8")

CHUNK = 500

# 中文说话人 → 日文立绘名映射：由 config.CFG.get("speaker_map", {}) 注入（缺省空表）
SPEAKER_MAP = {}

SPEAKER_MAP_TSXX = {
    # 中文说话人 → 日文立绘名（天使）
    "卡库娅": "かぐ耶", "辉耶": "かぐ耶", "星河辉耶": "かぐ耶",
    "乃爱": "乃愛", "白雪乃爱": "乃愛",
    "天音": "天音", "来海": "来海",
    "风实花": "風実花", "風実花": "風実花",
    "奥莉叶": "オリエ", "欧莉叶": "オリエ", "奥莉叶？": "オリエ",
    "高楯奥莉叶？": "オリエ", "オリエ": "オリエ", "かぐ耶": "かぐ耶", "乃愛": "乃愛",
    "库拉比": "クラヴィ", "斯提": "シュティ", "斯莱": "スレイ",
    "维嘉": "ヴェガ", "维滋": "ヴィズ",
    "五岛": "五島", "木下": "木下", "白石": "白石", "月乃": "月乃",
    "由月": "由月", "三国": "三国", "魔王": "魔王", "迷子": "迷子",
}


def speaker_parts(s):
    if not s:
        return []
    s = s.strip("【】")
    import re
    s = re.sub(r"[（(].*?[）)]", "", s)
    return [x.strip() for x in re.split(r"[・&、,，/／]", s) if x.strip()]


def char_name_of(c):
    return c.split("?")[0] if c else ""


def reduce_chars(merged):
    last = None
    changed = 0
    for p in sorted(merged):
        v = merged[p]
        c = v.get("c")
        if not c:
            continue
        chars = c.split(";")
        if len(chars) == 1:
            last = char_name_of(chars[0])
            continue
        keep = None
        for sp in speaker_parts(v.get("s", "")):
            target = SPEAKER_MAP.get(sp)
            if not target:
                continue
            for ch in chars:
                if char_name_of(ch) == target:
                    keep = ch
                    break
            if keep:
                break
        if not keep:
            # 说话人对不上时的兜底（作品配置 reduce_chars_fallback）：
            #   "last"（天使/LLJ）：取“最近一次更新”的立绘（converter 已按更新顺序排序，最后一个）
            #   "last_speaker"（千恋）：沿用上一个说话人对应的立绘，否则第一个
            if last and C.CFG.get("reduce_chars_fallback", "last") == "last_speaker":
                keep = next((ch for ch in chars if char_name_of(ch) == last), None)
            if not keep:
                keep = chars[-1] if C.CFG.get("reduce_chars_fallback", "last") == "last" else chars[0]
        if keep != c:
            v["c"] = keep
            changed += 1
        last = char_name_of(keep)
    return changed


ROUTE_RE = __import__('re').compile(r"^\*com_part_(yos|mak|mur|len|koh|rok|sub)$")
ROUTE_ENTRY = {"yos": "100", "mak": "200", "mur": "301", "len": "414",
               "koh": "501", "rok": "504", "sub": "501"}


def run():
    cfg = C.CFG
    global SPEAKER_MAP
    if cfg.get("speaker_map") is not None:
        SPEAKER_MAP = cfg["speaker_map"]
    C.ensure(C.MERGED)
    order = json.load(open(os.path.join(C.HANDHELD, "_order.json"), encoding="utf-8"))
    scripts = {}
    maps = {}
    files = []
    for base in order:
        jp = os.path.join(C.HANDHELD, base + ".json")
        mp = os.path.join(C.HANDHELD, base + ".map.json")
        if not (os.path.exists(jp) and os.path.exists(mp)):
            print(f"!! 跳过（缺页表）: {base}")
            continue
        files.append(base)
        scripts[base] = json.load(open(jp, encoding="utf-8"))
        maps[base] = json.load(open(mp, encoding="utf-8"))

    offsets = {}
    gid = 1
    label_global = {}
    for f in files:
        offsets[f] = gid
        for lab, rel in maps[f]["labels"].items():
            label_global[(f, lab)] = gid + rel - 1
        gid += len(scripts[f])
    total = gid - 1
    label_any = {}
    label_file = {}
    for (fb, lab), page in label_global.items():
        label_any.setdefault(lab, page)
        label_file.setdefault(lab, fb)

    def resolve(base, target):
        """选项目标 → 全局页。与 brancher.Graph.find 同规则：路线路由标签 →
        路线首剧本；否则本剧本的标签 → 跳转自带的 storage → 之后的同名定义 → 最后的定义。"""
        if not target:
            return None
        m = ROUTE_RE.match(target)
        if m:
            pre = ROUTE_ENTRY[m.group(1)]
            for f0 in files:
                if C.prefix_of(f0) == pre and (f0, "*dummyselect1") not in label_global:
                    labs = [k for k in maps[f0]["labels"] if k.startswith("*dummyselect")]
                    if labs:
                        return label_global[(f0, labs[0])]
                    return None
                if C.prefix_of(f0) == pre:
                    return offsets[f0]
            return None
        labs = [target[1:]] if target.startswith("**") else []
        labs.append(target)
        if ":" in target:
            labs.append(target.split(":", 1)[0])
        for lab in labs:
            if (base, lab) in label_global:
                return follow_zero(base, lab)
            if lab in label_file:
                return follow_zero(label_file[lab], lab)
        return None

    def follow_zero(ff, lab, seen=None):
        """0 页场景没有自己的页；沿默认 nexts 走到第一个有页场景（文档 §7）。"""
        seen = seen or set()
        if (ff, lab) in seen:
            return None
        seen.add((ff, lab))
        sc = maps[ff]["scenes"].get(lab)
        if sc is None:
            return label_global.get((ff, lab))
        if sc["end"] >= sc["start"]:
            return label_global[(ff, lab)]
        nxts = [n for n in sc.get("nexts") or []
                if n.get("target") and not n.get("eval")]
        if not nxts:
            return None
        n = nxts[-1]
        storage = n.get("storage") or ""
        sb = storage[:-3] if storage.endswith(".ks") else storage
        nf = sb if sb in maps else ff
        return follow_zero(nf, n["target"], seen)

    dedup = {}
    dp = os.path.join(C.MERGED, "_cg_dedup.json")
    if os.path.exists(dp):
        dedup = json.load(open(dp, encoding="utf-8"))
        print(f"CG 去重映射: {len(dedup)} 条")
    # SD 内容级去重（2026-12-13）：内容几乎相同的帧 → 代表帧，页表引用跟着改
    sd_dedup = {}
    sp = os.path.join(C.MERGED, "_sd_dedup.json")
    if os.path.exists(sp):
        sd_dedup = json.load(open(sp, encoding="utf-8"))
        print(f"SD 去重映射: {len(sd_dedup)} 条")

    merged = {}
    prev = {"b": "", "c": "", "cg": "", "cgimg": "", "sd": "", "sd0": ""}
    unresolved = []
    for f in files:
        off = offsets[f]
        for rel_s, e in sorted(scripts[f].items(), key=lambda kv: int(kv[0])):
            g = off + int(rel_s) - 1
            e = dict(e)
            # 只有选项页继承上一页画面（文档 §3.7）；普通页的 cg/sd 为空就是“已清除”，
            # 不能再从上一页补回来，否则 CG/SD 会串到后续所有页面。
            if e.get("co"):
                for k in ("b", "c", "cg", "cgimg", "sd", "sd0"):
                    if not e.get(k):
                        e[k] = prev[k]
            if not e.get("b"):
                e["b"] = cfg["ui_bg"]
            if e.get("co"):
                for i in range(1, 6):
                    tgt = e.get(f"c{i}t", "")
                    if not tgt:
                        continue
                    page = resolve(f, tgt)
                    if page is None:
                        unresolved.append((f, g, tgt))
                        # 文档 §4.3：解析失败回退为选项页自身（绝不留 label / 跳到 +1）
                        e[f"c{i}t"] = g
                    else:
                        e[f"c{i}t"] = page
            if e.get("cg"):
                stem = e["cg"].lower().split(".")[0]
                stem = dedup.get(stem, stem)
                e["cg"] = stem + ".jpg"
            if e.get("sd"):
                stem = e["sd"].lower().split(".")[0]
                stem = sd_dedup.get(stem, stem)
                e["sd"] = stem + ".png"
            if e.get("sd0"):
                stem0 = e["sd0"].lower().split(".")[0]
                stem0 = sd_dedup.get(stem0, stem0)
                e["sd0"] = stem0 + ".png"
            merged[g] = {k: v for k, v in e.items() if v not in ("", None, False)}
            # 必须逐页同步（包括空值）：否则选项页会继承很久以前已清除的 CG/SD
            for k in ("b", "c", "cg", "cgimg", "sd", "sd0"):
                prev[k] = e.get(k) or ""

    changed = reduce_chars(merged)
    print(f"多立绘缩减改动: {changed} 页；选项目标未解析: {len(unresolved)}")
    for x in unresolved[:8]:
        print("  !!", x)

    chunks = {}
    for p, v in merged.items():
        chunks.setdefault((p - 1) // CHUNK + 1, {})[str(p)] = v
    # 每页一行：紧凑 JSON（体积不变），但避免单行几万字符导致手环 readText/JSON.parse 失败
    for c in sorted(chunks):
        pages = chunks[c]
        body = ("," + chr(10)).join(
            f'"{k}":' + json.dumps(pages[k], ensure_ascii=False, separators=(",", ":"))
            for k in sorted(pages, key=int))
        # newline="\n"：Windows 上不让 \n 变 \r\n（手环读 CRLF 版曾出现加载页面失败）
        with open(os.path.join(C.MERGED, f"scriptData{c}.txt"), "w", encoding="utf-8", newline="\n") as fp:
            fp.write("{" + body + "}")
    # 清掉旧的多余分块
    for old in glob.glob(os.path.join(C.MERGED, "scriptData*.txt")):
        n = int(old.rsplit("scriptData", 1)[1][:-4])
        if n not in chunks:
            os.remove(old)

    json.dump({"total_pages": total, "chunks": len(chunks), "files": files,
               "offsets": offsets},
              open(os.path.join(C.MERGED, "_info.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    all_ch = []
    for f in files:
        for ch in maps[f].get("chapters", []):
            all_ch.append({"file": f, "title": ch["title"],
                           "page": offsets[f] + ch["page"] - 1,
                           "date": ch.get("date", False)})
    json.dump(all_ch, open(os.path.join(C.MERGED, "_chapters.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    routes = []
    for r in cfg["routes"]:
        rf = [f for f in files if f in r["files"]]
        af = C.AFTERSTORIES.get(r["name"])
        af_file = next((f for f in files if f == af), None)
        routes.append({
            "name": r["name"], "files": rf,
            "chapters": [ch for ch in all_ch if ch["file"] in rf and not ch["date"]],
            "afterstory_file": af_file,
            "afterstory_page": offsets[af_file] if af_file else None,
        })
    main_files = [f for f in files if f in C.COMMON_FILES]
    json.dump({"routes": routes,
               "common": {"files": main_files,
                          "chapters": [ch for ch in all_ch
                                       if ch["file"] in main_files and not ch["date"]]}},
              open(os.path.join(C.MERGED, "_routes.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"输出 {len(chunks)} 个分块, 总页数 {total}")
    for r in routes:
        print(f"  {r['name']}: {len(r['files'])} 剧本, after={r['afterstory_page']}")


if __name__ == "__main__":
    run()
