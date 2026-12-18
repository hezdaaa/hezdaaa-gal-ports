# 可共用移植工具（Python / Node）

这里放的是**别人拿到就能用**的移植管线代码，与具体作品无关。

```
tools/
├── shared/                 # 共用库（原 重制/_tools）
│   ├── cg.py              # pimg 差分 CG 合成 → 336×480 JPG
│   ├── pimg.py            # pimg 解包（FreeMote + GARbro）
│   ├── imgutil.py         # cover/contain、预乘缩放、pngquant
│   ├── sprites.py         # 柚子社 .stand/.txt/.sinfo 立绘解析、alpha 合成
│   ├── compact_runtime_data.py  # 旧版运行期 JSON 瘦身（一次性的）
│   ├── sd_dedupe.py       # SD 内容级去重（可选，省包体）
│   ├── dedupe_cimg.py     # cimg 字节级去重（可选，省包体）
│   ├── pbd_decode.py      # TJS/4s0 (.pbd) 解码（LLJ 补丁版规则）
│   └── kbad_decode.py     # KBAD100 (.pbd) 解码（LLJ 补丁版规则）
├── pipeline/               # 管线脚本通用基线（源自 LLJ 三作合并版）
│   ├── converter.py       # 剧本 JSON → 手环页表
│   ├── merger.py          # 逐剧本页表 → 全局 scriptDataN.txt
│   ├── brancher.py        # 生成 branchConfig.js
│   ├── cg_worker.py       # CG / 道具图 / SD
│   ├── build_sprites.py   # 立绘 → cimg + char_data.txt
│   ├── build_bg.py        # 背景 → bg
│   ├── sync_src.py        # 页表/鉴赏/导航数据写入 src
│   ├── gen_pages.py       # 重算 lct / afterstory 页码
│   ├── validate.py        # 引用完整性 + 可达性
│   └── dfs_check.mjs      # 全选项 DFS
└── tools.py.example       # 作品管线脚本用来 import 共用库的加载器
```

> 各作品的**实际生效版本**以各自源码仓库为准；`pipeline/` 是去掉作品硬编码后的通用基线，
> 用法与差异开关见 `移植指南.md` 第 17–18 章。

## 依赖

- Python 3.10+，`Pillow`、`numpy`、`opencv-python`（立绘图读取用 cv2）
- Node.js 18+
- [FreeMote](https://github.com/Wamjam/Freemote) `PsbDecompile.exe`（解析 `.ks.scn` 与 pimg 图层表）
- [GARbro](https://github.com/morkt/GARbro) `GARbro.Console.exe`（拆 pimg 图层）
- pngquant（可选，有则自动调用）

外部程序路径可用环境变量覆盖，不改代码：

| 环境变量 | 默认 |
|---|---|
| `PSB_DECOMPILE` | `E:\文档\桌面\文件\杂项\KRKR解包工具\FreeMoteViewer\PsbDecompile.exe` |
| `GARBRO` | `E:\文档\桌面\文件\杂项\KRKR解包工具\GARbro2\GARbro.Console.exe` |
| `PNGQUANT` | `C:\Program Files (x86)\pngquant\pngquant.exe` |

## 接入到新作品

```
重制/
├── _tools/                ← 把 tools/shared/*.py 拷到这里（或改 tools.py 的 TOOLS_DIR）
├── <作品>_work/
│   ├── code/              ← 把 tools/pipeline/* 拷到这里，再拷一份 tools.py.example → tools.py
│   │   └── config.py      ← 每部作品唯一必须自己写的文件（见移植指南 §18.1）
│   └── out/               ← 工作目录（剧本json / 手环脚本 / 剧本_合并）
└── <作品>/src/            ← 快应用工程（见各作品仓库 new 分支）
```

`config.py` 需要提供的键（缺失的键都有缺省值）：

```python
GAL / REMAKE / PROJ / WORK / OUT / SCRIPTS_JSON / HANDHELD / MERGED / RES_CG / SRC / SRC_COMMON / TOOLS
ORDER          # 剧本合并顺序（列表）
ROUTE_OF       # 剧本 → 路线名
AFTERSTORIES   # 路线名 → 后日谈剧本名
prefix_of(f)   # 剧本名 → 编号前缀（brancher / merger 用）
ensure(d)      # os.makedirs(d, exist_ok=True)
CFG = {
    "key", "label", "end_label",           # end_label 可选：所有结局统一文字
    "scn_dir", "bg_dir", "fg_dir", "ev_dir", "image_dir", "others_dir", "scenario_dir",
    "chart_data",                  # scnchartdata.tjs 路径（章节/flag 表）
    "text_schema", "lang_index",   # 见 converter
    "ui_bg", "chapter_bg",         # 无背景底色 / 章节页背景（需在 bg_dir 或 src/common/bg 有图）
    "routes": [{"name", "flag", "files"}],
    # 通用基线的可选开关（默认即 LLJ 行为）：
    "text_tuple": 1, "obj_index": 4, "zpos_sign": +1,
    "sprite_target_w": 260, "export_all_dresses": False,
    "cg_quality": 18, "bg_quality": 30, "sd_quantize_cols": 24,
    "sd_pngquant": "20-40", "sd_max_w": 148,
    "pngquant_quality": "24-64", "pngquant_nofs": False,
    "reduce_chars_fallback": "last",      # 多立绘缩减兜底
    "speaker_map": {...},                 # 中文说话人 → 日文 .stand 名
    "char_must_be_stand": False, "chapter_source": "scnchartdata",
}
```

## 运行顺序

```bash
cd <作品>_work/code
python converter.py            # 逐剧本 → out/手环脚本/*.json + .map.json + _refs.json
python merger.py               # → out/剧本_合并/scriptDataN.txt + _info/_chapters/_routes.json
python brancher.py             # → <作品>/src/pages/detail/branchConfig.js
python build_sprites.py        # → src/common/cimg + char_data.txt
python cg_worker.py            # → src/common/evig（CG/道具/SD）+ 写 _cg_dedup.json 并改写页表
python build_bg.py             # → src/common/bg
python sync_src.py             # 页表/鉴赏/导航数据 → src/common
python gen_pages.py            # lct / afterstory 页码
python validate.py             # 引用缺失 + 可达率
node dfs_check.mjs <作品根>    # 全选项 DFS
cd <作品> && npx aiot build && npx aiot release
```

## 使用许可

仅用于个人学习、技术研究与本地测试；素材版权归原制作公司所有，详见移植指南 §16。
