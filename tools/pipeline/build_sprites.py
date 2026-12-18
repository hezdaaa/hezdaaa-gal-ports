# -*- coding: utf-8 -*-
"""立绘 → char_data.txt + cimg/（手环实时拼装；通用基线，源自 LLJ 构建器）。

作品差异由 config.CFG 控制：
  sprite_target_w     全局标定：所有身体平均宽缩到多少 px（天使/千恋 300；LLJ 260，
                      播放器侧再乘 SPRITE_DISPLAY_FIX=300/260 还原）
  export_all_dresses  True=每个 pose 导出 info 中全部 dress（天使 .sinfo）；False=只导出剧本用到的
  pngquant_quality    cimg 的 pngquant 质量档（缺省 65-90）
  pngquant_nofs       True=加 --nofs（天使）
规则文件支持 .txt 文本表（sprites.parse_rule）与 .pbd（LLJ：TJS/4s0 或 KBAD100，见 pbd_decode / kbad_decode）。

输出格式与 DR 播放器的 character.js 完全一致：
  data[角色][pose编号] = {
    body:   {img,left,top,w,h,scale,name}
    bodies: {dress: {...同 body}}
    faces:  {face: {img,left,top,w,h}}
    face_map: {face: face}
    scale: 全局缩放
  }
face 的 left/top 是“画布坐标”，播放器再乘 scale 并相对 body.left/top 偏移。

做法：
  1. 每个 pose 块（<base>.txt）解析图层与画布；
  2. 身体 = _info.txt 中 dress → (diff1 主层 + diff2 腕差分) 合成；
  3. 表情 = _info.txt 中 face → base 层 + 该层所在组（layer_type 0）的全部同组图层
     （如 涙HL/頬）合成；只输出剧本引用到的表情；
  4. 全部按 min(1, TARGET_W / 身体宽) 统一缩放；
  5. 竖排对齐：身体 alpha 底部对齐屏幕底，顶部超过 -8px 再缩小以容纳。
"""
import os
import sys
import re
import json
import glob
import collections

import numpy as np
from PIL import Image

import tools  # noqa: E402
S = tools.sprites
import config as C  # noqa: E402
try:  # LLJ 补丁版立绘规则：.pbd（TJS/4s0 或 KBAD100）
    from pbd_decode import decode_pbd
    from kbad_decode import decode_kbad
except ImportError:  # 其他作品没有 .pbd 规则（文件在 tools/shared/ 下也可按路径加载）
    decode_pbd = decode_kbad = None

sys.stdout.reconfigure(encoding="utf-8")

SCR_W, SCR_H = 336, 480
BODY_MAX_W = 280          # 单立绘最大宽（文件像素；播放器按 300/280 放大显示）
TARGET_TOP = -8           # 身体顶端最低允许位置
TARGET_BOTTOM_GAP = 10    # 身体底端距屏幕底

KEEP_FACE_TYPES = (0,)    # 规则里 layer_type 0 = 主体层


def face_num(s):
    return str(s or "").strip().split("@")[0]


def collect_refs():
    """剧本里实际引用的 (角色 base, pose, face) 与角色清单。"""
    refs = json.load(open(os.path.join(C.HANDHELD, "_refs.json"), encoding="utf-8"))
    bases = set()
    for c in refs["char_ref"]:
        bases.add(c.split("?")[0])
    return refs, bases


def scan_usage():
    """剧本引用到的 face：[base] → {pose: set(face)}。"""
    use = collections.defaultdict(lambda: collections.defaultdict(set))
    for f in glob.glob(os.path.join(C.HANDHELD, "*.json")):
        if f.endswith((".map.json", "_refs.json", "_order.json")):
            continue
        for v in json.load(open(f, encoding="utf-8")).values():
            for ch in (v.get("c") or "").split(";"):
                if "?" not in ch:
                    continue
                base, q = ch.split("?", 1)
                d = dict(kv.split("=", 1) for kv in q.split("&") if "=" in kv)
                face = face_num(d.get("face"))
                if face:
                    use[base][str(d.get("pose") or "1")].add(face)
    return use


def scan_body_use():
    """剧本实际用到的 (pose, dress)：只导出这些身体，避免包里堆几百张没人看的差分。
    后日谈/立绘鉴赏额外需要 私服 pose1，统一强制保留。"""
    use = collections.defaultdict(set)
    for f in glob.glob(os.path.join(C.HANDHELD, "*.json")):
        if f.endswith((".map.json", "_refs.json", "_order.json")):
            continue
        for v in json.load(open(f, encoding="utf-8")).values():
            for ch in (v.get("c") or "").split(";"):
                if "?" not in ch:
                    continue
                base, q = ch.split("?", 1)
                d = dict(kv.split("=", 1) for kv in q.split("&") if "=" in kv)
                use[base].add((str(d.get("pose") or "1"), d.get("dress") or ""))
    return use


def parse_rule_file(path):
    """llj 的规则是 .pbd（TJS/4s0，patch 后为 KBAD100）；其余作品仍是 tab 文本。"""
    if path.lower().endswith(".pbd"):
        with open(path, "rb") as fh:
            head = fh.read(8)
        if head.startswith(b"KBAD100\0"):
            root = decode_kbad(path)
        else:
            root = decode_pbd(path)
        W, H = int(root[0]["width"]), int(root[0]["height"])
        rows = []
        for r in root[1:]:
            rows.append({
                "layer_type": int(r.get("layer_type", 0)),
                "name": r.get("name") or "",
                "left": int(r.get("left", 0)), "top": int(r.get("top", 0)),
                "w": int(r.get("width", 0)), "h": int(r.get("height", 0)),
                "type": int(r.get("type", 0)), "opacity": int(r.get("opacity", 255)),
                "visible": int(r.get("visible", 0)),
                "layer_id": int(r["layer_id"]),
                "group": str(r.get("group_layer_id") or ""),
            })
        return W, H, {r["layer_id"]: r for r in rows}, rows
    return S.parse_rule(path)


class Builder:
    def __init__(self, out_img):
        self.out_img = out_img
        self.fg = C.CFG["fg_dir"]
        self.pu = S.PathUtil(self.fg)
        self.use = scan_usage()
        self.char_dir = self._find_char_dirs()

    def _find_char_dirs(self):
        """角色 stand 目录：<N>角色名/ 或顶层。"""
        dirs = {}
        for e in sorted(os.listdir(self.fg)):
            p = os.path.join(self.fg, e)
            if os.path.isdir(p):
                name = re.sub(r"^[０-９0-9]+", "", e).strip()
                dirs[name] = p
        dirs[""] = self.fg
        return dirs

    def layer_path(self, char_dir, base, lid):
        for d in (char_dir, self.fg, os.path.join(self.fg, "演出素材"),
                  os.path.join(self.fg, "裸加工")):
            for name in (f"{base}_0_{lid}", f"{base}_{lid}"):
                for ext in (".png", ".tlg"):
                    p = os.path.join(d, name + ext)
                    if os.path.exists(p):
                        return p
        return None

    def find_rule_info(self, char_dir, base):
        """规则/信息文件可能在角色子目录或 fgimage 顶层。
        旧格式：<base>_info.txt；天使（新引擎）：<base>.sinfo。"""
        rule = info = None
        for d in (char_dir, self.fg, os.path.join(self.fg, "fgimage"),
                  os.path.join(self.fg, "演出素材"),
                  os.path.join(self.fg, "fgimage", "演出素材")):
            if rule is None:
                # 天使的图层 png 是 {base}_0_{lid}.png（半分辨率），必须配 {base}_0.txt；
                # 若先取 {base}.txt（全分辨率），坐标会差 2 倍。
                for cand in (base + ".pbd", base + "_0.txt", base + ".txt"):
                    if os.path.exists(os.path.join(d, cand)):
                        rule = os.path.join(d, cand)
                        break
            if info is None:
                for cand in (base + "_info.txt", base + ".sinfo"):
                    if os.path.exists(os.path.join(d, cand)):
                        info = os.path.join(d, cand)
                        break
        return rule, info

    # ---------------- 单个角色 ----------------
    def build_char(self, char):
        """解析 .stand 的所有块（每个块一个规则表）。

        真正的手环 pose 号来自 dress 的 diff 编号：diff1/diff2 在 a 块、diff3 在 b 块，
        剧本引用 pose=1/2/3 时必须分别取对应块，不能按块下标当 pose。
        """
        stand = os.path.join(self.fg, char + ".stand")
        blocks = S.read_stand(stand) if os.path.exists(stand) else [(char + "a", 0, 0)]
        char_dir = self.char_dir.get(char) or self.fg
        if not os.path.exists(os.path.join(char_dir, blocks[0][0] + ".txt")):
            char_dir = self.fg
        parsed = []
        for (base, _xo, _yo) in blocks:
            rule, info = self.find_rule_info(char_dir, base)
            if rule and not info:
                r2, i2 = self.find_rule_info(char_dir, "face" + base)
                if i2:
                    info = i2
                if not rule and r2:
                    rule = r2
            if not rule:
                continue
            W, H, layers, rows = parse_rule_file(rule)
            if not layers:
                continue
            name_idx = S.build_name_index(layers)
            if info:
                face_map_raw, dress_map = S.parse_info(info)
            else:
                # 路人角色没有 .sinfo：从规则表反推（身体 + 数字命名表情）
                face_map_raw, dress_map = synth_info(rows)
            face_map_raw = normalize_face_map(face_map_raw)
            groups = collections.defaultdict(list)
            for r in rows:
                if r["layer_type"] == 0 and r["group"]:
                    groups[int(r["group"])].append(r["layer_id"])
            by_norm = collections.defaultdict(list)
            for r in rows:
                if r["layer_type"] == 0 and r["w"] > 0:
                    by_norm[S.norm_name(r["name"])].append(r["layer_id"])
            for r in rows:
                if r["layer_type"] == 2:
                    groups.setdefault(r["layer_id"], [])
                    for m in by_norm.get(S.norm_name(r["name"]), []):
                        if m not in groups[r["layer_id"]]:
                            groups[r["layer_id"]].append(m)
            group_of = {}
            for pass_type in (0, 2):
                for g, members in groups.items():
                    ids = {g} | set(members)
                    if not any(layers[x]["layer_type"] == pass_type for x in ids):
                        continue
                    members = sorted(ids, key=lambda x: layers[x]["layer_id"])
                    for lid in members:
                        if layers[lid]["layer_type"] == pass_type:
                            group_of[lid] = members
            parsed.append({"base": base, "W": W, "H": H, "layers": layers, "rule": rule,
                           "name_idx": name_idx, "face_raw": face_map_raw,
                           "dress": dress_map, "group_of": group_of,
                           "char_dir": char_dir, "synth": not bool(info)})
        if not parsed:
            return None
        poses = set()
        for b in parsed:
            for diffs in b["dress"].values():
                for k in diffs:
                    if str(k).isdigit():
                        poses.add(int(k))
        if not poses:
            poses = {1}
        pose_block = {}
        for pnum in poses:
            counts = [sum(1 for diffs in b["dress"].values() if str(pnum) in diffs)
                      for b in parsed]
            best = max(range(len(parsed)), key=lambda i: (counts[i], -i))
            pose_block[pnum] = best
        return {"blocks": parsed, "poses": sorted(poses), "pose_block": pose_block,
                "synth": any(b.get("synth") for b in parsed)}

    def layers_for_face(self, pose, face):
        """表情层解析。

        `.sinfo` 的 face 行是“组/层”，但层名里的 `_`、`/`、全角 `／`
        在不同文件里混用（如 `18苦笑い_困り笑い` 实际叫 `18苦笑い/困り笑い`），
        比较前必须统一；否则精确匹配失败会退到同组第一张，多个表情变成同一张脸。
        """
        names = pose["face_raw"].get(face)
        if not names:
            return []
        out = []

        def fkey(s):
            s = re.sub(r"[\s　]+", "", str(s or ""))
            return s.replace("_", "/").replace("／", "/")

        group_rows = {lid: l for lid, l in pose["layers"].items()
                      if l.get("layer_type", 0) == 2}

        def resolve_one(n):
            parts = [x for x in str(n).split("/") if x.strip()]
            if not parts:
                return []
            # 定义路径可能写成“组/层”，也可能层名自身含 `/`；从长到短逐段尝试。
            cands = ["/".join(parts[i:]) for i in range(len(parts))]

            # 1) 在定义涉及的组内按层名精确匹配
            gids = []
            for p in parts:
                for gid, l in group_rows.items():
                    if fkey(l.get("name")) == fkey(p) and gid not in gids:
                        gids.insert(0, gid)
            for gid in gids:
                members = [m for m in pose["group_of"].get(gid, [])
                           if pose["layers"].get(m, {}).get("layer_type", 0) == 0]
                for cn in cands:
                    ex = [m for m in members
                          if fkey(pose["layers"][m]["name"]) == fkey(cn)]
                    if ex:
                        return ex[:1]

            # 2) 全局精确层名
            for cn in cands:
                ex = [lid for lid, l in pose["layers"].items()
                      if l.get("layer_type", 0) == 0 and l.get("w", 0) > 0
                      and fkey(l["name"]) == fkey(cn)]
                if ex:
                    return ex[:1]

            # 3) 独立层（頬、涙 HL 等）
            for cn in cands:
                ex = [lid for lid, l in pose["layers"].items()
                      if l.get("layer_type", 0) != 2 and l.get("w", 0) > 0
                      and fkey(l["name"]) == fkey(cn)]
                if ex:
                    return ex[:1]
            return []

        synth = bool(pose.get("synth"))
        synth_group = None
        for n in names:
            picked = resolve_one(n)
            if not picked:
                continue
            if synth:
                g = str(pose["layers"][picked[0]].get("group") or "")
                if synth_group is None:
                    synth_group = g
                    out.extend(picked)
                elif g == synth_group and g:
                    # 合成角色的同组数字层是备选表情（如 7A/7B/7C），只取第一张
                    break
                else:
                    out.extend(picked)
            else:
                out.extend(picked)

        # 注意：追加表情本身就是完整的眼/嘴差分（皮肤在身体图上），
        # 不要再垫 face=01 的基础脸，否则会出现两套眼睛/双脸。
        # 同名图层（如耳有り/耳無し两套 base）只留第一张，避免叠出双脸
        uniq, seen = [], set()
        for lid in out:
            nm = (pose["layers"][lid].get("name") or "").strip()
            if nm in seen:
                continue
            seen.add(nm)
            uniq.append(lid)
        return uniq

    def layers_for_dress(self, pose, dress, pose_num):
        """同一 dress 下不同 diff 是**互斥的完整身体变体**（文档 §7.2），
        pose=N 取 diff N，没有就取最后一个 diff；绝不能把多个 diff 叠在一起。"""
        diffs = pose["dress"].get(dress)
        if not diffs:
            return [], ""
        key = str(pose_num) if pose_num is not None and str(pose_num) in diffs else             sorted(diffs, key=lambda x: int(x) if str(x).isdigit() else 0)[-1]
        lids = []
        for n in diffs.get(key, []):
            lids += S.find_layer(pose["name_idx"], n)
        lids = list(dict.fromkeys(lids))
        label = ""
        # 身体中心 = diff1 主层（腕差分 diff2 与它同尺寸）
        main = None
        for n in diffs.get("1", []):
            for lid in S.find_layer(pose["name_idx"], n):
                l = pose["layers"][lid]
                if l["w"] > 0:
                    if main is None or l["w"] * l["h"] < main["w"] * main["h"]:
                        main = l
        return lids, label


def save_cimg_png(im, path):
    """cimg 用 255 色调色板 PNG：逐索引 alpha 保留软边，体积约为 RGBA 的 1/4~1/3。"""
    try:
        q = im.quantize(colors=255, method=Image.FASTOCTREE)
        q.save(path, "PNG", optimize=True)
    except Exception:
        im.save(path, "PNG", optimize=True)


def normalize_face_map(fm):
    """天使的 face id 带条件后缀（01@!〇* 等），剧本引用的是前面的纯编号。
    归一化到编号并把同名表情层去重。"""
    out = collections.defaultdict(list)
    for k, names in fm.items():
        nk = str(k).split("@", 1)[0].strip()
        if not nk:
            continue
        for n in names:
            if n not in out[nk]:
                out[nk].append(n)
    return out


def synth_info(rows):
    """没有 .sinfo 的路人角色：从规则表反推 私服 身体 + 表情编号。
    表情组（名称含“表情”）里以数字开头的层名就是剧本的 face id；
    没有数字命名时，用表情组第一层作为默认脸（后续请求的表情都落到这张）。"""
    faces = collections.defaultdict(list)
    dress = collections.defaultdict(lambda: collections.defaultdict(list))
    body = max((r for r in rows if r["layer_type"] == 0 and r["w"] > 0
                and not r["group"]), key=lambda r: r["w"] * r["h"], default=None)
    if body:
        dress["私服"]["1"].append(body["name"])
    group_name = {str(r["layer_id"]): (r["name"] or "").strip()
                  for r in rows if r["layer_type"] == 2}
    expr_gid = next((str(r["layer_id"]) for r in rows
                     if r["layer_type"] == 2 and "表情" in (r["name"] or "")), None)
    if expr_gid is None and group_name:
        # 没标“表情”就取成员最多的组
        cnt = collections.Counter(str(r["group"]) for r in rows
                                  if r["layer_type"] == 0 and r["w"] > 0 and r["group"])
        if cnt:
            expr_gid = cnt.most_common(1)[0][0]
    members = [r for r in rows if r["layer_type"] == 0 and r["w"] > 0
               and str(r["group"]) == expr_gid]
    numeric = []
    for r in members:
        m = re.match(r"^\s*(\d{1,2})(?!\d)", r["name"] or "")
        if m:
            numeric.append((int(m.group(1)), r["name"]))
    if numeric and expr_gid in group_name:
        gname = group_name[expr_gid]
        for fid, name in numeric:
            faces[f"{fid:02d}"].append(f"{gname}/{name}")
        # 其他组里数字命名的追加层（如追加/26）也补进表情编号
        for r in rows:
            if r["layer_type"] != 0 or r["w"] <= 0 or not r["group"]:
                continue
            g = str(r["group"])
            if g == expr_gid or g not in group_name:
                continue
            m = re.match(r"^\s*(\d{1,2})(?!\d)", r["name"] or "")
            if m:
                faces.setdefault(f"{int(m.group(1)):02d}", []).append(
                    f"{group_name[g]}/{r['name']}")
    elif members and expr_gid in group_name:
        faces["01"].append(f"{group_name[expr_gid]}/{members[0]['name']}")
    return faces, dress


def save_rgba_png(arr_bgra, path):
    im = Image.fromarray(S.bgra_to_rgba(arr_bgra), "RGBA")
    im = im.quantize(colors=255, method=Image.FASTOCTREE) if im.width * im.height > 200 * 200 else im
    try:
        im.save(path, optimize=True)
    except Exception:
        Image.fromarray(S.bgra_to_rgba(arr_bgra), "RGBA").save(path, optimize=True)


def compose_layers(pose, lids, cdir_png, reduced, sort_alpha=True):
    """lids → (bgra, left, top)，坐标按 reduced 比例换算回原画布。"""
    items = []
    for lid in lids:
        l = pose["layers"].get(lid)
        if not l:
            continue
        p = pose["png"][lid]
        if not p:
            continue
        im = S.load_layer(p, 1)      # 始终全分辨率：缩小解码会把内容裁掉
        if im is None:
            continue
        op = int(l.get("opacity", 255))
        if op != 255:
            im = im.copy()
            im[..., 3] = (im[..., 3].astype(np.float32) * op / 255).astype(np.uint8)
        s_ = 1.0
        items.append((im, int(round(l["left"] * s_)), int(round(l["top"] * s_))))
    if not items:
        return None, 0, 0
    if sort_alpha:
        # 文档 §7.3：按 alpha 总量从大到小画（大面积底层先画，差分后叠）
        items.sort(key=lambda t: int(t[0][..., 3].sum()), reverse=True)
    return S.compose_bgra(items)


def body_block(blocks, pose_block, pnum, dress):
    """pose 号对应的身体块：优先取该 pose 的主块，缺失时跨块找。"""
    prim = blocks[pose_block[pnum]]
    if dress in prim["dress"] and str(pnum) in prim["dress"][dress]:
        return prim
    for b in blocks:
        if dress in b["dress"] and str(pnum) in b["dress"][dress]:
            return b
    return None


def dresses_for(blocks, pose_block, pnum):
    """该 pose 下有实体身图的全部 dress（保持稳定顺序）。"""
    out, seen = [], set()
    for b in [blocks[pose_block[pnum]]] + blocks:
        for d in b["dress"]:
            if d in seen:
                continue
            if body_block(blocks, pose_block, pnum, d) is not None:
                out.append(d)
                seen.add(d)
    return out


def body_widths(B, info):
    """该角色全部 pose×dress 的身体宽度（画布像素），用于全局缩放标定。"""
    blocks, poses, pose_block = info["blocks"], info["poses"], info["pose_block"]
    widths = []
    for pnum in poses:
        for d in dresses_for(blocks, pose_block, pnum):
            b = body_block(blocks, pose_block, pnum, d)
            lids, _ = B.layers_for_dress(b, d, pnum)
            rects = [b["layers"][lid] for lid in lids if b["layers"][lid]["w"] > 0]
            if rects:
                x0 = min(r["left"] for r in rects)
                x1 = max(r["left"] + r["w"] for r in rects)
                widths.append(x1 - x0)
    return widths


# 各角色身体底部相对画布底部的偏移（原作用 leveloffset/yoffset 做下缘对齐，
# 这里直接用“alpha 底边对齐屏幕下缘”，统一处理）
def main():
    C.ensure(os.path.join(C.SRC_COMMON, "cimg"))
    out_img = os.path.join(C.SRC_COMMON, "cimg")
    # 清掉旧产物（命名/pose 规则变过，避免残留文件占包体）
    for f in os.listdir(out_img):
        fp = os.path.join(out_img, f)
        if os.path.isfile(fp):
            os.remove(fp)
    B = Builder(out_img)
    BODY_USE = scan_body_use()
    refs = json.load(open(os.path.join(C.HANDHELD, "_refs.json"), encoding="utf-8"))
    chars = [c for c in refs["char"] if not c.endswith("cutin")]

    # ---- 全局尺寸标定（用户规则）：所有角色、所有 pose×dress 的身体宽度取平均，
    #      平均宽缩放到 300px，得到的倍率对每一张立绘同比例应用（不再按角色分别标定）。
    infos = []
    all_widths = []
    for char in chars:
        info = B.build_char(char)
        if not info:
            print(f"!! 模板缺失: {char}")
            continue
        infos.append((char, info))
        all_widths.extend(body_widths(B, info))
    avg_w = (sum(all_widths) / len(all_widths)) if all_widths else 1000.0
    gscale = float(C.CFG.get("sprite_target_w", 260.0)) / avg_w
    print(f"立绘全局标定: {len(all_widths)} 张身体, 平均宽 {avg_w:.1f}px "
          f"→ scale={gscale:.4f}（全部角色统一）")

    data = {}
    for char, info in infos:
        blocks, poses, pose_block = info["blocks"], info["poses"], info["pose_block"]
        for b in blocks:
            b["png"] = {lid: B.layer_path(b["char_dir"], b["base"], lid)
                        for lid in b["layers"]}
        use = B.use.get(char, {})

        char_out = {}
        face_cache = {}
        for pnum in poses:
            fb = blocks[pose_block[pnum]]          # 表情/默认衣物以该 pose 的主块为准
            used = set()
            for pn, fs in use.items():
                if str(pn) == str(pnum):
                    used |= fs
            if not used and pnum == poses[0]:
                used = {f for f in ("01", "1") if f in fb["face_raw"]}
            if str(pnum) == "1":
                # 后日谈/鉴赏固定用 face=01
                for f0 in ("01", "1"):
                    if f0 in fb["face_raw"]:
                        used.add(f0)

            bodies = {}
            need_dresses = {str(ps[1]) for ps in BODY_USE.get(char, set()) if str(ps[0]) == str(pnum)}                 if not C.CFG.get("export_all_dresses") else None
            for dress in dresses_for(blocks, pose_block, pnum):
                # export_all_dresses=True（天使）：每个 pose 导出 .sinfo 定义的全部服装，各姿势服装数量一致；
                # False（LLJ/千恋）：只导出剧本实际引用的 (pose, dress)，避免包里堆没人看的差分。
                if need_dresses is not None and dress not in need_dresses                         and not (str(pnum) == "1" and dress in ("私服",)):
                    continue
                b = body_block(blocks, pose_block, pnum, dress)
                if b is None:
                    continue
                lids, _ = B.layers_for_dress(b, dress, pnum)
                body, bl, bt = compose_layers(b, lids, None, 1)
                if body is None:
                    continue
                rects = [b["layers"][lid] for lid in lids if b["layers"][lid]["w"] > 0]
                if rects:
                    x0 = min(r["left"] for r in rects); y0 = min(r["top"] for r in rects)
                    x1 = max(r["left"] + r["w"] for r in rects); y1 = max(r["top"] + r["h"] for r in rects)
                else:
                    x0, y0, x1, y1 = bl, bt, bl + body.shape[1], bt + body.shape[0]
                body_c = body[y0 - bt:y1 - bt, x0 - bl:x1 - bl]
                bb = (x0 - bl, y0 - bt, x1 - bl, y1 - bt)
                nw = max(1, int(round(body_c.shape[1] * gscale)))
                nh = max(1, int(round(body_c.shape[0] * gscale)))
                im = tools.imgutil.premult_resize(
                    Image.fromarray(S.bgra_to_rgba(body_c), "RGBA"), (nw, nh))
                img_name = f"{char}_{b['base']}_body_p{pnum}_{dress}.png".replace("/", "_")
                save_cimg_png(im, os.path.join(C.SRC_COMMON, "cimg", img_name))
                bodies[dress] = {"img": img_name, "left": bb[0] + bl, "top": bb[1] + bt,
                                 "w": nw, "h": nh, "scale": gscale,
                                 "canvasW": bb[2] - bb[0], "canvasH": bb[3] - bb[1]}
            if not bodies:
                continue
            faces = {}
            # 表情图与 pose 无关（同一块的同一 face 像素相同）：跨 pose 共用一张，避免重复占体积
            for face in sorted(used):
                # 表情定义可能在另一个块（a/b 画布相同）；缺的表情跨块取图层，坐标一致
                src = fb if face in fb["face_raw"] else next(
                    (b for b in blocks if face in b["face_raw"]), None)
                if src is None:
                    # 路人角色的合成信息里没有这个表情：退到同角色任意可用表情
                    src = next((b for b in blocks if b["face_raw"]), None)
                    if src is None:
                        continue
                lids = B.layers_for_face(src, face)
                use_face = face
                if not lids:
                    use_face = next((f for f in sorted(src["face_raw"])
                                     if B.layers_for_face(src, f)), None)
                    if use_face is None:
                        continue
                    lids = B.layers_for_face(src, use_face)
                ck = (src["base"], use_face)
                if ck in face_cache:
                    faces[face] = face_cache[ck]
                    continue
                fim, fl, ft = compose_layers(src, lids, None, 1, False)
                if fim is None:
                    continue
                rects = [src["layers"][lid] for lid in lids if src["layers"][lid]["w"] > 0]
                if rects:
                    x0 = min(r["left"] for r in rects); y0 = min(r["top"] for r in rects)
                    x1 = max(r["left"] + r["w"] for r in rects); y1 = max(r["top"] + r["h"] for r in rects)
                else:
                    x0, y0, x1, y1 = fl, ft, fl + fim.shape[1], ft + fim.shape[0]
                fc = fim[y0 - ft:y1 - ft, x0 - fl:x1 - fl]
                bb = (x0 - fl, y0 - ft, x1 - fl, y1 - ft)
                nw = max(1, int(round(fc.shape[1] * gscale)))
                nh = max(1, int(round(fc.shape[0] * gscale)))
                im = tools.imgutil.premult_resize(
                    Image.fromarray(S.bgra_to_rgba(fc), "RGBA"), (nw, nh))
                fname = f"{char}_{src['base']}_face_{use_face}.png".replace("/", "_")
                save_cimg_png(im, os.path.join(C.SRC_COMMON, "cimg", fname))
                faces[face] = {"img": fname, "left": fl + bb[0], "top": ft + bb[1],
                               "w": bb[2] - bb[0], "h": bb[3] - bb[1],
                               "canvasW": bb[2] - bb[0], "canvasH": bb[3] - bb[1]}
                face_cache[ck] = faces[face]
                if use_face != face:
                    face_cache[(src["base"], face)] = faces[face]

            PREF = ("私服", "制服", "白衣", "仕事着", "洋装", "和装", "仲居服", "寝間着",
                    "巫女服", "舞服", "犬", "剣道")
            main_dress = next((d for d in PREF if d in bodies), list(bodies)[0])
            char_out[str(pnum)] = {
                "body": {**bodies[main_dress], "name": main_dress},
                "bodies": bodies,
                "faces": faces,
                "face_map": {f: f for f in faces},
                "vy": 0,
                "scale": gscale,
            }
        if char_out:
            data[char] = char_out

    out = {}
    for k, ps in data.items():
        outp = {}
        for p, v in ps.items():
            pv = {kk: vv for kk, vv in v.items() if kk != "body"}
            if isinstance(v.get("body"), dict) and v["body"].get("name") in pv.get("bodies", {}):
                pv["body_name"] = v["body"]["name"]
            for key in ("bodies", "faces"):
                if key in pv:
                    pv[key] = {
                        n: {kk: vv for kk, vv in item.items() if kk not in ("canvasW", "canvasH")}
                        for n, item in pv[key].items()
                    }
            outp[p] = pv
        out[k] = outp
    json.dump(out, open(os.path.join(C.SRC_COMMON, "char_data.txt"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    n_img = len(os.listdir(os.path.join(C.SRC_COMMON, "cimg")))
    # pngquant 再压一轮（保留 alpha）。立绘缩到 280px 后量化损失已减小；
    # 包体超 25MB（2026-12-13），收紧到 24-64 色
    n_q = 0
    for f in os.listdir(out_img):
        if f.lower().endswith(".png") and tools.imgutil.pngquant_file(
                os.path.join(out_img, f), C.CFG.get("pngquant_quality", "65-90"),
                nofs=C.CFG.get("pngquant_nofs", False)):
            n_q += 1
    total = sum(os.path.getsize(os.path.join(out_img, f)) for f in os.listdir(out_img))
    print(f"char_data.txt: {len(out)} 角色, cimg {n_img} 张, pngquant {n_q}, "
          f"{total / 1024 / 1024:.2f} MB")


if __name__ == "__main__":
    main()
