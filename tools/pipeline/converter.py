# -*- coding: utf-8 -*-
"""FreeMote JSON → 手环线性页表（通用基线，源自 LLJ 转换器）。

各作品差异集中在 config.CFG 的几个键（见《移植指南》§18.3）：
  text_schema / lang_index   对白块结构：tb[1] 语言数组（天使）或 tb[2]（千恋），或 "llj"
  zpos_sign                  立绘缩放方向：-1（天使/千恋：scale=300/(300-zpos)）或 +1（LLJ）
  obj_index                  对象快照所在的 tb 下标（天使/LLJ 为 4，千恋为 5）
  ui_bg / chapter_bg         无背景时的底色 / 章节页背景
  chapter_source             "scnchartdata"（读 chart_data 的 captions）或 "scenelist"

数据模型（实测；天使 FreeMote 输出）：
  scene.texts[]   对白块（每句一条），tuple 结构：
      [0] 说话人显示名（可能是中文本地化名，如“老师”）
      [1] 语言数组：[[日文名, 日文文本, len], [中文名, 中文文本, len]]
      [2] 角色信息列表：[{"name": ".stand 角色名（日文）", "voice": "...", ...}]
          name 是这句话的立绘/声音归属角色，选立绘优先用它，比中文说话人可靠。
      [3] 文本/窗口相关编号（不是 VM 行号，不要拿它对齐 lines）
      [4] 环境快照：{"data": [[对象名, 类名, 对象状态], ...], "showdate": ..., "scnchart": ...}
  scene.lines[]   VM 指令流（环境更新的权威来源）：
      整数开头 = 行号；["startline",...] = 一句对白开始；["envupdate","update",[...],
      "revupdate",[...], ...] = 对象更新。update 列表里：
        dict               直接更新该对象
        ["new",名,类] + dict  新建对象
        ["del",名]          删除对象
        ["ren",旧,新]       改名
      showmode（由 VM 实测）：1 = 带转场显示，3 = 显示/更新，2 = 隐藏；
      快照里的 showmode 只有 0/3，0 = 本句不更新（立绘持续显示），不是隐藏。
  scene.selects[] 选项（text/target/exp/eval）
  scene.nexts[]   跳转（target/storage/eval）
  顶层 scenes[] / outlines / hash / name

立绘选择规则（本转换器）：
  1) tb[2][0].name 指向的角色在场上 → 用它；
  2) 否则保持上一句仍在场的立绘（VN 立绘持续显示）；
  3) 特效槽位（ch_effect / *_effect 等）永远不作为说话立绘。
"""
import os
import re
import sys
import glob
import json

try:
    from . import config as C
except ImportError:
    import config as C

sys.stdout.reconfigure(encoding="utf-8")

SKIP_SCN = {"charvoice", "classlist", "scenelist"}
SCENELIST_JSON = os.path.join(C.OUT, "_t2", "sl.json")


# ------------------------------------------------------------------ 文本
def _lang_entry(langs, idx):
    if not isinstance(langs, list) or not langs:
        return None
    idx = max(0, min(idx, len(langs) - 1))
    return langs[idx]


FS_RE = re.compile(r"^%(\d+);?\s*")


def clean_text(t):
    if not isinstance(t, str):
        return "", None
    t = t.replace("　", " ")
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", t)
    t = re.sub(r"\[[^\]]*\]", "", t)       # KAG 标记 [r] [l] [quake] 等
    t = t.replace("%n;", "")
    t = t.replace("\\n", "\n").replace("\\r", "")  # 文本里的字面量换行转成真换行
    fs = None
    m = FS_RE.match(t)
    if m:
        # 字号标记 “%NN;”（分号），百分比；保留放大与缩小
        fs = max(50, min(200, int(m.group(1))))
        t = t[m.end():]
    t = re.sub(r"%\d+;?", "", t)           # 句中残留的字号标记
    t = re.sub(r"%[A-Za-z][^;]*;", "", t)  # 聊天贴纸 %i1&stamp_無; 等
    return t.replace("　", " ").strip(), fs


def read_text(tb, cfg):
    speaker = tb[0] if isinstance(tb[0], str) else ""
    text = ""
    if cfg.get("text_schema") == "llj":
        # llj: tb[1] = [[说话人, 中文文本, 长度, 日文, 日文]]
        langs = tb[1] if len(tb) > 1 else None
        entry = langs[0] if isinstance(langs, list) and langs else None
        if isinstance(entry, list) and len(entry) >= 2:
            if isinstance(entry[0], str) and entry[0].strip():
                speaker = entry[0]
            if isinstance(entry[1], str):
                text = entry[1]
        text, fs = clean_text(text)
        return speaker, text, fs

    if cfg.get("text_schema") == "lang_at_split":
        # 千恋：tb[0] 说话人（日文），中文名在 tb[2][lang][0]；元素 [null, 文本, 长度]
        entry = _lang_entry(tb[2] if len(tb) > 2 else None, cfg["lang_index"])
        if isinstance(entry, list) and len(entry) >= 2:
            if isinstance(entry[0], str) and entry[0].strip():
                speaker = entry[0]
            if isinstance(entry[1], str):
                text = entry[1]
        text, fs = clean_text(text)
        if fs is None and isinstance(tb[2], list):
            for ent in tb[2]:
                if isinstance(ent, list) and len(ent) > 1 and isinstance(ent[1], str):
                    m = FS_RE.match(ent[1])
                    if m:
                        fs = max(50, min(200, int(m.group(1))))
                        break
        return clean_text(speaker)[0], text, fs

    # 语言数组位置：天使 tb[1]；元素 [null, 文本, 长度]
    ti = cfg.get("text_tuple", 1)
    entry = _lang_entry(tb[ti] if len(tb) > ti else None, cfg["lang_index"])
    if isinstance(entry, list) and len(entry) >= 2:
        if isinstance(entry[0], str) and entry[0].strip():
            speaker = entry[0]
        if isinstance(entry[1], str):
            text = entry[1]
    elif isinstance(entry, str):
        text = entry
    text, fs = clean_text(text)
    if fs is None and len(tb) > ti and isinstance(tb[ti], list):
        # 字号属于排版信息：主译文没有标记时，从同一文本的其它语言取
        for ent in tb[ti]:
            if isinstance(ent, list) and len(ent) > 1 and isinstance(ent[1], str):
                m = FS_RE.match(ent[1])
                if m:
                    fs = max(50, min(200, int(m.group(1))))
                    break
    speaker = clean_text(speaker)[0]
    return speaker, text, fs


def pick_select_text(sel, cfg):
    t = sel.get("text")
    if isinstance(t, str) and t.strip():
        return clean_text(t)[0]
    langs = sel.get("language")
    if isinstance(langs, list) and langs:
        e = _lang_entry(langs, cfg["lang_index"])
        if isinstance(e, dict):
            for k in ("text", "searchtext", "speechtext"):
                v = e.get(k)
                if isinstance(v, str) and v.strip():
                    return clean_text(v)[0]
    return ""


# ------------------------------------------------------------------ 资源
class AssetIndex:
    """识别引用：CG（pimg 组）/ image 目录图片 / 角色 stand。"""

    def __init__(self, cfg):
        self.pimg_groups = set()
        self.images = {}
        self.characters = set()
        self.ev_dir = cfg["ev_dir"]
        for f in os.listdir(self.ev_dir):
            low = f.lower()
            if low.endswith(".pimg"):
                m = re.match(r"^(ev\d{3})", low)
                if m:
                    self.pimg_groups.add(m.group(1))
        if os.path.isdir(cfg["image_dir"]):
            for f in os.listdir(cfg["image_dir"]):
                p = os.path.join(cfg["image_dir"], f)
                if os.path.isfile(p) and os.path.splitext(f)[1].lower() in (".png", ".jpg", ".jpeg"):
                    self.images.setdefault(os.path.splitext(f)[0].lower(), p)
        if os.path.isdir(cfg["fg_dir"]):
            for f in os.listdir(cfg["fg_dir"]):
                if f.lower().endswith(".stand"):
                    self.characters.add(f[:-6])

    def is_cg(self, file):
        if not isinstance(file, str):
            return False
        m = re.match(r"^(ev\d{3})", file.lower())
        return bool(m and m.group(1) in self.pimg_groups)

    def is_image(self, file):
        if not isinstance(file, str):
            return False
        return file.lower().split(".")[0] in self.images

    def is_character(self, file):
        return file.rsplit(".", 1)[0] in self.characters


# ------------------------------------------------------------------ 对象
EFFECT_KEYS = {
    "vibration": "e", "SinAction": "e", "sinaction": "e", "quake": "e",
    "doBoxBlur": "blur",
}
NON_EFFECT_CLASSES = {"character", "stage", "stage2", "event", "event2", "centerlayer",
                      "phoneclass", "effect2",
                      "msgwin", "sdlayer", "bgm", "se", "lse", "lse2", "lse3", "se2",
                      "env", "effect"}


def showable(obj):
    return obj.get("showmode") == 3 and isinstance(obj.get("redraw"), dict)


# bar_top / bar_und 是原作 “ANOTHER VIEW” 字幕条的上下两条（bar1/bar2 图片）。
# 它们是 SD 类的装饰层，不是剧情 SD：不写进 sd/cgimg（否则会盖掉真正的 SD），
# 只在页上标 av=1，播放器用左上角 “anotherview” 文字代替。
BAR_NAMES = ("bar_top", "bar_und")


def redraw_of(obj):
    r = obj.get("redraw") or {}
    img = r.get("imageFile") or {}
    return img.get("file") or "", (img.get("options") or {}), (r.get("posName") or "")


def apply_objects(objdict, state, refs, assets):
    """把一页对象快照应用到 state（背景/立绘/CG/SD 在页间连续）。"""
    blur = flash = effect = False
    shown_face = None
    cutin = ""
    av = None              # None = 本句不判 ANOTHER VIEW；True/False = 标记/清除
    bar_hidden = False     # 本句有 bar 隐藏记录时，标记要优先于显示（隐藏记录一般排在后面）
    if not isinstance(objdict, dict):
        return blur, flash, effect, shown_face, cutin
    # data 是本句完整对象表：本句没有 CG 对象时，上一幕的 CG 必须清掉。
    has_data = isinstance(objdict.get("data"), list)
    # 白色闪光层：只在“不可见 -> 可见”的那一页触发一次。
    # 原作里同一层白光会连续保持多页，逐页输出 f 会导致每翻一页都闪。
    prev_white = bool(state.get("white_visible", False))
    white_visible = prev_white if not has_data else False
    cg_seen = False
    cgimg_seen = False
    # data 是当前世界的完整对象表：在场的角色才会保留；缺席 = 已不在画面。
    # showmode==3 带 redraw = 显示/更新；showmode==0 无 redraw = 本句不显示；
    # showmode==2 = 隐藏。
    visible = {}
    for it in objdict.get("data") or []:
        if not (isinstance(it, list) and len(it) == 3):
            continue
        name, cls = str(it[0]), it[1]
        obj = it[2] if isinstance(it[2], dict) else {}
        raw = json.dumps(obj, ensure_ascii=False)
        # 只认可见（showmode==3）的白色“叠加层”；stage 是背景，白色背景不能当闪光。
        if showable(obj) and cls in ("event", "event2", "stage2", "layer"):
            wf = ((obj.get("redraw") or {}).get("imageFile") or {}).get("file")
            if isinstance(wf, str) and "画面_" in wf and "白" in wf:
                white_visible = True
        for k, flag in EFFECT_KEYS.items():
            if k in raw:
                if flag == "e":
                    effect = True
                elif flag == "f":
                    flash = True
                else:
                    blur = True
        if not showable(obj):
            # 隐藏记录：不论有没有带文件，都要清掉对应槽位（否则上一幕的 CG/SD 会串到下一幕）
            if name in BAR_NAMES:
                bar_hidden = True
                continue
            if cls == "character":
                # showmode 0 / 无 redraw：本句不显示，不保留。
                pass
            elif cls == "msgwin" and name == "face":
                state["face"] = None
            elif cls in ("event", "event2"):
                state["cg"] = ""
                state["cgimg"] = ""
            elif cls in ("centerlayer", "sdlayer", "topcenterlayer", "bottomcenterlayer"):
                # showmode 0（无 redraw）就是“隐藏”指令：必须清掉该槽位的 SD。
                # 原作里 SD 关闭只发这一条隐藏记录，之前跳过它导致 SD 串到后续页面。
                state.setdefault("sd_slots", {}).pop(name, None)
                recent = [v for v in state["sd_slots"].values() if v]
                state["sd_base"], state["sd"] = (recent[0] if len(recent) else ""), (recent[1] if len(recent) > 1 else "")
            continue
        f, opts, _pos = redraw_of(obj)
        if not isinstance(f, str):
            f = ""
        if name in BAR_NAMES:
            # ANOTHER VIEW 字幕条：不进 sd/cgimg，只标记本页
            av = True
            continue
        if cls == "stage" and f:
            if state["bg"] != f:
                state["bg"] = f
                refs["bg"].add(f)
        elif cls == "stage2":
            # 白色闪光层已在上方按 showmode==3 统一判定
            pass
        elif cls == "character" and f:
            # ch_effect 等是特效槽位（例如黑板上的照片），不是正在说话的立绘。
            if name.lower().startswith("ch_") or "effect" in name.lower():
                continue
            if cfg.get("char_must_be_stand") and not assets.is_character(f):
                # 千恋：有些 character 其实是 cutin 道具图（如 EV703_cutin.PNG），没有 .stand
                if assets.is_image(f):
                    cutin = f.rsplit(".", 1)[0]
                    state["cgimg"] = cutin.lower()
                    refs["image_cg"].add(state["cgimg"])
                    cgimg_seen = True
                continue
            # 只有 showmode==3 才是本句正在显示的角色（与远古转换器一致）；
            # showmode 0 的角色不能进入候选，否则会拿旧角色冒充。
            if obj.get("showmode") == 3 and f:
                base = f.rsplit(".", 1)[0]
                q = [f"{k}={opts[k]}" for k in ("dress", "pose", "face") if opts.get(k)]
                key = base + ("?" + "&".join(q) if q else "")
                # 剧情立绘缩放来自 zpos（camera Z）。character 类在 envinit.tjs 里
                # 是 zorderZoom:true + cameraMode:true；LLJ 的 zpos 正方向是远离镜头：
                # scale% = 100 * 300 / (300 + zpos)。zpos=+33.333 -> 90%。
                z = 100
                act = obj.get("action")
                if isinstance(act, list):
                    zpos = None
                    for item in act:
                        if (isinstance(item, list) and len(item) >= 2 and item[0] == "zpos"
                                and isinstance(item[1], (int, float))):
                            zpos = item[1]
                    if zpos is not None and zpos < 299:
                        sg = cfg.get("zpos_sign", 1)
                        z = int(round(100.0 * 300.0 / (300.0 + sg * zpos)))
                        z = max(50, min(200, z))
                if z != 100:
                    key += ("&" if "?" in key else "?") + f"zoom={z}"
                # 注：zl = 100*300/(300 + zpos_sign*zpos)
                visible[name] = key
                st = state.setdefault("char_order", {})
                st.setdefault(name, len(st))
                refs["char"].add(base)
                refs["char_ref"].add(key)
            # showmode 0：本句不显示，忽略
        elif cls in ("event", "event2") and f:
            if "画面_" in f:
                flash = flash or "白" in f
            elif assets.is_cg(f):
                # 不透明 CG：作为整页大图
                state["cg"] = os.path.splitext(f)[0].lower()
                state["cgimg"] = ""
                refs["cg"].add(state["cg"])
                cg_seen = True
            elif assets.is_image(f):
                # 透明道具/特效图：记进 cgimg，播放器叠在背景上（KAG 里 ev 可以保留背景）
                state["cgimg"] = os.path.splitext(f)[0].lower()
                refs["image_cg"].add(state["cgimg"])
                cgimg_seen = True
            else:
                state["cg"] = ""
                state["cgimg"] = ""
        elif cls in ("centerlayer", "sdlayer", "topcenterlayer", "bottomcenterlayer") and f:
            low = os.path.splitext(f)[0].lower()
            if low.startswith("sd"):
                # 两个 SD 可同时在場（场景里常同时放两人）：按对象名记槽位，保留最近两个
                slots = state.setdefault("sd_slots", {})
                slots[name] = low
                recent = [v for _, v in sorted(slots.items(), key=lambda kv: kv[0]) if v]
                recent = [v for v in recent]
                if len(recent) >= 2:
                    state["sd_base"], state["sd"] = recent[0], recent[1]
                else:
                    state["sd_base"], state["sd"] = "", recent[0] if recent else ""
                refs["sd"].add(low)
            elif assets.is_cg(f):
                state["cg"] = low
                state["cgimg"] = ""
                refs["cg"].add(low)
                cg_seen = True
            elif assets.is_image(f):
                state["cgimg"] = low
                refs["image_cg"].add(low)
                cgimg_seen = True
        elif cls == "msgwin" and name == "face" and f:
            shown_face = {"base": f.rsplit(".", 1)[0], "face": str(opts.get("face") or "")}
            refs["face_layers"].add(f.rsplit(".", 1)[0])
        elif cls == "character" and not f:
            # 无 redraw：本句不显示，忽略
            pass
        elif cls not in NON_EFFECT_CLASSES and f:
            # 特效立绘（cutin 等）：用 image/ 下的图
            if assets.is_image(f):
                cutin = f.split(".")[0]
                state["cgimg"] = cutin.lower()
                refs["image_cg"].add(state["cgimg"])
                cgimg_seen = True
    # 保存白层可见状态；本页从不可见变可见时才输出 f。
    if has_data:
        state["white_visible"] = white_visible
    flash = white_visible and not prev_white
    # 本句对象表完整但没有任何 CG/叠加图对象：清空，避免上一幕 CG 串页。
    if has_data:
        if not cg_seen:
            state["cg"] = ""
        if not cgimg_seen:
            state["cgimg"] = ""
    state["chars"] = visible
    # ANOTHER VIEW：本句完整对象表里出现 bar 显示 → 开；有 bar 隐藏记录 → 关；
    # 对象表完整却完全没有 bar 对象 → 也关（与 CG 清除同一规则，避免串页）。
    if has_data:
        if av is True:
            state["av"] = True
        elif bar_hidden or av is None:
            state["av"] = False
    return blur, flash, effect, shown_face, cutin


def build_chars(state, preferred=""):
    """当前页显示的立绘（与远古转换器 process_characters 同逻辑）。

    state["chars"] 只包含本快照 showmode==3 的角色（真正在显示的）。
    1) 说话人的 .stand 名（tb[2][0].name）命中 → 用它；
    2) 否则沿用最近一次命中的说话人的角色（ref_base）；
    3) 否则列表第一个；
    4) 一个都没有 → 空字符串（播放器清空立绘）。
    """
    seq = (state.get("char_order") if state.get("char_order") else None) or state.get("char_seq") or {}
    items = sorted(state["chars"].items(), key=lambda kv: seq.get(kv[0], 0))
    chars = [v for _, v in items]
    face = state.get("face")
    if face and chars:
        new = []
        for c in chars:
            if c.split("?")[0] == face["base"]:
                parts = c.split("?", 1)
                q = {}
                if len(parts) > 1:
                    for kv in parts[1].split("&"):
                        if "=" in kv:
                            k, v = kv.split("=", 1)
                            q[k] = v
                q["face"] = face["face"]
                s = "&".join(f"{k}={q[k]}" for k in ("dress", "pose", "face", "zoom") if q.get(k))
                new.append(face["base"] + ("?" + s if s else ""))
            else:
                new.append(c)
        chars = new
    if not chars:
        return ""
    if preferred:
        for c in chars:
            if c.split("?")[0] == preferred:
                state["ref_base"] = preferred
                return c
    ref = state.get("ref_base")
    if ref:
        for c in chars:
            if c.split("?")[0] == ref:
                return c
    return chars[0]


# ------------------------------------------------------------------ 章节
def load_chapter_titles():
    """章节标题表。chapter_source=scenelist 读 sl.json；否则读 scnchartdata.tjs 的 captions。"""
    if C.CFG.get("chapter_source") == "scenelist":
        p = os.path.join(C.OUT, "剧本json", "sl.json")
        if not os.path.exists(p):
            return {}
        d = json.load(open(p, encoding="utf-8"))
        out = {}
        for x in d.get("list") or []:
            st = (x.get("storage") or "")
            t = (x.get("title") or "").strip()
            if st and t:
                out.setdefault(st, t)
        return out
    p = C.CFG.get("chart_data")
    if not p or not os.path.exists(p):
        return {}
    raw = open(p, "rb").read()
    # LLJ 的 scnchartdata.tjs 是 UTF-16LE（带 BOM），不是 UTF-8
    if raw[:2] == bytes([255, 254]) or raw[:2] == bytes([254, 255]):
        s = raw.decode("utf-16")
    else:
        try:
            s = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            s = raw.decode("utf-8", "ignore")
    i = s.find('"captions"')
    j = s.find('"chain"', i)
    seg = s[i:j] if i >= 0 and j > i else ""
    out = {}
    for m in re.finditer(r'"([^"]+)"\s*=>\s*\(const\)\s*\[\s*"([^"]+)"', seg):
        out[m.group(1)] = m.group(2)
    return out


# ------------------------------------------------------------------ 转换
def convert_script(json_path, base, cfg, assets, chapter_titles):
    with open(json_path, encoding="utf-8") as f:
        d = json.load(f)
    scenes = d.get("scenes", [])
    refs = {"bg": set(), "cg": set(), "sd": set(), "char": set(), "char_ref": set(),
            "speaker": set(), "face_layers": set(), "image_cg": set()}
    entries = []
    label_to_id = {}
    scene_meta = {}
    chapter_meta = []
    select_meta = []
    cur_id = 1
    state = {"bg": "", "cg": "", "cgimg": "", "sd": "", "sd_base": "", "chars": {},
             "char_seq": {}, "_seq": 0, "ref_base": "", "face": None, "date": None,
             "av": False}
    if cfg.get("char_must_be_stand"):
        # 千恋：立绘按对象名首次出现的顺序叠加（不依赖 VM action 的序号）
        state["char_order"] = {}
    ui_bg = cfg["ui_bg"]
    storage = base + ".ks"

    def first_scnchart():
        for sc0 in scenes:
            for tb0 in sc0.get("texts") or []:
                if not isinstance(tb0, list):
                    continue
                sp0, tx0, _ = read_text(tb0, cfg)
                if not tx0 and not sp0:
                    continue
                oi = cfg.get("obj_index", 4)
                od0 = tb0[oi] if len(tb0) > oi and isinstance(tb0[oi], dict) else {}
                return od0.get("scnchart") or ""
        return ""

    if cfg.get("chapter_source") == "scenelist":
        # 千恋：scenelist.scn（反编译为 <OUT>/剧本json/sl.json）里 storage → 标题
        chapter_title = chapter_titles.get(storage, "")
        if chapter_title:
            chapter_title = "[" + re.sub(
                r"chapter", "CHAPTER", chapter_title.replace("　", " "), flags=re.I) + "]"
            if not chapter_title.endswith("]"):
                chapter_title += "]"
    else:
        chapter_title = chapter_titles.get(first_scnchart(), "")
    if chapter_title:
        chapter_title = chapter_title.replace("【", "[").replace("】", "]")
        chapter_title = re.sub(r"chapter", "CHAPTER", chapter_title.replace("　", " "),
                               flags=re.I)
        if not chapter_title.startswith("["):
            chapter_title = "[" + chapter_title + "]"
    chapter_done = False
    select_last_page = None      # 上一个选项页（用于识别重复的二次选择）

    # 分支写法：*X_sel（0 页）→ *dummyselectN → 分支场景，各分支读完后汇合到 *Ycom。
    # 合并后的页表是线性排的，所以分支场景尾页必须直接跳到 Ycom 的第一页。
    # 这里只做静态分析，页号等所有场景排完后再填（scene_meta[label]["merge_to"]）。
    idx_of = {sc.get("label", ""): i for i, sc in enumerate(scenes)}

    def _next1(sc):
        nx = [n for n in (sc.get("nexts") or []) if isinstance(n, dict) and not n.get("eval")]
        if sc.get("selects") or not nx:
            return None
        tg = {n.get("target") for n in nx}
        return next(iter(tg)) if len(tg) == 1 else None

    def _first_content(start_idx):
        """沿 0 页跳转链走到第一个有文本的场景；遇到选项/多出口返回 None。"""
        k, seen = start_idx, set()
        while k is not None and k not in seen:
            seen.add(k)
            sc2 = scenes[k]
            if sc2.get("texts"):
                return k
            k = idx_of.get(_next1(sc2)) if _next1(sc2) else None
        return None

    branch_merge = []      # (分支场景标签, 汇合场景标签)
    for i, sc in enumerate(scenes):
        tgt = _next1(sc)
        if not tgt or sc.get("texts") or sc.get("selects"):
            continue
        dsc = scenes[idx_of.get(tgt, -1)] if tgt in idx_of else None
        if dsc is None or dsc.get("texts") or not dsc.get("selects"):
            continue
        for sel in dsc["selects"]:
            b = _first_content(idx_of.get(sel.get("target"), -1) if sel.get("target") in idx_of else None)
            if b is None:
                continue
            bsc = scenes[b]
            nxt = _next1(bsc)
            if not nxt:
                continue
            m = _first_content(idx_of.get(nxt, -1) if nxt in idx_of else None)
            if m is None or m == b:
                continue
            msc = scenes[m]
            if not (msc.get("label", "") or "").endswith("com"):
                continue
            branch_merge.append((bsc.get("label", ""), msc.get("label", "")))

    for scene in scenes:
        label = scene.get("label", "") or ""
        insert_start = cur_id        # 插页从这里开始
        first_select_page = None
        start = cur_id
        last_date = None
        story_start = None           # 本场景第一张真正的对白页（选项跳到这里）
        if chapter_title and not chapter_done and (scene.get("texts") or []):
            chapter_bg = cfg["chapter_bg"]
            refs["bg"].add(chapter_bg)
            entries.append({"t": chapter_title, "b": chapter_bg})
            chapter_meta.append({"title": chapter_title, "page": cur_id})
            if label and label not in label_to_id:
                label_to_id[label] = cur_id
            cur_id += 1
            chapter_done = True

        for tb in scene.get("texts") or []:
            if not isinstance(tb, list):
                continue
            speaker, text, fs = read_text(tb, cfg)
            # tb[2] = [{"name": ".stand 角色名（日文）", "voice": ...}]
            pref = ""
            if len(tb) > 2 and isinstance(tb[2], list) and tb[2]                     and isinstance(tb[2][0], dict):
                pref = tb[2][0].get("name") or ""
            oi = cfg.get("obj_index", 4)
            objd = tb[oi] if len(tb) > oi and isinstance(tb[oi], dict) else {}
            sd = objd.get("showdate") or {}
            date = str(sd["date"]) if sd.get("nowShow") == 1 and sd.get("date") else None
            if date and date != last_date:
                # 日期页会变成一张空白对白页；已按要求不再插入（不占页号）
                last_date = date
                state["date"] = date
            blur, flash, effect, shown_face, cutin = apply_objects(objd, state, refs, assets)
            if shown_face:
                state["face"] = shown_face
            if not text and not speaker:
                continue
            if story_start is None:
                story_start = cur_id
            chosen = build_chars(state, pref)
            e = {"t": text, "b": state["bg"] or ui_bg, "c": chosen,
                 "cg": state["cg"], "cgimg": state["cgimg"],
                 "sd": state["sd"], "sd0": state["sd_base"] if state["sd_base"] != state["sd"] else ""}
            if state.get("av"):
                e["av"] = True
            if speaker:
                e["s"] = speaker
                refs["speaker"].add(speaker)
            if fs is not None:
                e["fs"] = fs
            if blur:
                e["blur"] = True
            if effect:
                e["e"] = True
            if flash:
                e["f"] = True
            entries.append({k: v for k, v in e.items() if v not in ("", None, False)})
            if label and label not in label_to_id:
                label_to_id[label] = story_start
            cur_id += 1

        sels = scene.get("selects") or []
        # 同一批选项紧随前一个选项页（中间只有空场景，如 dummyselect1 → dummyselect2）时，
        # 只保留第一个选项页，第二个并入其跳转
        if sels and select_last_page is not None and cur_id - select_last_page <= 1:
            prev_sel = select_meta[-1] if select_meta else None
            if prev_sel and [(o["text"], o["target"]) for o in prev_sel["options"]] ==                     [(pick_select_text(x, cfg), x.get("target") or "") for x in sels[:5]]:
                sels = []
        first_select_page = None
        inline_sels = []
        if sels:
            opt = {"co": True, "b": state["bg"] or ui_bg, "c": build_chars(state),
                   "cg": state["cg"], "cgimg": state["cgimg"],
                 "sd": state["sd"], "sd0": state["sd_base"] if state["sd_base"] != state["sd"] else ""}
            if state.get("av"):
                opt["av"] = True
            opts_meta = []
            for idx, sel in enumerate(sels[:5], 1):
                text = pick_select_text(sel, cfg)
                opt[f"c{idx}"] = text
                opt[f"c{idx}t"] = sel.get("target") or ""
                opts_meta.append({"text": text, "target": sel.get("target") or "",
                                  "exp": sel.get("exp") or "", "eval": sel.get("eval") or ""})
            opt_n = len(entries)
            entries.append({k: v for k, v in opt.items() if v not in ("", None, False)})
            first_select_page = first_select_page or cur_id
            select_last_page = cur_id
            if label and label not in label_to_id:
                label_to_id[label] = cur_id
            select_meta.append({"page": cur_id, "scene": label, "options": opts_meta,
                                "after_page": story_start,
                                "nexts": [n for n in (scene.get("nexts") or [])
                                          if isinstance(n, dict)]})
            seg_first = select_meta[-1]["after_page"] if select_meta[-1]["after_page"] else cur_id
            inline_sels.append({"page": cur_id, "first": seg_first})
            cur_id += 1

        if label and label not in label_to_id:
            label_to_id[label] = story_start or cur_id
        for lab in list(label_to_id):
            if ":" in lab:
                label_to_id.setdefault(lab.split(":", 1)[0], label_to_id[lab])
        nexts = []
        for n in scene.get("nexts") or []:
            if isinstance(n, dict) and n.get("target"):
                nexts.append({"target": n["target"],
                              "storage": n.get("storage") or "",
                              "eval": n.get("eval") or ""})
        sel_before = any(sm["page"] == first_select_page for sm in select_meta) if first_select_page else False
        if story_start is not None:
            start = story_start
        elif first_select_page is not None:
            start = first_select_page      # 只有选项的场景：从选项页算起
        elif select_meta and select_meta[-1]["scene"] == label:
            # 场景本身只有选项分支：从选项页的下一行读起
            start = select_meta[-1]["page"] + 1
        scene_meta[label] = {"start": start, "end": cur_id - 1, "nexts": nexts,
                             "has_select": bool(sels), "date": last_date,
                             "internal_selects": [s_ for s_ in inline_sels
                                                  if s_["first"] < s_["page"] <= cur_id - 1]}

    # 分支场景尾页 → 汇合场景（*Ycom）首页；合并后顺序里紧挨着 “选项之后的共用段”，记在选项页的
    # “arrive” 上，让选项本身直接落到分支页（分支读完接 arrive）。
    for blab, mlab in branch_merge:
        bs, ms = scene_meta.get(blab), scene_meta.get(mlab)
        if not bs or not ms:
            continue
        if ms["start"] > bs["end"]:
            bs["merge_to"] = ms["start"]     # 分支尾页 → 汇合场景首页（相对页号）
    out = {str(i): e for i, e in enumerate(entries, 1)}
    meta = {"labels": label_to_id, "scenes": scene_meta, "chapters": chapter_meta,
            "selects": select_meta, "chapter_title": chapter_title, "storage": storage}
    return out, meta, refs


def list_scripts(cfg):
    files = []
    for p in glob.glob(os.path.join(cfg["scn_dir"], "*.ks.scn")):
        base = os.path.basename(p)[:-7]
        if base in SKIP_SCN:
            continue
        files.append(base)
    order = {k: i for i, k in enumerate(C.ORDER)}
    files.sort(key=lambda b: (order.get(C.prefix_of(b), 999), b))
    return files


def run():
    cfg = C.CFG
    C.ensure(C.HANDHELD)
    assets = AssetIndex(cfg)
    chapters = load_chapter_titles()
    files = list_scripts(cfg)
    print(f"待转换剧本: {len(files)}  章节标题: {len(chapters)}")
    all_refs = {k: set() for k in ("bg", "cg", "sd", "char", "char_ref",
                                   "speaker", "face_layers", "image_cg")}
    total = 0
    missing = []
    for i, base in enumerate(files, 1):
        src = os.path.join(C.SCRIPTS_JSON, base + ".ks.json")
        if not os.path.exists(src):
            missing.append(base)
            continue
        out, meta, refs = convert_script(src, base, cfg, assets, chapters)
        json.dump(out, open(os.path.join(C.HANDHELD, base + ".json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        json.dump(meta, open(os.path.join(C.HANDHELD, base + ".map.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        for k in all_refs:
            all_refs[k] |= refs[k]
        total += len(out)
        if i % 10 == 0 or i == len(files):
            print(f"  {i}/{len(files)}  {base}: {len(out)} 页")
    if missing:
        print(f"!! 缺反编译 JSON: {len(missing)} -> {missing[:5]}")
    order = [b for b in files if os.path.exists(os.path.join(C.HANDHELD, b + ".json"))]
    json.dump(order, open(os.path.join(C.HANDHELD, "_order.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump({k: sorted(v) for k, v in all_refs.items()},
              open(os.path.join(C.HANDHELD, "_refs.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"转换完成: {len(files) - len(missing)} 剧本, {total} 页")
    print(f"引用: bg={len(all_refs['bg'])} cg={len(all_refs['cg'])}+image{len(all_refs['image_cg'])} "
          f"sd={len(all_refs['sd'])} char={len(all_refs['char'])} face_layers={len(all_refs['face_layers'])}")


if __name__ == "__main__":
    run()
