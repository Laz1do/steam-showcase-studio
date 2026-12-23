# Steam Showcase Studio

<p align="center">
  <strong>简体中文</strong> · <a href="./README_EN.md">English</a><br>
  <code>v1.0.18</code> · <a href="./LICENSE">MIT License</a> · Windows / macOS / Linux · <a href="https://github.com/Laz1do/steam-showcase-studio/releases">Releases</a>
</p>

> **`v1.0.18` 现已发布**（GitHub Releases 同时提供 **完整版** 与 **无 AI 轻量版 Lite**）· [下载版本对比](#方式-awindows-免安装单文件版--scoop推荐普通用户) · [完整更新记录](./CHANGELOG.md)

> 一站式 **Steam 个人资料动态 / 静态展柜定制工具**（支持 4 国语言极简本地网页工作台、Windows 免安装单文件 `.exe`、`pipx` / Scoop 一键安装，以及零 F12 自动上传装柜）。

将本地视频、GIF 或静态图片一键制作成符合 Steam 规范的高清动态 / 静态展柜：支持实时切片参考线与前景/焦点拖动、**视频轻微稳像锁背景**、运动自适应变帧延迟（`≤ 5 MB` 内更高动作流畅度）、GIF 十六进制尾字节修补（`0x3B → 0x21`）、**AI 动漫抠图 + 发丝/手臂残底净化 + 破框 3D 景深视差 + 边缘环境光融合**、文件夹批量处理，以及免 F12 浏览器全自动上传装柜。

---

## 界面与操作演示

<p align="center">
  <img src="./docs/assets/demo-workflow.webp" alt="10 秒操作动图演示">
</p>

| 本地极简网页工作台（含实时切片参考线 & 4 语言切换） | Steam 个人资料无缝背景 + 双联展柜实装预览 |
| :---: | :---: |
| ![本地工作台界面](./docs/assets/workbench-preview.webp) | ![Steam 展柜实装预览](./docs/assets/showcase-preview.webp) |

---

## 核心特性

### 1. 五大展柜精确规格、瀑布流切片 & 交互预览
| 展柜类型 | CLI 模式 | 输出规格 | 特色处理 |
| :--- | :---: | :--- | :--- |
| **艺术作品展柜** | `artwork` | 左 `506 px` + `9 px` 缝 + 右 `100 px` | 双联严丝合缝 Bresenham 循环同步；自动清空右侧多余 2 格 |
| **精选艺术展柜** | `featured` | 单张 `630 px` 宽 | 完整无割裂大图 |
| **创意工坊展柜** | `workshop` | `766 px` 均分 5 格（`150 px × 5`） | 自动底部 `100 px` 透明填充 + 逻辑屏高度回写 + `0x21` 防裁切黑边 |
| **指南展柜** | `guide` | `612 px` 均分 4 格（`150 px × 4`） | 自动设置 `file_type=9` + 底部防裁切补丁 |
| **屏幕截图展柜** | `screenshot` | 左 `506 px` + `9 px` 缝 + 右 `100 px` | 自动设置 `file_type=5` 伪装截图上传 |

- **多展柜垂直瀑布流（`--waterfall-rows N`）**：将超长竖图/视频自动扣除 Steam 展柜间距（默认 `66 px`）切分为多排连续展柜，并生成垂直拼装预览页。
- **交互切片参考线 + 真实主页背景实时底图**：不抠图时拖动微调裁剪焦点；开启抠图时可直接载入你真实的 Steam 主页动态/静态背景 + 磨砂玻璃，所见即所得拖动前景并同步 `fg_x / fg_y`。
- **按需组件下载中心 + 双版本在线自更新**：轻量版（~27 MB）可在右上角「组件」按需下载并免重启热加载 FFmpeg / Playwright / ONNX Runtime / AI 模型；轻量版与完整版均可在左下角版本号处打开「软件更新中心」，自由选择更新/切换 Lite 或 Full 新版本，自动校验 SHA256 并一键重启替换。
- **多语言 `i18n` 工作台 & 展柜槽位选择器**：内置 **简体中文 / English / 日本語 / Русский**，支持读取真实 Steam 展柜槽位列表手动指定装入位置。

### 2. 专业媒体解码、并行编码 & 无缝循环引擎
- **手机竖屏 / 4K / HDR / 动图全格式无坑解码**：自动识别竖屏视频旋转元数据（`90° / 270°`）、4K 视频解码期直接缩放到 2× 目标宽、HDR 10-bit BT.2020 自动 Tone Mapping 转 sRGB，以及动态 `.webp` / `.apng` 多帧解码。
- **无缝循环、视频轻微稳像与黄金片段查找**：支持 `--loop-mode crossfade|pingpong`、`--auto-loop`（低分辨率全片扫描自动锁定首尾帧差最小的黄金循环区间），以及 `--stabilize`（FFT 相位相关轻微稳像锁死背景，显著减少抖动画面 GIF 体积 30%–50%）。
- **多切片同步**。双联、多格和瀑布流 GIF 默认共用时间轴。开启 `--motion-adaptive` 后，任一切片中的运动都参与选帧，导出时逐帧核对延迟和总时长。需要独立编码时使用 `--no-lock-fps`。
- **11 种内置无缝动效 + 热加载自定义特效目录**：把自定义 `.py` 特效插件放入 `~/.steam-showcase/effects/`，工作台自动 AST 安全发现并渲染进动效网格。

### 3. 抠图、点数商店直解 & 代理 / 上传前预检
- **`--bg auto` 与点数商店 / 社区市场链接直解**：不仅能抓取当前 Steam 主页背景与磨砂玻璃，还支持把 **Steam 点数商店链接** 或 **社区市场链接** 直接贴给 `--bg`，自动提取 1920px 高清图或 `.webm` 直链。
- **`--blend ai / ai-static` 动漫 AI 抠图 + 破框 3D 视差 + 环境光融合**：运行轻量 `isnet-anime.onnx`（首次缺模型必经用户确认，三源兜底 + MD5 校验），内置 **等比补边推理（宽图不压扁）+ 全帧主体联合紧裁 + GIF 去抖动 + 发丝/臂弯残底净化 + 时序抗闪烁**，并支持 `--parallax-3d` 破框 3D 景深悬浮视差与边缘环境光包裹（Light Wrap），彻底消除「贴纸感」。
- **代理透传 & 上传前预检（`preflight` / `slots`）**：自动继承系统代理或 `--proxy` 传给 Playwright Edge 与下载请求；上传前可一键体检连通性、登录态、展柜槽位与 `≤ 5 MB` 体积。

### 4. 批量处理、CLI 与本地安全边界
- **文件夹批量处理（`batch`）**：一次处理整个素材目录或 `batch.json`，生成统一总览画廊 `batch_overview.html`。
- **完整命令行 CLI 与 `--json` 输出**：支持自动化脚本调用与结构化 JSON 状态返回。
- **本地安全边界**：严格 `127.0.0.1` + `Host`/`Origin` + 单次随机 `X-Studio-Token` + 路径白名单；另附 [CHANGELOG.md](./CHANGELOG.md)、[CONTRIBUTING.md](./CONTRIBUTING.md) 与 [SECURITY.md](./SECURITY.md)。

---

<a id="local-updates"></a>

## v1.0.7 新增亮点

以下功能已完整内置于 `v1.0.7` 单文件 `.exe` 与源码工作台：

### 全图黑胶唱片（4 种质感 + 一键自动上传装柜）

选择「黑胶唱片」，导入图片、动图或视频。素材会从中心裁成圆形铺满整个盘面，盘外保持透明，支持 4 种质感样式（`纯净全图` / `黑胶纹路` / `唱针黑胶` / `声波光环`）并在工作台实时预览。

1. 选择尺寸（150、300 或 450 px）、每圈秒数、帧率、质感样式与旋转方向。
2. 按需填写歌曲名、歌手、时长和歌词，可点「复制播放器文案」。
3. 选择交付方式：可直接 **上传并自动装柜**（自动创建 Steam 指南、填入播放器文案、自动收藏并装配到「收藏的指南」展柜），或 **仅本地生成** 导出 `record.gif` 与 `player.txt`。

```bash
python -B scripts/steam_showcase.py vinyl -i cover.png -o out_record --vinyl-style tonearm --title "Blue" --artist "Studio" --upload --auto-equip
```

### 低清素材救星：2× 动漫超分、轻量补帧、调色与 GIF 抖动

展开工作台「画质增强、补帧与调色微调」即可开启：

- **2× 动漫超分（`--upscale fast|ai`）**：提供零下载离线极速锐化（`fast`）与仅 2.38 MB 的 `RealESR-AnimeVideo-v3` ONNX 分块 AI 超分（`ai`，需确认后下载并校验 SHA256）。
- **低帧流畅补帧（`--smooth-interp`）**：对低帧率 GIF / WebP / 视频执行运动补偿双向补帧，平滑提升至 `≤24 FPS` 且不改总时长。
- **Alpha 无损调色与 GIF 抖动（`--brightness/contrast/saturation/temperature` / `--dither`）**：实时滑块微调画面色调（抠图模式下仅调前景，不改变 Steam 背景原色）；二次元平涂素材可选 `--dither none` 消除麻点并缩小体积。

### Steam 点数商店背景「试衣间」

在工作台预览栏或背景融合区点击 **「点数商店试衣间」**，无需登录即可按游戏名或关键词（如 `赛博朋克`、`樱花`、`NieR`、`Hollow Knight`）筛选点数商店动态/静态背景，点 **「试穿」** 立即载入 1920px 真实背景预览上身效果，满意后再直达 Steam 点数商店购买。

```bash
python -B scripts/steam_showcase.py points-shop -q "Cyberpunk 2077" --type animated
```

### 裁剪与效果预览

导入视频或动图，拖动「入点 / 出点」选择片段。点「预览成品」并排查看原片和合成效果。勾选「自动更新」后，停止调参时会重新生成预览。「模拟主页」用于检查背景和切片间隙。预览最多 3 秒、6 FPS、18 帧，不会上传。

**预览和制作共用队列**。排队时进度为 0%，界面显示前方任务数和其中的预览数。开始处理后可查看当前阶段和进度。连续调参时，当前预览结束后只按最新设置再预览一次。点「取消预览」可中止本页的预览并清除待更新请求，已提交的正式制作任务不受影响。

### 批量制作与任务恢复

「批量本地制作」按当前设置逐个处理所选文件，每个任务单独保存。「任务与历史」可查看进度、取消任务、重试失败任务或打开成品。重启后最多恢复 30 条记录，需保留原输出目录和 `manifest.json`。

| 遇到的情况 | 工作台操作 | 命令行示例 |
| --- | --- | --- |
| 上传中断，部分切片已成功 | 使用原账号和原文件，点「继续上传」 | `python -B scripts/steam_showcase.py upload out_artwork --resume` |
| 所有切片已上传，装柜失败 | 点「仅重试装柜」，复用已有作品 ID | `python -B scripts/steam_showcase.py equip out_artwork` |

将 `out_artwork` 替换为原输出目录。以上两条恢复命令会连接 Steam；更多细节见 [版本更新记录](./CHANGELOG.md#107---2026-12-13)。

## 快速开始

### 方式 A：Windows 免安装单文件版 / Scoop（推荐普通用户）
前往 [**Releases**](https://github.com/Laz1do/steam-showcase-studio/releases) 按需下载对应单文件 `.exe`（双击运行自动打开 `http://127.0.0.1:18765/`），或使用 [packaging/scoop/steam-showcase-studio.json](./packaging/scoop/steam-showcase-studio.json) 通过 Scoop 安装：

| 版本 | 文件名 | 差异与适用场景 |
| :--- | :--- | :--- |
| **按需轻量版 (Lite · 推荐)** | `SteamShowcaseStudio-win64-lite.exe` | **< 40 MB（远小于 100 MB）**，下载秒完；在软件右上角**「组件」**中心按需一键下载 FFmpeg、Playwright 自动上传驱动、ONNX Runtime AI 引擎与 AI 模型（阿里云/清华镜像加速 + SHA256 校验），下载后立即热加载解锁全功能 |
| **离线完整版 (Full)** | `SteamShowcaseStudio-win64.exe` | **~122 MB**，已内置 FFmpeg + Steam 自动上传驱动 + ONNX Runtime 推理引擎，开箱即用（AI 模型首次使用时按需下载） |

> 推送 `v*` 标签（如 `git tag v1.0.11 && git push origin v1.0.11`）时，GitHub Actions 会自动跑完 `ruff` + 全部单元与 Playwright UI 测试，同时打包完整版与 `< 100 MB` 按需轻量版 `.exe`（并实测冻结版内按需下载加载组件）发布到 Releases。

### 方式 B：源码启动或 `pipx` 安装（Python 3.10+）
```bash
# 源码方式
pip install -r requirements.txt
python -B scripts/studio.py       # Windows 可直接双击 一键制作.bat（自动检测并引导装依赖）
                                  # macOS / Linux 可运行 ./start.sh

# 或通过 pipx / pip 安装命令行入口
pip install -e ".[all]"
steam-showcase-studio             # 启动本地工作台
steam-showcase --help             # CLI 入口
```

### 方式 C：命令行 CLI 示例
```bash
# 1. 视频一键做成双联展柜（开启轻微稳像 + 运动自适应变帧）并自动上传装柜
python -B scripts/steam_showcase.py build -m artwork -i "clip.mp4" --stabilize --motion-adaptive -o "out_artwork" --upload --auto-equip

# 2. 静态图导出无损 PNG 精选展柜
python -B scripts/steam_showcase.py build -m featured -i "art.png" --static -o "out_static"

# 3. AI 动漫抠图 + 自动同步 Steam 主页背景 + 破框 3D 视差 + 边缘环境光融合
python -B scripts/steam_showcase.py build -m artwork --bg auto --fg "char.png" --blend ai --parallax-3d --light-wrap 0.35 --with-avatar -o "out_sync" --upload --auto-equip

# 4. 批量处理整个素材文件夹并生成 batch_overview.html
python -B scripts/steam_showcase.py batch "./my_clips" -m artwork --motion-adaptive -o "./batch_out"

# 5. 机器可读 --json 模式 & 实用辅助命令
python -B scripts/steam_showcase.py info --json
python -B scripts/steam_showcase.py list-effects --json
python -B scripts/steam_showcase.py login          # 弹出 Edge 登录 Steam（--force 切换账号）
python -B scripts/steam_showcase.py logout         # 退出 Steam 并清除本机缓存
```

---

## 测试与本地打包

```bash
# 静态检查 + 单元测试 + Playwright UI 回归测试
ruff check scripts tests
python -B -m pytest tests -v     # 或 python -B -m unittest discover -s tests -v

# 本地构建瘦身版 Windows 单文件 .exe（需安装 pyinstaller）
python -B scripts/build_windows_exe.py
```

---

## 致谢与免责声明

本项目代码均为独立实现，展柜布局坐标、循环同步与二进制修补思路参考了 [sapic/sapic](https://github.com/sapic/sapic)、[AstralunaProject/steam-artwork-sync](https://github.com/AstralunaProject/steam-artwork-sync)、[bbfox0703/SteamGifCropper](https://github.com/bbfox0703/SteamGifCropper)、[danielgatis/rembg](https://github.com/danielgatis/rembg) 与 [kohler/gifsicle](https://github.com/kohler/gifsicle)（可选外部工具，不随本仓库分发）。

- 本项目为非官方开源工具，与 Valve Corporation / Steam 无任何隶属关系，仅用于个人主页合法美化展示，请遵守 [Steam 订户协议](https://store.steampowered.com/subscriber_agreement/)。
- 请勿将个人 `~/.steam-showcase/edge_profile/` 登录态目录分享或上传至公开仓库。

**Author**: [Laz1do](https://github.com/Laz1do) · **License**: [MIT](./LICENSE)
