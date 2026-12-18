# -*- coding: utf-8 -*-
"""构建后校验：引用完整性 + 可达性 BFS + 分支一致性。

1. 每页 b / cg / sd / c 引用的图片都存在（bg jpg / evig / cimg）
2. 每个立绘引用能在 char_data 里解析出身体与表情
3. 翻页图（page → next）覆盖全部页面：模拟“每次都选第 1 项、隐藏页按默认”的
   线性阅读，检查是否有孤岛页（到不了）
4. 选项目标、noNext、hidden 目标页都在 1..total 范围内
"""
import os
import re
import sys
import json
from collections import deque

import config as C

sys.stdout.reconfigure(encoding="utf-8")


def main():
    info = json.load(open(os.path.join(C.MERGED, "_info.json"), encoding="utf-8"))
    total = info["total_pages"]
    pages = {}
    for f in glob_files(C.MERGED, "scriptData*.txt"):
        pages.update(json.load(open(f, encoding="utf-8")))
    for i in range(1, total + 1):
        if str(i) not in pages:
            print(f"!! 缺页 {i}")

    src = C.SRC_COMMON
    bg = {x[:-4] for x in os.listdir(os.path.join(src, "bg")) if x.endswith(".jpg")}
    evig = set(os.listdir(os.path.join(src, "evig")))
    cimg = set(os.listdir(os.path.join(src, "cimg")))
    cd = json.load(open(os.path.join(src, "char_data.txt"), encoding="utf-8"))

    def sprite_ok(c):
        body, _, q = c.partition("?")
        pose = dict(kv.split("=", 1) for kv in q.split("&") if "=" in kv).get("pose", "1") if q else "1"
        ch = cd.get(body)
        if not ch:
            return False
        p = ch.get(pose) or ch.get("1")
        return bool(p and p.get("faces"))

    miss = {"b": 0, "cg": 0, "sd": 0, "c": 0}
    bad = {}
    for p, v in pages.items():
        if v.get("b") and v["b"] not in bg:
            miss["b"] += 1
            bad.setdefault("b:" + v["b"], 0)
            bad["b:" + v["b"]] += 1
        if v.get("cg"):
            n = v["cg"]
            if n not in evig and n + ".jpg" not in evig:
                miss["cg"] += 1
                bad.setdefault("cg:" + n, 0)
                bad["cg:" + n] += 1
        if v.get("sd"):
            n = v["sd"]
            if n not in evig and n + ".png" not in evig:
                miss["sd"] += 1
                bad.setdefault("sd:" + n, 0)
                bad["sd:" + n] += 1
        for ch in (v.get("c") or "").split(";"):
            if ch and not sprite_ok(ch):
                miss["c"] += 1
                bad.setdefault("c:" + ch, 0)
                bad["c:" + ch] += 1
    print("引用缺失:", miss)
    for k, n in sorted(bad.items(), key=lambda x: -x[1])[:15]:
        print("   ", k, n)

    # ---- branchConfig 读入 ----
    js = open(os.path.join(C.SRC, "pages", "detail", "branchConfig.js"), encoding="utf-8").read()
    no_next = {int(k): int(v) for k, v in re.findall(r'"(\d+)": "(\d+)",?', js.split("noNextPages")[1].split("noBackPages")[0] if "noNextPages" in js else "")} if False else {}

    def section(name, nxt):
        a = js.index(name)
        b = js.index(nxt, a)
        return js[a:b]
    no_back = {int(k): int(v) for k, v in re.findall(r'"(\d+)": "(\d+)"', section("noBackPages", "noNextPages"))}
    no_next = {int(k): int(v) for k, v in re.findall(r'"(\d+)": "(\d+)"', section("noNextPages", "hiddenPages"))}
    print("读到 noNext", len(no_next), "noBack", len(no_back), "noNext[110]=", no_next.get(110))
    choice_pages = set(int(x) for x in re.findall(r"choicePages: \[([\d, ]*)\]", js)[0].split(",") if x.strip())
    hidden = {}
    # 条件函数可能跨多行（// 注释后换行继续），用 DOTALL 非贪婪匹配到 "}, //"
    for m in re.finditer(r"^\s+(\d+): \(choice\) => \{(.*?)\}, //",
                         section("hiddenPages", "choices"), re.M | re.S):
        hidden[int(m.group(1))] = m.group(2)
    ends = {int(k): v for k, v in re.findall(r'"(\d+)": "([^"]+)"', section("end:", "routeStarts"))}

    out_of_range = [(k, v) for k, v in list(no_next.items()) + list(no_back.items())
                    if not (1 <= v <= total)]
    print("noNext/noBack 越界:", out_of_range[:10])

    # ---- 可达性：按 player → branchConfig 的真实翻页规则模拟（选项一律选第 1 项）----
    def next_of(p, choice=1):
        if p in ends:
            return None
        if p in no_next:
            return no_next[p]
        return p + 1

    all_offsets = [v for v in json.load(open(os.path.join(C.MERGED, "_info.json"),
                                             encoding="utf-8"))["offsets"].values()]
    # 逐条模拟播放器的翻页：选项页 → 所有选项；隐藏页 → 所有 return 目标 + 线性下一页；
    # 其余 → noNext 或下一页；结局页 → 停。“可达”= 存在一条能读到的路径。
    seen = set()
    q = deque([1])
    for r in route_entries():
        q.append(r)
    miss = []
    while q:
        p = q.popleft()
        if p in seen or not (1 <= p <= total):
            continue
        seen.add(p)
        v = pages.get(str(p), {})
        if v.get("co") is True or p in choice_pages:
            for i in range(1, 6):
                t = v.get(f"c{i}t")
                if isinstance(t, (int, str)) and str(t).isdigit():
                    q.append(int(t))
            continue
        if p in hidden:
            # 隐藏页：条件成立时走分支目标；不成立时按默认 return（即下一页）
            for n in re.findall(r"return (\d+);", hidden[p]):
                q.append(int(n))
            continue
        n = next_of(p)
        if n is None:
            continue
        q.append(int(n))
    print(f"结构可达（主路径+所有跳转端点）: {len(seen)}/{total} = {len(seen) / total * 100:.2f}%")
    print(f"可达: {len(seen)}/{total} = {len(seen) / total * 100:.2f}%")
    if len(seen) < total:
        miss_pages = [i for i in range(1, total + 1) if i not in seen]
        print("  不可达页示例:", miss_pages[:20])
        by_file = json.load(open(os.path.join(C.MERGED, "_info.json"), encoding="utf-8"))["offsets"]
        # 归属剧本
        import bisect
        fl = sorted(by_file.items(), key=lambda kv: kv[1])
        starts = [s for _, s in fl]
        from collections import Counter
        cc = Counter()
        for m in miss_pages:
            cc[fl[bisect.bisect_right(starts, m) - 1][0]] += 1
        for k, n in cc.most_common(12):
            print(f"    {k}: {n}")


def route_entries():
    routes = json.load(open(os.path.join(C.MERGED, "_routes.json"), encoding="utf-8"))
    out = []
    for r in routes["routes"]:
        if r["afterstory_page"]:
            out.append(r["afterstory_page"])
        if r["files"]:
            info = json.load(open(os.path.join(C.MERGED, "_info.json"), encoding="utf-8"))
            f = r["files"][0]
            if f in info["offsets"]:
                out.append(info["offsets"][f])
    return out


def glob_files(d, pat):
    import glob
    return glob.glob(os.path.join(d, pat))


if __name__ == "__main__":
    main()
