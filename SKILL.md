---
name: steam-showcase-studio
description: >-
  Steam Showcase Studio：跨平台全自动定制并上传 Steam 个人资料展柜（支持精选艺术展柜 630px、艺术作品展柜 506+9+100px、
  创意工坊 5 格展柜 766px、屏幕截图展柜；严格区分动态/静态、不抠图/AI动漫抠图融合 Steam 主页背景、
  内置动效与自定义 Python 特效插件；自动压制至 ≤5MB、修补 0x3B→0x21 尾字节、零 F12 自动上传并装进
  Steam 展柜）。适用于 Antigravity、WorkBuddy(DeepSeek)、Claude Code、Cursor 等任意支持 Skill 的
  Agent 环境。当用户要求制作、裁剪、抠图、动态化、压缩或上传 Steam 展柜时调用。
---

# Steam Showcase Studio（Steam 展柜定制技能）

> **路径约定**：下文中的 `<SKILL_DIR>` 指本 `SKILL.md` 所在的目录。执行命令前先确认本技能所在目录，**禁止硬编码特定盘符或用户名**；用户说“下载里最新素材”时动态取 `~/Downloads`（Windows 为 `%USERPROFILE%\Downloads`）最新修改的媒体文件。

---

## 第一步：导入素材后的 5 大清晰功能分区

当用户导入/提供了一个文件，但**尚未说明具体选项**时，用以下 **5 个独立清晰的模块** 简明询问（已明确的部分直接跳过，不要重复追问）：

| 分区 | 可选项 | 对应参数 |
| :--- | :--- | :--- |
| **1. 展柜类型**（4 选 1） | • **艺术作品展柜**（左 `506px` + `9px` 缝 + 右 `100px` 双联）<br>• **精选艺术展柜**（单张 `630px` 完整无割裂大图）<br>• **创意工坊展柜**（`766px` 五等分 5 格拼接 + 防裁切填充）<br>• **屏幕截图展柜**（双联 `506+9+100`，`file_type=5`） | `-m artwork`<br>`-m featured`<br>`-m workshop`<br>`-m screenshot` |
| **2. 是否动态**（2 选 1） | • **动态展柜**（默认）：视频/GIF 保原动画；静态图可加无缝循环动效<br>• **静态展柜**：只取单帧高清（艺术/精选/截图输出无损 24-bit PNG） | 默认动态<br>`--static` |
| **3. 是否抠图与背景** | • **不抠图**（默认）：保留原画面直接切片<br>• **AI 动漫抠图**：`isnet-anime` 精准扣出动漫人物并融合背景<br>• **暗底去黑**：黑底立绘/特效素材去黑融合<br>*(仅开启抠图时需选背景：`--bg auto` 自动同步用户当前 Steam 主页背景+磨砂玻璃，或指定背景路径/直链)* | `-i "<素材>"`<br>`--bg auto --fg "<素材>" --blend ai`<br>`--blend auto-dark` |
| **4. 动效与装饰**（可选） | • 内置动效（仅动态时可选）：`breathe` 呼吸、`glow` 微光、`particles` 粒子（`stardust`/`sakura`/`embers`/`snow`）、`rain` 雨丝、`wind` 风吹、`ripple` 水波纹、`glitch` 故障、`kenburns` 运镜、`frame` 流光边框、`vignette` 暗角<br>• 定制特效：写独立 Python 插件（见 [custom-effects-guide.md](./references/custom-effects-guide.md)）<br>• 文字/构图：`--height` 高度、`--start`/`--duration` 裁剪、`--title`/`--watermark`、`--with-avatar` 联动头像 | `--effect ...`<br>`--custom-effect "<fx.py>"` |
| **5. 交付与自动化**（3 选 1） | • **仅本地生成**：导出成品图 + 离线仿 Steam 预览页 `preview.html`<br>• **生成 + 自动上传 Steam**：零 F12 批量上传所有切片<br>• **生成 + 自动上传 + 自动装进展柜**：0 点击直接装备保存并截图验收 | 默认仅本地<br>`--upload`<br>`--upload --auto-equip` |

---

## 第二步：环境检查（首次在陌生机器或新环境运行时）

```bash
python "<SKILL_DIR>/scripts/steam_showcase.py" info
```
如缺 Python 依赖，一条命令安装（无需手动装 FFmpeg 或 Chrome 浏览器）：
```bash
python -m pip install -r "<SKILL_DIR>/requirements.txt"
```
> 共享运行时目录为 `~/.steam-showcase/`（自动共享登录态 `edge_profile`、`models/isnet-anime.onnx` 与 `bin/gifsicle.exe`，无论在 WorkBuddy、Antigravity 还是命令行调用都共用同一份登录态和模型，无需重复扫码或重复下载）。

---

## 第三步：按场景一键执行（标准命令模板）

所有模式统一入口：`<SKILL_DIR>/scripts/steam_showcase.py`

### 场景 1：视频 / GIF → 动态展柜（不抠图）
```bash
# 艺术作品双联展柜（生成 + 运动自适应变帧 + 静默上传 + 自动装柜；加 --json 输出严格结构化 JSON）
python -B "<SKILL_DIR>/scripts/steam_showcase.py" build -m artwork -i "<素材路径>" --motion-adaptive -o "<输出目录>" --upload --auto-equip --json

# 精选艺术展柜（单张 630px，截取 2.0s~6.5s）
python "<SKILL_DIR>/scripts/steam_showcase.py" build -m featured -i "<素材路径>" --start 2.0 --duration 4.5 -o "<输出目录>" --upload --auto-equip

# 创意工坊 5 格展柜（766px 五等分 + 100px 防黑边填充 + 高度回写 + 0x21）
python "<SKILL_DIR>/scripts/steam_showcase.py" build -m workshop -i "<素材路径>" --duration 4.0 -o "<输出目录>" --upload --auto-equip
```

### 场景 2：静态图 → 静态高清展柜（不动态）
```bash
# 艺术作品 / 精选展柜自动导出无损 24-bit PNG（≤5MB）
python "<SKILL_DIR>/scripts/steam_showcase.py" build -m artwork -i "<图片路径>" --static -o "<输出目录>" --upload --auto-equip
```

### 场景 3：静态图 → 动态特效展柜（不抠图，加动效）
```bash
# 呼吸 + 微光 + 樱花飘落（4 秒循环 @ 16fps）
python "<SKILL_DIR>/scripts/steam_showcase.py" build -m featured -i "<图片路径>" \
  --duration 4.0 --fps 16 --effect breathe,glow,particles \
  --effect-opt particles_style=sakura -o "<输出目录>" --upload --auto-equip
```

### 场景 4：AI 动漫抠图 + 自动融合 Steam 主页背景（隐形展柜）
> **模型下载确认规则（强制）**：调用 AI 抠图前，先看 `info` 返回的 `ai_model` 是否为 `null`（或在命令报错出现 `[NEED_USER_CONFIRM]` 时）。若本地没有 `isnet-anime.onnx`（约 176 MB），**禁止静默下载**，必须先询问用户是否同意下载（内置 `hf-mirror` → `gh-proxy` → `GitHub` 三源兜底 + MD5 校验）：
> - 用户同意下载：在命令中追加 `--download-ai-model`（或先跑 `download-model`）；
> - 用户不下载：改用不依赖模型的 `--blend auto-dark`（暗底去黑）或 `--blend alpha`（透明 PNG）。

```bash
# --bg auto 自动抓取用户当前 Steam 主页动态/静态背景与游戏主题磨砂玻璃参数（AI 抠图自动启用边缘环境光融合，--no-light-wrap 可关闭）
python -B "<SKILL_DIR>/scripts/steam_showcase.py" build -m artwork \
  --bg auto --fg "<角色图/立绘>" --blend ai --fg-scale 0.96 --with-avatar \
  -o "<输出目录>" --upload --auto-equip
```
*(若首次缺模型且用户已同意下载，在末尾追加 `--download-ai-model`；可加 `--no-auto-glass` 关闭磨砂玻璃，或用 `--effect glow,particles` 再叠加氛围粒子。)*

### 场景 5：独立辅助命令
```bash
# 探测当前 Steam 主页背景与磨砂参数
python "<SKILL_DIR>/scripts/steam_showcase.py" fetch-bg

# 单独 AI 动漫抠图导出透明 PNG
python "<SKILL_DIR>/scripts/steam_showcase.py" cutout "<立绘.jpg>" -o "<透明人像.png>"

# 管理 Steam 账号登录态 / 补传目录 / 单独装柜（支持 --dry-run 只读校验）
python "<SKILL_DIR>/scripts/steam_showcase.py" check-login
python "<SKILL_DIR>/scripts/steam_showcase.py" login [--force]
python "<SKILL_DIR>/scripts/steam_showcase.py" logout
python "<SKILL_DIR>/scripts/steam_showcase.py" upload "<输出目录>" --auto-equip
python "<SKILL_DIR>/scripts/steam_showcase.py" equip "<输出目录>" [--equip-slot 2] [--dry-run]

# 批量处理整个素材文件夹或 batch.json（生成统一总览页 batch_overview.html）
python -B "<SKILL_DIR>/scripts/steam_showcase.py" batch "<素材目录或batch.json>" -m artwork -o "<批量输出目录>" --json

# 全部命令支持 --json 输出结构化结果；也可启动零依赖 MCP Server:
python -B "<SKILL_DIR>/scripts/mcp_server.py"

# 批量检查 / 修补(0x3B→0x21) / 还原(0x21→0x3B) GIF 尾字节
python -B "<SKILL_DIR>/scripts/steam_showcase.py" patch inspect|patch|restore "<a.gif>"
```

---

## 第四步：质量校验与异常兜底（必须执行）

1. **检查 `manifest.json`**：确认每个导出文件 `within_5mb == true` 且 GIF 文件 `tail_patched == true`。
2. **检查 `uploaded_items.json` 与 `equipped_result.json`**（开启上传/装柜时）：确认每个切片均获得 `filedetails/?id=...` 且主页核验命中。
   - **首次未登录 / 登录态过期**：若在无头/后台环境运行检测到未登录，脚本会明确报错提示；此时引导用户双击输出目录内的 `一键上传到Steam.bat` 在前台 Edge 扫一次 Steam 二维码，登录态即保存到 `~/.steam-showcase/edge_profile`，后续永久全自动免扫。
   - **槽位保护**：`--auto-equip` 优先复用已有同类型展柜槽位，否则认领首个 `<未选择>` 空槽，绝不误覆盖无关展柜；若无空槽，请用户指定 `--equip-slot N`。
3. **最终交付**：简明汇报每片尺寸/帧率/色数/体积、生成的本地预览页 `preview.html` 路径，以及 Steam 个人主页或作品链接。

---

## 本地可视化工作台（脱离 AI 对话也能用）
- **可视化网页工作台**：双击或拖入素材到 [一键制作.bat](./一键制作.bat)（运行 [studio.py](./scripts/studio.py)），终端显示本地地址供用户复制打开（默认不自动弹浏览器），支持页面内登录 / 退出 Steam 账号与实时日志预览。
- **纯终端向导**：`python "<SKILL_DIR>/scripts/quick_run.py"`。
- **参考文档**：[steam-specs-and-upload.md](./references/steam-specs-and-upload.md)（像素规范、十六进制原理、F12 备用代码）、[custom-effects-guide.md](./references/custom-effects-guide.md)（定制动态特效插件规范）。
