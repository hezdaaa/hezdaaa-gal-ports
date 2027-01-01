# hezdaaa 的 gal 移植合集

> 把 KiriKiri2 文字冒险游戏移植到 **小米手环**（快应用，336×480 竖屏）的个人项目合集。
>
> 本仓库是**总入口**：作品索引、移植指南、统一下载。各作品的源码仍在独立仓库维护。

---

## 📥 下载

所有 `.rpk` 安装包统一发布在本仓库的 **[Releases](https://github.com/hezdaaa/hezdaaa-gal-ports/releases)**。

- 每个作品对应一个 Release tag（例如 `dracu-riot-1.1.1`、`qlwh-1.1.1`）。
- 下载后使用小米手环快应用安装器安装；开发调试可用 `npx aiot build` 后通过调试器安装。
- 如果 Releases 里还没有对应版本，请到该作品的源码仓库按 README 自行编译。

## 📖 移植指南

完整方法论见 **[移植指南.md](./移植指南.md)**：

> 解包 xp3 → FreeMote 反编译 → 剧本转换 → 合并全局页表 → 分支配置 → 立绘/CG/SD/背景处理 → 播放器 → 验证 → 打包发布

适用于任何 KiriKiri2（`.ks.scn` / FreeMote）作品，不限于本合集。

## 🧰 通用工具

本仓库 `tools/` 提供可共用的 Python 管线工具（别人拿到就能用）：

- `tools/shared/`：pimg 解包/差分 CG 合成、立绘解析、图片处理、SD/cimg 去重、`.pbd` 解码
- `tools/pipeline/`：converter / merger / brancher / cg_worker / build_sprites / build_bg / sync_src / gen_pages / validate / dfs_check 通用基线
- 用法、`config.py` 键表与各作品差异开关见 [tools/README.md](./tools/README.md) 与 [移植指南.md §17–18](./移植指南.md)

## 🎮 作品列表

| 作品 | 原名 | 规模 | 源码（新版 / 旧版） | 状态 |
|---|---|---|---|---|
| DRACU-RIOT! | ドラクリウト! | 52,787 页 / 106 块 | [新版](https://github.com/hezdaaa/dracu-riot-miband/tree/new) · [旧版](https://github.com/hezdaaa/dracu-riot-miband/tree/main) | 完成（5 线 + 后日谈） |
| 千恋＊万花 | 千恋＊万花 | 55,861 页 / 112 块 | [新版](https://github.com/hezdaaa/qlwh-mibandported/tree/new) · [旧版](https://github.com/hezdaaa/qlwh-mibandported/tree/main) | 完成（6 线 + 后日谈） |
| 天使☆騒々 RE-BOOT! | 天使☆騒々 RE-BOOT! | 62,683 页 / 126 块 | [新版](https://github.com/hezdaaa/tsxxreboot-miband/tree/new) · [旧版](https://github.com/hezdaaa/tsxxreboot-miband/tree/main) | 完成（6 线 + 后日谈） |
| LimeLight Lemonade Jam | ライムライト・レモネードジャム | 69,818 页 / 140 块 | [新版](https://github.com/hezdaaa/limelight-lemonade-jam-miband/tree/new) · [旧版](https://github.com/hezdaaa/limelight-lemonade-jam-miband/tree/main) | 完成（6 线 + 后日谈） |
| 纸上的魔法使 | 紙上の魔法使い | 39,159 页 / 79 块 | [基础版](https://github.com/hezdaaa/zhishang-mofashi-miband/tree/main) | 基础播放器（基础版引擎） |
| 缘之空 | ヨスガノソラ | 39,481 页 / 80 块 | [基础版](https://github.com/hezdaaa/yosuga-no-sora-miband/tree/main) | 基础播放器 |
| 魔女的夜宴 | 魔女的夜宴（サノバウィッチ） | 53,342 页 / 107 块 | [main](https://github.com/hezdaaa/sanoba-witch-miband/tree/main) | 完成（5 线主线 + 宁々二周目 restart） |
| 少女领域 | お嬢様☆はーてぃ♪ | 29,850 页 / 60 块 | [main](https://github.com/hezdaaa/otome-domain-miband/tree/main) | 完成（3 线 + 后日谈） |
| 死馆 | 死館 | 17,405 页 / 35 块 | [main](https://github.com/hezdaaa/siguan-miband/tree/main) | 完成（单一主线 + CG 鉴赏） |

> 规模按当前运行期页表统计；页数会随重新转换/修 bug 变化，以各仓库 README 为准。

### 版本约定

- **重制版**：`new` 分支 = 新版（重制播放器，推荐）；`main` 分支 = 旧版（早期播放器/转换工具，保留用于兼容已有链接）。魔女 / 少女领域 / 死馆暂无 `new` 分支，`main`（或 master）即为该作品源码。
- **纸魔 / 缘之空**：`main` = 基础版（早期引擎），暂未重制。
- 各作品 README 只保留作品自身信息；通用移植教程、踩坑记录、新作 checklist 统一在本仓库维护。
- 下载与更新统一走本仓库 [Releases](https://github.com/hezdaaa/hezdaaa-gal-ports/releases)。

## 🧩 播放器能力对比

| 能力 | 五部重制版（DR / 千恋 / 天使 / LLJ / 魔女） | 纸魔 / 缘之空 |
|---|---|---|
| 分块按需加载（500 页/块） | ✅ | ✅ |
| 存读档 / 已读标记 | ✅ | ✅ |
| 选项分支 / 条件路由 | ✅ | ✅ |
| 立绘身体 + 表情实时拼装 | ✅ | ✅ |
| CG / SD / 透明叠层 | ✅（含 SD0、cgimg） | 部分 |
| 流程图（lct） | ✅ | ❌ |
| 后日谈入口 | ✅ | ❌ |
| CG / 立绘鉴赏独立页 | ✅ | 仅基础 CG 页 |
| 背景切换黑场 / 闪光弹 | ✅ | ✅ |
| 30/60 帧设置 | ✅ | 视版本而定 |

## 🛠 技术栈

- **运行端**：小米手环快应用（Vela），336×480，`minPlatformVersion 1000`
- **转换端**：Python 3（FreeMote JSON → 线性页表），Node.js（验证 / DFS）
- **打包**：`aiot-toolkit`（`npx aiot build` / `npx aiot release`）
- **运行期数据**：`scriptData*.txt`（500 页/块）+ `char_data.txt` / `cg_groups.txt` / `gallery_characters.txt` / `backgrounds.txt`

## 📁 仓库维护约定

- 每个作品一个源码仓库，命名 `<作品>-miband`。
- 本合集只放索引、指南与 Releases，不重复存放大体积源码/资源。
- 新作移植完成后：在下方作品表加一行 → 在 Releases 上传 rpk → 在原仓库 README 顶部标注本合集链接。

## ⚠️ 免责声明 · 版权与资源声明

> **本项目是个人爱好者出于技术研究与学习目的制作的非官方移植，与原作制作公司/发行方无关。**

- 游戏剧本、角色、立绘、CG、背景、音乐等版权归原制作公司及发行方所有；作者不拥有上述素材版权。
- 各源码仓库中的图片均为**手环屏幕分辨率或经压缩的低分辨率测试资源**，仅用于 UI 适配验证，禁止商业用途、公开传播与再分发获利。
- 请确保已**合法购买并拥有正版原作**后再使用；如果没有正版，请立即停止使用并删除相关内容。
- 若版权方认为本合集或任一仓库内容侵害权益，请联系 **hezdaaa@gmail.com** / **307045479@qq.com**，作者会第一时间处理。
- 使用本项目即表示同意以上条款；因使用、传播产生的风险由使用者自行承担。

---

**联系**：hezdaaa@gmail.com / 307045479@qq.com

## 📄 许可

- **代码**（工具脚本、管线、快应用源码）采用 [MIT License](./LICENSE)。
- **游戏素材**（剧本、立绘、CG、背景、音乐等）版权归原制作公司/发行方，不在 MIT 许可范围内，仅作个人学习/测试用途，禁止商用与再分发获利。
