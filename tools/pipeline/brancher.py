# -*- coding: utf-8 -*-
"""游戏流程直接取自原作场景图，不做启发式补丁。

做法：
  1. 把每个剧本的场景列表当作原作真实的跳转图：
     - 场景有内容：最后一个页面 = 场景尾页，翻页时查 nexts
     - 场景无内容（0 页跳转场景）：不产生页面，进入时立即按 nexts 继续
  2. 每个落点解析成“真正会停下来的页面”（follow 穿过 0 页场景），得到：
       tail[尾页]  = 跳转目标页     ← 与线性下一页不同时写进 noNextPages
       sel[选项页] = 每个选项的目标页
       ends[尾页]  = 结局
  3. 条件跳转（CheckBranchFlags / f.sel_flag）汇总成 hiddenPages：
       - 路线 flag（yos/mak/…==2）按“玩家当前所在路线段”判断（播放器记录 __activeRoute）
       - f.sel_flag == N 按“最近一次选项的选择”判断
       - 无法推导的条件不写无条件跳转（绝不误跳），按默认分支继续

通用基线源自 LLJ；作品差异由 config 控制：
  routes[].flag         路线 flag 名（用于 scnchartdata.tjs 的 flags 表，天使/LLJ）
  *com_part_{flag}      路线路由标签（ROUTE_ENTRY/ROUTE_OF_FLAG 在此按 flag 生成；天使/LLJ）
  end_label             所有结局页统一显示的文字（LLJ："回到主页"）；缺省按路线名 "X END"
  选项 exp 里的 SetBranchFlags / f.sel_flag / f.xxx = N 条件解析三种作品通用

输出：src/pages/detail/branchConfig.js、剧本_合并/_graph.json（完整跳转图）、
      _branch_report.md、_flag_rules.md
"""
import os
import re
import sys
import json

try:
    from . import config as C
except ImportError:
    import config as C

sys.stdout.reconfigure(encoding="utf-8")

EXIT_RE = re.compile(r"^\*(gameend|normal_end|END)", re.I)
ROUTE_ENTRY = {"yos": "100", "mak": "200", "mur": "301", "len": "414",
               "koh": "501", "rok": "504", "sub": "501"}
ROUTE_OF_FLAG = {"yos": "芳乃", "mak": "茉子", "mur": "丛雨", "len": "蕾娜",
                 "koh": "小春", "rok": "芦花", "sub": "小春"}
COND_RE = re.compile(r'(!?)\s*CheckBranchFlags\(\s*"([^"]+)"\)')


def _is_option_cond(n):
    """“选项后自动接回主线”的条件（f.sel_flag / sel 标记 / 非路线 flag 的 .check*）：
    属于选项后分流，不是场景本身的流程条件。"""
    e = n.get("eval") or ""
    if "f.sel_flag" in e or "sel1" in e:
        return True
    names = [m[0] for m in COND_RE.findall(e)]
    return bool(names) and not any(x in ROUTE_OF_FLAG for x in names)


def _is_merge_cond(n):
    """分支场景读完回到主线合并段时附带的条件（*Xcom 之后又接 *_sel 选项）：在页面上，
    这一段读完本来就会接下一页（选项），所以在这里不展开，交给选项本身。"""
    t = (n.get("target") or "").lstrip("*")
    return bool(t.endswith("com")) and "com_sel" not in t




def _is_content_e(G, f, e):
    h = G.find(f, e["target"], e.get("storage", "")) if e.get("target") else None
    return h is not None and h[1]["end"] >= h[1]["start"]


def is_exit(storage, target):
    return bool((storage and "start.ks" in storage) or (target and EXIT_RE.match(target)))


def parse_cond(expr):
    items = []
    for neg, body in COND_RE.findall(expr or ""):
        # 多个条件用 && 连接：拆开逐个解析（.checkAnyClear 等解锁类条件忽略）
        for part in body.split("&&"):
            m = re.match(r"^\s*([a-zA-Z_]\w*)\s*(==|!=)\s*(-?\d+)\s*$", part)
            if m:
                op = m.group(2)
                if neg:
                    op = "!=" if op == "==" else "=="
                items.append((m.group(1), op, int(m.group(3))))
    return items


class Graph:
    def __init__(self, files, offsets, maps):
        self.files, self.offsets, self.maps = files, offsets, maps
        self.by_file = {}
        self.occ = {}
        for i, f in enumerate(files):
            for lab, sc in maps[f]["scenes"].items():
                self.by_file.setdefault(f, {})[lab] = sc
                for k in {lab, lab.split(":", 1)[0]}:
                    self.occ.setdefault(k, []).append((i, f, lab))

    ROUTE_RE = re.compile(r"^\*com_part_(yos|mak|mur|len|koh|rok|sub)$")

    def find(self, cur_file, target, storage=""):
        if not target:
            return None
        # 数字目标：本剧本内的行号（带 storage 时指那个剧本）
        if isinstance(target, (int, float)) or (isinstance(target, str) and target.isdigit()):
            st = int(target)
            if storage:
                sb = storage[:-3] if storage.endswith(".ks") else storage
                ff = sb if sb in self.maps else cur_file
                return ff, {"start": st, "end": st - 1, "nexts": []}
            return cur_file, {"start": st, "end": st - 1, "nexts": []}
        # 路线路由标签（*com_part_yos 等）：总是指向该路线的第一个剧本
        m = self.ROUTE_RE.match(target)
        if m:
            pre = ROUTE_ENTRY[m.group(1)]
            f0 = next((x for x in self.files if C.prefix_of(x) == pre), None)
            if f0:
                scs = [v for v in self.maps[f0]["scenes"].values() if v["end"] >= v["start"]]
                if scs:
                    return f0, min(scs, key=lambda v: v["start"])
        cur_i = self.files.index(cur_file) if cur_file in self.files else 0
        labs = [target[1:]] if target.startswith("**") else []
        labs.append(target)
        if ":" in target:
            labs.append(target.split(":", 1)[0])
        for lab in labs:
            cand = self.occ.get(lab) or []
            if not cand:
                continue
            same = [c for c in cand if c[1] == cur_file]
            named = []
            if storage:
                sb = storage[:-3] if storage.endswith(".ks") else storage
                named = [c for c in cand if c[1] == sb]
            # 跳转显式写了目标剧本：以它为准；否则本剧本里的同名定义优先（多数跳转在剧本内闭环）。
            if named:
                return named[0][1], self.by_file[named[0][1]][named[0][2]]
            if same:
                return same[0][1], self.by_file[same[0][1]][same[0][2]]
            later = [c for c in cand if c[0] >= cur_i]
            if later:
                return later[0][1], self.by_file[later[0][1]][later[0][2]]
            return cand[-1][1], self.by_file[cand[-1][1]][cand[-1][2]]
        return None

    def landing(self, f, target, storage="", seen=None):
        """穿过 0 页跳转场景，返回 (文件, 场景)：停在第一个内容场景或条件场景上。"""
        seen = seen or set()
        target = int(target) if isinstance(target, str) and target.isdigit() else target
        while target:
            key = (f, target, storage)
            if key in seen:
                return None
            seen.add(key)
            hit = self.find(f, target, storage)
            if hit is None:
                return None
            f2, sc = hit
            nxts = [n for n in sc["nexts"] if n.get("target")]
            if sc["end"] >= sc["start"]:
                if nxts and all(n.get("eval") for n in nxts):
                    return f2, sc          # 条件场景（内容 + 全条件出口）
                return f2, sc
            if [n for n in nxts if n.get("eval")] or not nxts:
                return f2, sc              # 0 页条件场景 / 死路
            if not nxts:
                return None
            # 多个无条件下的出口若指向同一处，直接跟过去
            keys = {(n["target"], n.get("storage", "")) for n in nxts}
            if len(keys) != 1:
                return None
            n = nxts[0]
            f, target, storage = f2, n["target"], n.get("storage", "")
        return None

    def transition(self, f, q, p):
        """尾页 q 的出口经 0 页跳转链正好落到内容页 p 时返回 q（说明“读完 q 去向已定”）。"""
        o = int(self.offsets[f])
        e = int(q) - o + 1          # q 是尾页 → 剧本内行号 = 场景 end
        sp = int(p) - o + 1         # 目标场景首页行号
        sc = next((x for st, en, x, _ in self.scene_list(f) if int(en) == e), None)
        if sc is None:
            return None
        nxts = [n for n in sc["nexts"] if n.get("target")]
        if len(nxts) != 1 or nxts[0].get("eval"):
            return None
        hit = self.find(f, nxts[0]["target"], nxts[0].get("storage", ""))
        seen = 0
        while hit is not None and seen < 4:
            seen += 1
            hf, hs = hit
            if int(hs["end"]) < int(hs["start"]):
                nx = [n for n in hs["nexts"] if n.get("target")]
                if len(nx) != 1:
                    return None
                hit = self.find(hf, nx[0]["target"], nx[0].get("storage", ""))
                continue
            return q if (hf == f and int(hs["start"]) == sp) else None
        return None

    def page(self, f, sc):
        return self.offsets[f] + sc["start"] - 1

    def scene_list(self, f):
        """按页序排好的有内容场景 [(start, end, meta, label)]；end 为全局页。"""
        key = (f, "list")
        if key in self.__dict__.setdefault("_cache", {}):
            return self._cache[key]
        scs = [(sc["start"], sc["end"], sc, lab) for lab, sc in self.maps[f]["scenes"].items()
               if sc["end"] >= sc["start"]]
        scs.sort(key=lambda x: x[0])
        self._cache[key] = scs
        return scs

    def advance(self, f, target, limit=64, first=True):
        """沿原作场景图走到“玩家下一次必须主动继续”的那一页。

        - 有内容的场景：返回首页（原作每次都是跳到场景开头）
        - 场景是“过渡读段”：唯一出口指向本剧本下一个场景时，顺着读下去
        - 出口指向分支/汇流/别的剧本/存在条件：停在此页，由调用方决定跳转
        返回 (页面, 是否结局, 该场景 meta)。"""
        seen = 0
        cur_storage = ""
        while target and seen < limit:
            seen += 1
            hit = self.find(f, target, cur_storage)
            if hit is None:
                return None, True, None
            f2, sc = hit
            if sc["end"] < sc["start"]:
                nxts = [n for n in sc["nexts"] if n.get("target")]
                if [n for n in nxts if n.get("eval")] or not nxts:
                    return self.page(f2, sc), False, sc
                f, target = f2, nxts[-1]["target"]
                cur_storage = nxts[-1].get("storage", "")
                continue
            tail = self.page(f2, sc)
            nxts = [n for n in sc["nexts"] if n.get("target")]
            # 第一跳 = 跳转目标本身；后续只有“过渡读段”才继续往下走
            if first:
                # 跳转目标本身就是“停靠点”：直接返回它的首页
                return self.page(f2, sc), False, sc
            if len(nxts) != 1 or [n for n in nxts if n.get("eval")]:
                return self.page(f2, sc), False, sc
            n = nxts[0]
            storage = n.get("storage") or ""
            nxt_hit = self.find(f2, n["target"], n.get("storage", ""))
            if nxt_hit is None:
                return self.page(f2, sc), False, sc
            same_file = nxt_hit[0] == f2
            nxt_page = self.page(*nxt_hit)
            if same_file and nxt_page == tail + 1:
                # 过渡读段：场景本身读完后直接进入下一个场景
                f, target = f2, n["target"]
                cur_storage = n.get("storage", "")
                continue
            return self.page(f2, sc), False, sc
        return None, True, None

    def follow(self, f, target, storage="", seen=None):
        """兼容接口：只取跳转目标的“停靠页”，返回 (页面, 是否结局)。
        目标若落在带出口的普通场景，这里不做链推进（由 advance 负责）。"""
        hit = self.find(f, target, storage)
        if hit is None:
            return None, True
        return self.page(*hit), False

    def follow_start(self, f, sc):
        nxts = [n for n in sc["nexts"] if n.get("target")]
        if [n for n in nxts if n.get("eval")] or not nxts:
            return self.page(f, sc), False, sc
        return self.advance(f, nxts[-1]["target"])

def run():
    cfg = C.CFG
    info = json.load(open(os.path.join(C.MERGED, "_info.json"), encoding="utf-8"))
    files, offsets, total = info["files"], info["offsets"], info["total_pages"]
    maps = {f: json.load(open(os.path.join(C.HANDHELD, f + ".map.json"), encoding="utf-8"))
            for f in files}
    G = Graph(files, offsets, maps)

    # ---- 原作路线 flag 表（scnchartdata.tjs）----
    # CheckBranchFlags("yos == 2") 检查的不是“当前路线”，而是由若干**选项**累计的分数：
    #   flags: "yos" => [["s010*010_02A_sel", 1, 1], ["s014*com_part_14_sel", 1, 1]]
    # 意思是：在 s010*010_02A_sel 选值为 1 的选项 +1，在 s014*com_part_14_sel 选值为 1 的选项 +1。
    # 选项的 SetBranchFlags("场景key", 值) 写在 select 的 exp 里，可精确映射到选项页与选项序号。
    scene_choice = {}
    for f in files:
        for sel in maps[f]["selects"]:
            p = offsets[f] + sel["page"] - 1
            for idx, o in enumerate(sel["options"], 1):
                for m in re.finditer(
                        r'SetBranchFlags\(\s*"([^"]+)"\s*,\s*(-?\d+)\s*\)',
                        o.get("exp") or ""):
                    scene_choice.setdefault(m.group(1), []).append(
                        (p, int(m.group(2)), idx))
    route_flag_names = {r.get("flag") for r in cfg["routes"] if r.get("flag")}
    flag_terms = {}
    chart_path = cfg.get("chart_data") or os.path.join(
        os.path.dirname(cfg["scn_dir"]), "scnchartdata.tjs")
    if os.path.exists(chart_path):
        raw = open(chart_path, "rb").read()
        text = ""
        for enc in ("utf-8-sig", "utf-16"):
            try:
                t = raw.decode(enc)
                if '"flags"' in t:
                    text = t
                    break
            except UnicodeDecodeError:
                continue
        i = text.find('"flags" =>')
        j = text.find('"items" =>', i)
        seg = text[i:j] if i >= 0 and j > i else ""
        for m in re.finditer(
                r'"([A-Za-z_]\w*)"\s*=>\s*\(const\)\s*\[(.*?)\n\t\t\]', seg, re.S):
            flag = m.group(1)
            for key, req, pts in re.findall(
                    r'\(const\)\s*\[\s*"([^"]+)"\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\]',
                    m.group(2)):
                for p, val, idx in scene_choice.get(key, []):
                    if val == int(req):
                        flag_terms.setdefault(flag, []).append((p, idx, int(pts)))
        print(f"路线 flag 表: {len(flag_terms)} 个 flag, "
              f"{sum(len(v) for v in flag_terms.values())} 个选项点")
    else:
        print("!! 缺少 scnchartdata.tjs，路线 flag 条件无法生成")

    def flag_expr(name):
        """flag 分数 → JS 表达式（未选的选项按 0 计）。"""
        terms = flag_terms.get(name)
        if not terms:
            return None
        out = []
        for p, idx, pts in terms:
            c = f"choice[{p}] === {idx}"
            out.append(f"({c} ? {pts} : 0)" if pts != 1 else f"({c} ? 1 : 0)")
        return "(" + " + ".join(out) + ")"

    # 少数没有出口的 0 页特殊场景，出口由原作 TJS 指定（剧本文件里看不到），按原作流程写死
    special = {}
    no_next, no_back, hidden, ends = {}, {}, {}, {}
    com_part_scenes = {}
    for f in files:
        for lab, v in maps[f]["scenes"].items():
            if lab.startswith("*com_part") and v["end"] >= v["start"]:
                com_part_scenes.setdefault(f, set()).add(lab)
    sel_scenes = {}
    for f in files:
        for sm in maps[f]["selects"]:
            sel_scenes.setdefault(f, {})[sm["scene"]] = sm["page"]
    sel_pages = {}
    for f in files:
        for sel in maps[f]["selects"]:
            p = offsets[f] + sel["page"] - 1
            sel_pages.setdefault(p, []).extend([(f, o) for o in sel["options"]])

    landing_pages = set()
    landing_of = {}
    for p, lst in sel_pages.items():
        for sf, o in lst:
            land = G.landing(sf, o.get("target"), o.get("storage", ""))
            if land is None or land[1]["end"] < land[1]["start"]:
                continue
            lf, lsc = land
            if [n for n in lsc["nexts"] if n.get("target")]:
                # 只处理“读完就接选项”的场景（下一场景是选项页）：这些页会打断选项链
                nxt = G.Find if False else G.find(lf, lsc["nexts"][-1]["target"],
                                                  lsc["nexts"][-1].get("storage", ""))
                if nxt is None or int(nxt[1]["start"]) not in {s["page"] for s in maps[lf]["selects"]}:
                    continue
            landing_of[p] = G.page(lf, lsc)
            # 内容页中途有选项（*_sel 写在场景内部，页号在场景范围内）：选项页前的几页照常读，
            # 选项页本身仍按分支走，不是“整段直落页”
            if any(lsc["start"] <= sm["page"] <= lsc["end"] for sm in maps[lf]["selects"]
                   if sm["page"] != p - offsets[sf] + 1):
                continue
            sel_in = {s["page"] for s in maps[lf]["selects"]}
            for q in range(lsc["start"], lsc["end"] + 1):
                if q not in sel_in:
                    landing_pages.add(offsets[lf] + q - 1)


    def route_name(f):
        return C.ROUTE_OF.get(C.prefix_of(f), "")

    def end_label(f):
        """LLJ 的全部结束页统一显示“回到主页”。"""
        name = route_name(f)
        if cfg.get("end_label"):
            return cfg["end_label"]
        return f"{name} END" if name else "END"

    graph = {"choices": {}, "tails": {}, "conditional": {}, "ends": {}}

    # ---------- 1) 选项 ----------
    for p in sorted(sel_pages):
        graph["choices"][str(p)] = []
        for f, o in sel_pages[p]:
            tgt, ex = G.follow(f, o.get("target"), o.get("storage", ""))
            unless = isinstance(tgt, tuple)
            if not ex and not unless and tgt is not None:
                adv, _ex2, _meta = G.advance(f, o.get("target"))
                if not _ex2 and adv is not None:
                    tgt = adv
            graph["choices"][str(p)].append({
                "text": o["text"], "target": o.get("target"),
                "page": None if (ex or unless) else tgt, "exit": ex, "cond_scene": unless})
            if ex:
                ends[p] = end_label(f)
            elif unless:
                r = G.page(tgt[1], tgt[2])
                no_next.setdefault(str(p), r)
            elif tgt is not None and tgt != p + 1:
                no_back.setdefault(str(tgt), p)
                # 落点就是本场景内容的第一页：选项后照常读这一段，尾页的跳转不算数

        # 选项页本身不回退堵死：快退应当回到选项前的上一页（选项页是线性插在本页后）

    # ---------- 2) 场景尾页 ----------
    def tail_jump(f, sc, tail, tail_depth=0):
        """场景尾页 tail 的真实去向。"""
        mt = sc.get("merge_to")
        if mt and int(mt) > int(sc["end"]):
            tgt = offsets[f] + int(mt) - 1
            if tgt != tail + 1:
                no_next[str(tail)] = tgt
                # 合流落点同样自环锁死（文档 §6.3）：不能回退到某个分支的尾页
                no_back.setdefault(str(tgt), tgt)
            return
        nxts = [n for n in sc["nexts"] if n.get("target")]
        if not nxts:
            lab = sc_label(sc).split(":", 1)[0]
            if tail in landing_pages or first_page_of.get(tail) or lab in com_part_scenes.get(f, set()):
                return
            if lab in {k.split(":", 1)[0] for k in sel_scenes.get(f, {})}:
                return      # 选项场景：读完就停在选项上
            return "NATURAL_END"
        if first_page_of.get(tail):
            return
        conds = [n for n in nxts if n.get("eval")]
        defaults = [n for n in nxts if not n.get("eval")]
        default = defaults[-1] if defaults else nxts[-1]

        def entry_page(f2, sc2):
            """场景入口页：label 可能先指向章节页/日期页，比场景 start 更早。"""
            lab = next((k for k, v in maps[f2]["scenes"].items() if v is sc2), None)
            if lab is not None:
                lp = maps[f2]["labels"].get(lab)
                if lp:
                    g = offsets[f2] + int(lp) - 1
                    return min(g, G.page(f2, sc2))
            return G.page(f2, sc2)

        def resolve(target, storage):
            """跳转目标 → (落点页, 是否结局, 条件场景 / CALL / None)"""
            if is_exit(storage, target):
                if target and target.startswith("*com_part") and storage and "start.ks" in storage:
                    return None, False, ("CALL", storage, target)
                return None, True, None
            mrt = G.ROUTE_RE.match(target) if target and not storage else None
            land = G.landing(f, target, storage)
            if land is not None:
                if land[0] != f:
                    return None, False, ("CALL", land[0], land[1])
                if [n for n in land[1]["nexts"] if n.get("eval")]:
                    return None, False, land    # 条件场景：由调用方展开
                return entry_page(*land), False, None
            hit = G.find(f, target, storage)
            if mrt and hit is not None:
                return G.page(*hit), False, None
            return None, True, None

        def expand_c(src, pre):
            out = []
            for n in [x for x in src["nexts"] if x.get("eval")]:
                e = (pre + " && " + n["eval"]) if pre else n["eval"]
                p_, ex_, sc2 = resolve(n["target"], n.get("storage", ""))
                if isinstance(sc2, tuple):
                    out.append({"expr": e, "target": n["target"],
                                "page": entry_page(sc2[1], sc2[2]), "exit": False})
                elif sc2 is None:
                    out.append({"expr": e, "target": n["target"], "page": p_, "exit": ex_})
                else:
                    out.extend(expand_c(sc2[1], e))
            return out

        def put_hidden(page, branches, dflt, note):
            hidden[page] = {"branches": branches, "default": dflt, "note": note}
            graph["conditional"][str(page)] = hidden[page]
            for b in branches:
                if b["page"] is not None and b["page"] != dflt:
                    no_back.setdefault(str(b["page"]), page)
            if dflt is not None and dflt != page + 1:
                no_next[str(page)] = dflt
                no_back.setdefault(str(dflt), page)

        if conds:
            # 条件排在“到达条件场景之前的那一页”（含中间 0 页场景）上判定
            defaults = [n for n in nxts if not n.get("eval")]
            dflt = tail + 1
            if defaults:
                land_d = G.landing(f, defaults[-1]["target"], defaults[-1].get("storage", ""))
                if land_d is not None and land_d[0] == f:
                    dflt = G.page(*land_d)
            put_hidden(tail, expand_c(sc, ""), dflt, f"{f} {sc_label(sc)}")
            return

        def landing_page(f2, sc2):
            """落点页：目标场景是该剧本第一个内容场景时，从剧本第一页（含章节/日期页）
            进入；否则从场景首页进入。"""
            starts = [v["start"] for v in maps[f2]["scenes"].values()
                      if v["end"] >= v["start"]]
            if starts and sc2["start"] == min(starts):
                return offsets[f2]
            return entry_page(f2, sc2)

        p_, ex_, csc = resolve(default["target"], default.get("storage", ""))
        if isinstance(csc, tuple) and csc[0] == "CALL":
            nf2, nsc2 = csc[1], csc[2]
            if [n for n in nsc2["nexts"] if n.get("eval")]:
                csc, cf = nsc2, nf2
            else:
                p_ = landing_page(nf2, nsc2)
                csc = None
        if csc is not None:
            csc, cf = (csc[1], csc[0]) if isinstance(csc, tuple) else (csc, f)
            if int(csc["end"]) >= int(csc["start"]) and tail_depth < 3:
                # 落点是“带条件出口的内容场景”：先正常读到它的尾页，条件在它的尾页判定
                first = landing_page(cf, csc)
                if first != tail + 1:
                    no_next[str(tail)] = first
                    no_back.setdefault(str(first), tail)
                lab2 = next((k for k, v in maps[cf]["scenes"].items() if v is csc), "")
                tail_jump(cf, dict(csc, _label=lab2), cf_off(cf) + int(csc["end"]) - 1,
                          tail_depth + 1)
                return
            target = landing_page(cf, csc)
            branches = expand_c(csc, "")
            d = [n for n in csc["nexts"] if not n.get("eval") and n.get("target")]
            dflt = target
            if d:
                t_, ex2, sc2 = resolve(d[-1]["target"], d[-1].get("storage", ""))
                dflt = t_ if t_ is not None else target
            put_hidden(tail, branches, dflt, f"{f} {sc_label(sc)} → 条件场景")
            return
        if ex_:
            ends[tail] = end_label(f)
            graph["ends"][str(tail)] = ends[tail]
            return
        if p_ is None:
            return
        # 注意：紧跟的 0 页跳转场景没有自己的页面，跳转必须写在当前尾页上。
        # 之前这里直接 return，跨文件分支（507_01A→508a / 507_01B→508b）就丢了跳转，
        # 于是 A 分支读完会串进 B 分支的句子，B 分支读完又落回 508a。
        if p_ == tail + 1:
            return
        no_next[str(tail)] = p_
        # 文档 §6.3：跳转落点用自环堵住回退，防止倒回兄弟分支/被跳过的段落
        no_back.setdefault(str(p_), p_)

    def cf_off(cf):
        return int(G.offsets[cf])

    def conds_of(nxts):
        return [n for n in nxts if n.get("eval")]

    def sc_label(sc):
        return sc.get("_label", "")

    # 每个剧本的第一个有内容场景：从上一剧本线性翻页时正好落到它的首页，
    # 不能把它当成“尾页跳转”（会变成原地自环）
    first_page_of = {}
    for f in files:
        scs = [v for v in maps[f]["scenes"].values() if v["end"] >= v["start"]]
        if scs:
            first_page_of[offsets[f] + min(v["start"] for v in scs) - 1] = True

    # 直落页：所有选项目标（穿透 0 页场景）所在内容场景里的每一页，读完后按线性翻页，
    # 不能套用所属场景的尾页跳转（那个跳转向来只属于剧情流向的末尾）
    for f in files:
        for lab, sc in maps[f]["scenes"].items():
            if sc["end"] < sc["start"]:
                continue
            sc = dict(sc, _label=lab)
            tail = offsets[f] + sc["end"] - 1
            graph["tails"][str(tail)] = lab
            _r = tail_jump(f, sc, tail)
            if _r == "NATURAL_END":
                ends[tail] = end_label(f)
                graph["ends"][str(tail)] = ends[tail]

    # 结局页及其下一页回退阻断（文档 §6.6.2）
    for e in list(ends):
        no_back[str(e)] = e
        if e + 1 <= total:
            no_back.setdefault(str(e + 1), e + 1)

    # ---------- 3) 条件 → JS ----------
    sel_order = sorted(sel_pages)

    def last_sel_before(page):
        prev = [q for q in sel_order if q < page]
        return prev[-1] if prev else None

    def sel_flag_page_before(page):
        """最近一个真正设置 f.sel_flag 的选项页。"""
        best = None
        for q in sel_order:
            if q >= page:
                break
            if any("sel_flag" in (o.get("exp") or "")
                   for _, o in sel_pages.get(q, [])):
                best = q
        return best

    # 选项 exp 里的直接赋值：f.sel05_flag = 1 / f.EV504sel = 0
    sel_assign = {}
    for p, lst in sel_pages.items():
        for idx, (_f, o) in enumerate(lst, 1):
            for mm in re.finditer(r"f\.(\w+)\s*=\s*(-?\d+)", o.get("exp") or ""):
                sel_assign.setdefault(mm.group(1), {}).setdefault(p, {})[
                    int(mm.group(2))] = idx

    def sel_expr(name, val, page):
        per_page = sel_assign.get(name) or {}
        if not per_page:
            return None
        pages = sorted([q for q in per_page if q < page], reverse=True) or sorted(per_page)
        for q in pages:
            if val in per_page[q]:
                return f"choice[{q}] === {per_page[q][val]}"
        return None

    def parse_terms(expr):
        items = []
        for neg, body in COND_RE.findall(expr or ""):
            for part in body.split("&&"):
                m = re.match(r"^\s*([A-Za-z_]\w*)\s*(==|!=)\s*(-?\d+)\s*$", part)
                if m:
                    op = m.group(2)
                    if neg:
                        op = "!=" if op == "==" else "=="
                    items.append((m.group(1), op, int(m.group(3))))
        outside = COND_RE.sub("", expr or "")
        for part in outside.split("&&"):
            m = re.match(r"^\s*f\.(\w+)\s*(==|!=)\s*(-?\d+)\s*$", part)
            if m:
                items.append((m.group(1), m.group(2), int(m.group(3))))
        return items

    def cond_js(expr, page):
        m = re.match(r"^\s*f\.sel_flag\s*==\s*(-?\d+)\s*$", expr or "")
        if m:
            val = int(m.group(1))
            q = sel_flag_page_before(page)
            if q is not None:
                for idx, (_, o) in enumerate(sel_pages.get(q, []), 1):
                    mm = re.search(r"f\.sel_flag\s*=\s*(-?\d+)", o.get("exp") or "")
                    if mm and int(mm.group(1)) == val:
                        return f"choice[{q}] === {idx}"
            q = last_sel_before(page)
            return f"choice[{q}] === {val + 1}" if q else None
        conds = parse_terms(expr)
        if not conds:
            return None
        terms = []
        for name, op, val in conds:
            # 路线 flag（ama/noa/...）用原作 flag 表累计；其余优先按选项直接赋值匹配
            score = flag_expr(name) if name in route_flag_names else None
            if score is not None:
                terms.append(f"{score} {'===' if op == '==' else '!=='} {val}")
                continue
            se = sel_expr(name, val, page)
            if se is not None:
                terms.append(se if op == "==" else f"!({se})")
                continue
            score = flag_expr(name)
            if score is None:
                return None
            terms.append(f"{score} {'===' if op == '==' else '!=='} {val}")
        return " && ".join(terms)

    js_hidden = {}
    for page, h in sorted(hidden.items()):
        parts, emitted = [], 0
        for b in h["branches"]:
            if b["page"] is None:
                continue
            js = cond_js(b["expr"], page)
            if js:
                parts.append(f"if({js}) return {b['page']}; // {b['expr']}")
                emitted += 1
            else:
                parts.append(f"// {b['expr']} -> {b['page']}（无法从剧本推导，按默认）")
        dflt = h["default"] if h["default"] is not None else page + 1
        parts.append(f"return {dflt};")
        # 必须用换行分隔：分支里带 // 注释，同行拼接会把后面的 return/} 注释掉，
        # 生成的 branchConfig.js 会变成语法错误（打包器把它当空模块，onInit 直接崩）。
        js_hidden[page] = ("\n".join(parts), h["note"])

    # ---------- 4) 输出 ----------
    lines = [f"// 自动生成：brancher.py（{cfg.get('label', '')}）", "export default function createBranchConfig() {",
             "  return {", "    noBackPages: {"]
    for k in sorted(no_back, key=int):
        lines.append(f'      "{k}": "{no_back[k]}",')
    lines.append("    },")
    lines.append("    noNextPages: {")
    for k in sorted(no_next, key=int):
        lines.append(f'      "{k}": "{no_next[k]}",')
    lines.append("    },")
    lines.append("    hiddenPages: {")
    for k in sorted(js_hidden, key=int):
        body, note = js_hidden[k]
        lines.append(f"      {k}: (choice) => {{ {body} }}, // {note}")
    lines.append("    },")
    lines.append("    choices: {},")
    lines.append("    end: {")
    for k in sorted(ends, key=int):
        lines.append(f'      "{k}": "{ends[k]}",')
    lines.append("    },")
    lines.append("    choicePages: [" + ", ".join(str(p) for p in sel_order) + "],")
    lines.append("    routeStarts: [")
    for r in cfg["routes"]:
        first = (r.get("files") or [None])[0]
        f0 = next((x for x in files if x == first), None)
        if not f0:
            continue
        scs = [v for v in maps[f0]["scenes"].values() if v["end"] >= v["start"]]
        p = offsets[f0] + (min(scs, key=lambda v: v["start"])["start"] - 1 if scs else 0)
        lines.append(f'      {{ page: {p}, route: "{r["name"]}" }},')
    lines.append("    ]")
    lines.append("  };")
    lines.append("}")
    out_js = os.path.join(C.SRC, "pages", "detail", "branchConfig.js")
    os.makedirs(os.path.dirname(out_js), exist_ok=True)
    open(out_js, "w", encoding="utf-8").write("\n".join(lines) + "\n")

    json.dump(graph, open(os.path.join(C.MERGED, "_graph.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    md = [f"# {cfg.get('label', '')} 选项 / 分支规则表", "", "> `choice[选项页]` = 玩家在该选项页选择的序号。", ""]
    md.append(f"## 选项（{len(sel_pages)} 页）\n")
    for p in sel_order:
        md.append(f"### 选项页 {p}")
        for i, o in enumerate(sel_pages[p], 1):
            f, oo = o
            md.append(f"- {i}. {oo['text']} → `{oo.get('target')}`"
                      + (f"（可见条件 `{oo['eval']}`）" if oo.get("eval") else ""))
        md.append("")
    md.append(f"## 条件跳转（{len(hidden)} 处）\n")
    for page, h in sorted(hidden.items()):
        md.append(f"### 尾页 {page}（{h['note']}）")
        for b in h["branches"]:
            md.append(f"- `{b['expr']}` → 页面 {b['page']}" + ("（结局）" if b["exit"] else ""))
        md.append(f"- 默认 → 页面 {h['default']}\n")
    open(os.path.join(C.MERGED, "_flag_rules.md"), "w", encoding="utf-8").write("\n".join(md))

    with open(os.path.join(C.MERGED, "_branch_report.md"), "w", encoding="utf-8") as fp:
        fp.write(f"# {cfg.get('label', '')} 分支报告\n\n- 总页数: {total}\n- noNextPages: {len(no_next)}\n"
                 f"- noBackPages: {len(no_back)}\n- hiddenPages: {len(hidden)}\n"
                 f"- 选项页: {len(sel_pages)}\n- 结局: {len(ends)}\n")
    print(f"noNext={len(no_next)} noBack={len(no_back)} hidden={len(hidden)} "
          f"choices={len(sel_pages)} end={len(ends)}")
    for k, (body, note) in js_hidden.items():
        print(f"  hidden {k}: {body} // {note}")


if __name__ == "__main__":
    run()
