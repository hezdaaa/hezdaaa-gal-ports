# -*- coding: utf-8 -*-
"""按合并数据生成 lct.ux / afterstory.ux（保留 DR 模板的样式与交互逻辑）。

- lct：共通线 + 6 条女主线，每章一个跳转入口，路线末尾接后日谈
- afterstory：六位女主的后日谈入口（页码来自 _routes.json）
"""
import os
import sys
import json
import re

import config as C

sys.stdout.reconfigure(encoding="utf-8")

ROUTE_ORDER = ["芳乃", "茉子", "丛雨", "蕾娜", "小春", "芦花"]
SPRITE_REF = {
    "芳乃": "芳乃?dress=私服&pose=1&face=01",
    "茉子": "茉子?dress=私服&pose=1&face=01",
    "丛雨": "ムラサメ?dress=私服&pose=1&face=01",
    "蕾娜": "レナ?dress=私服&pose=1&face=01",
    "小春": "小春?dress=私服&pose=1&face=01",
    "芦花": "芦花?dress=私服&pose=1&face=01",
}


def short_label(title):
    """‘chapter　3-2’ → ‘3-2’；其余标题原样。"""
    t = (title or "").replace("　", " ").strip()
    m = re.match(r"^chapter\s+(.*)$", t)
    return m.group(1) if m else t


def load_data():
    info = json.load(open(os.path.join(C.MERGED, "_info.json"), encoding="utf-8"))
    routes = json.load(open(os.path.join(C.MERGED, "_routes.json"), encoding="utf-8"))
    first_label = {}
    for f in info["files"]:
        m = json.load(open(os.path.join(C.HANDHELD, f + ".map.json"), encoding="utf-8"))
        labs = [(v["start"], k) for k, v in m["scenes"].items() if v["end"] >= v["start"]]
        if labs:
            first_label[f] = min(labs)[1]
    return info, routes, first_label


def chapter_lines(route, info, first_label):
    """路线章节：每个剧本取第一个有内容的场景作为入口。"""
    out = []
    for f in route["files"]:
        lab = first_label.get(f)
        if not lab:
            continue
        page = info["offsets"][f] + json.load(open(
            os.path.join(C.HANDHELD, f + ".map.json"), encoding="utf-8"))["labels"][lab] - 1
        title = f.split("・", 1)[-1] if "・" in f else f
        title = re.sub(r"ver[\d.]+$", "", title).strip()
        out.append({"line": page, "label": title + f"  「{C.prefix_of(f)}」"})
    return out


def gen_lct():
    info, routes, first_label = load_data()
    src_path = os.path.join(C.SRC, "pages", "lct", "lct.ux")
    tpl = open(os.path.join(C.REMAKE, "_archive_2026-11-28", "_templates", "lct.ux"),
               encoding="utf-8").read() if os.path.exists(
        os.path.join(C.REMAKE, "_archive_2026-11-28", "_templates", "lct.ux")) else None
    # 用 DR 模板作为骨架（样式与交互一致）
    base = open(os.path.join(C.REMAKE, "..", "DRACU-RIOT", "src", "pages", "lct", "lct.ux"),
                encoding="utf-8").read()
    base = base.replace("空_夕.jpg", C.CFG["ui_bg"] + ".jpg")
    common = routes["common"]["chapters"]
    common_ch = [{"line": ch["page"], "label": short_label(ch["title"])} for ch in common]
    by_name = {r["name"]: r for r in routes["routes"]}
    route_names = [n for n in ROUTE_ORDER if n in by_name]

    # --- template：共通线 + 各路线 ---
    tmpl = base[:base.index("<script>") if "<script>" in base else len(base)]
    tpl_lines = base.splitlines()
    head = []
    for ln in tpl_lines:
        head.append(ln)
        if ln.strip().startswith("<!-- 共通线"):
            break
    body = []
    body.append('            <div class="page1" if="{{page === 1}}">')
    body.append('                <div class="content1"><text class="mid1">共通线</text></div>')
    body.append('                <div for="{{commonChapters}}" tid="line" class="content" onclick="loadStart($item.line)">')
    body.append('                    <text class="mid">{{$item.label}}</text>')
    body.append('                <text class="mid2">↓</text>')
    body.append('                </div>')
    body.append('                <text class="mid">◆</text><text class="mid2"></text>')
    body.append('            </div>')
    for i, name in enumerate(route_names, 2):
        r = by_name[name]
        key = f"route{i}Chapters"
        body.append(f'\n            <!-- {name}线 -->')
        body.append(f'            <div class="page1" if="{{{{page === {i}}}}}">')
        body.append(f'                <div class="content1"><text class="mid1">{name}</text></div>')
        body.append(f'                <div for="{{{{{key}}}}}" tid="line" class="content" onclick="loadStart($item.line)">')
        body.append('                    <text class="mid">{{$item.label}}</text>')
        body.append('                <text class="mid2">↓</text>')
        body.append('                </div>')
        if r.get("afterstory_page"):
            body.append(f'                <text class="mid" onclick="loadStart({r["afterstory_page"]})">后日谈</text>')
        body.append('                <text class="mid">◆</text><text class="mid2"></text>')
        body.append('            </div>')
    # 找到 template 结束
    rest_start = base.index("</scroll>")
    tail = base[rest_start:]
    # --- script data ---
    data_js = ['    "commonChapters": [']
    data_js.append(",\n".join(f'      {{"line": {x["line"]}, "label": "{x["label"]}"}}' for x in common_ch))
    data_js.append("    ],")
    for i, name in enumerate(route_names, 2):
        chs = chapter_lines(by_name[name], info, first_label)
        data_js.append(f'    "route{i}Chapters": [')
        data_js.append(",\n".join(f'      {{"line": {x["line"]}, "label": "{x["label"]}"}}' for x in chs))
        data_js.append("    ],")
    data_block = "\n".join(data_js)
    # 用新 template 替换旧 template
    out = base[:base.index("<!-- 共通线") - len("            ")] + "\n".join(body) + "\n\n" + tail
    # 替换 data 里的章节数组段
    a = out.index('    "commonChapters": [')
    b = out.index('\n  },', a)
    out = out[:a] + data_block + out[b:]
    open(src_path, "w", encoding="utf-8").write(out)
    return len(common_ch), [(n, len(chapter_lines(by_name[n], info, first_label))) for n in route_names]


def gen_afterstory():
    info, routes, first_label = load_data()
    src = os.path.join(C.SRC, "pages", "afterstory", "afterstory.ux")
    s = open(src, encoding="utf-8").read()
    s = s.replace("空_夕.jpg", C.CFG["ui_bg"] + ".jpg")
    by_name = {r["name"]: r for r in routes["routes"]}
    heroes = []
    for i, n in enumerate([x for x in ROUTE_ORDER if x in by_name], 1):
        p = by_name[n]["afterstory_page"]
        if not p:
            continue
        heroes.append(f"            {i}: {{ name: '{n}', ref: '{SPRITE_REF[n]}', startPage: {p}, zoom: 58 }}")
    block = "        this.heroineData = {\n" + ",\n".join(heroes) + "\n        };"
    a = s.index("        this.heroineData = {")
    b = s.index("        };", a) + len("        };")
    s = s[:a] + block + s[b:]
    first = re.findall(r"startPage: (\d+)", block)[0]
    s = re.sub(r"currentStart: \d+", f"currentStart: {first}", s, count=1)
    s = re.sub(r"currentName: '[^']*'", f"currentName: '{ROUTE_ORDER[0]}'", s, count=1)
    open(src, "w", encoding="utf-8").write(s)
    return len(heroes)


def main():
    n_common, routes = gen_lct()
    n_after = gen_afterstory()
    print(f"lct: 共通 {n_common} 章, 路线 {routes}")
    print(f"afterstory: {n_after} 人")


if __name__ == "__main__":
    main()
