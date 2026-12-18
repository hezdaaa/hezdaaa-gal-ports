# -*- coding: utf-8 -*-
"""把运行期 JSON 压成紧凑格式，并拆掉鉴赏页不需要的数据。

用法:
  python compact_runtime_data.py <项目根目录> [<项目根目录> ...]

对每个项目 src/common:
  char_data.txt        -> 去 body / canvasW / canvasH，保留 body_name 作默认服装
  gallery_rules.txt    -> cg_groups.txt + gallery_characters.txt（紧凑数组）
  image-config.txt     -> backgrounds.txt（lhview 只需要背景列表）
  原文件备份到 重制/_tools/_data_backup/<项目名>/
"""
import json, os, shutil, sys

D = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
BACKUP_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_data_backup")


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write(p, obj):
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(D(obj))


def compact_char_data(cd):
    out = {}
    n_body = n_face = 0
    for char, poses in cd.items():
        op = {}
        for pid, pose in poses.items():
            np = {}
            if "scale" in pose:
                np["scale"] = pose["scale"]
            bodies = {}
            for dress, b in (pose.get("bodies") or {}).items():
                bodies[dress] = {k: v for k, v in b.items() if k not in ("canvasW", "canvasH")}
                n_body += 1
            if bodies:
                np["bodies"] = bodies
            if "body" in pose and pose["body"].get("name") in bodies:
                np["body_name"] = pose["body"]["name"]
            elif bodies:
                np["body_name"] = next(iter(bodies))
            faces = {}
            for fid, f in (pose.get("faces") or {}).items():
                faces[fid] = {k: v for k, v in f.items() if k not in ("canvasW", "canvasH")}
                n_face += 1
            if faces:
                np["faces"] = faces
            if "face_map" in pose:
                np["face_map"] = pose["face_map"]
            op[pid] = np
        out[char] = op
    return out, n_body, n_face


def compact_gallery(gr):
    chars = []
    for c in gr.get("characters", []):
        cc = {"n": c["name"]}
        if "scale" in c:
            cc["s"] = c["scale"]
        cc["b"] = [[b.get("pose", "1"), b.get("dress", ""), b["img"],
                    b["left"], b["top"], b["w"], b["h"]] for b in c.get("bodies", [])]
        cc["f"] = [[f.get("pose", "1"), f.get("id", ""), f["img"],
                    f["left"], f["top"], f["w"], f["h"]] for f in c.get("faces", [])]
        chars.append(cc)
    return gr.get("cg_groups", []), chars


def main():
    if len(sys.argv) < 2:
        print("用法: python compact_runtime_data.py <项目根目录> ..."); return 1
    for root in sys.argv[1:]:
        root = os.path.abspath(root)
        src = os.path.join(root, "src", "common")
        name = os.path.basename(root.rstrip("\/"))
        print("=====", name, "=====")
        paths = {k: os.path.join(src, k) for k in ("char_data.txt", "gallery_rules.txt", "image-config.txt")}
        for k, p in paths.items():
            if not os.path.exists(p):
                raise SystemExit("缺少 " + p)

        cd = load(paths["char_data.txt"])
        gr = load(paths["gallery_rules.txt"])
        ic = load(paths["image-config.txt"])

        lean, n_body, n_face = compact_char_data(cd)
        cg_groups, gchars = compact_gallery(gr)
        bgs = ic.get("backgrounds", [])

        # 校验数量
        ob = sum(len(p.get("bodies", {})) for ps in cd.values() for p in ps.values())
        of = sum(len(p.get("faces", {})) for ps in cd.values() for p in ps.values())
        gb = sum(len(c.get("bodies", [])) for c in gr.get("characters", []))
        gf = sum(len(c.get("faces", [])) for c in gr.get("characters", []))
        assert (n_body, n_face) == (ob, of), (name, "char_data", n_body, n_face, ob, of)
        assert (sum(len(c["b"]) for c in gchars), sum(len(c["f"]) for c in gchars)) == (gb, gf), (name, "gallery")
        assert len(gchars) == len(gr.get("characters", []))
        assert len(cg_groups) == len(gr.get("cg_groups", []))
        assert len(bgs) == len(ic.get("backgrounds", []))

        # 备份原文件
        bdir = os.path.join(BACKUP_ROOT, name)
        os.makedirs(bdir, exist_ok=True)
        for k, p in paths.items():
            shutil.copy2(p, os.path.join(bdir, k))
        # 写新文件
        write(paths["char_data.txt"], lean)
        write(os.path.join(src, "cg_groups.txt"), cg_groups)
        write(os.path.join(src, "gallery_characters.txt"), gchars)
        write(os.path.join(src, "backgrounds.txt"), bgs)
        # 删掉运行期不再读取的旧文件
        os.remove(paths["gallery_rules.txt"])
        os.remove(paths["image-config.txt"])

        def sz(k): return os.path.getsize(os.path.join(src, k))
        print("  chars", len(lean), "bodies", n_body, "faces", n_face)
        print("  char_data", os.path.getsize(os.path.join(bdir, "char_data.txt")), "->", sz("char_data.txt"))
        print("  gallery_rules", os.path.getsize(os.path.join(bdir, "gallery_rules.txt")),
              "+ image-config", os.path.getsize(os.path.join(bdir, "image-config.txt")),
              "-> cg_groups", sz("cg_groups.txt"), "+ gallery_characters", sz("gallery_characters.txt"),
              "+ backgrounds", sz("backgrounds.txt"))
        print("  backup:", bdir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
