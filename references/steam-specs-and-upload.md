# Steam 动态展柜技术规格、十六进制原理与上传全指南

> 所有像素尺寸与偏移坐标均参照 `sapic/sapic` (Steam.Design, 2026-10 实测)、`AstralunaProject/steam-artwork-sync` 及 `bbfox0703/SteamGifCropper` 开源代码核验。

---

## 一、展柜精确像素与背景对齐坐标

Steam 个人资料页主容器居中显示，宽度为 **`976 px`**。在常见的 `1920×1080`（或任意宽 `W`）个人资料背景上，记 `halfW = floor(W / 2)`：

| 展柜类型 (`--mode`) | 导出切片与宽度 | 缝隙 | 画布总宽 | 对齐 `1920px` 背景坐标 `(x, y)` | 说明 |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **精选艺术作品** (`featured`) | `featured_artwork.gif`: **630 px** | 无 | **630 px** | `(495, 256)` (`halfW - 465`) | 单图完整无割裂，高度自由 |
| **艺术作品双联** (`artwork`) | `artwork_main.gif`: **506 px**<br>`artwork_side.gif`: **100 px** | **9 px** | **615 px** | 主 `(495, 256)`<br>侧 `(1010, 256)` (`halfW + 50`) | 两图必须**等高**；旧模板用 8px 缝时可加 `--gap 8` |
| **屏幕截图双联** (`screenshot`) | `screenshot_main.gif`: **506 px**<br>`screenshot_side.gif`: **100 px** | **9 px** | **615 px** | 同上 | 控制台加 `file_type=5` 伪装为截图 |
| **创意工坊 5 格** (`workshop`) | `workshop_1..5.gif`: 每张 **150 px** | **4 px** | **766 px** | 从背景取 `630px` 宽后等比放大至 `766px` | Steam 展示时每张自动缩放到约 `122 px`；亦支持 `774px`（6px 缝） |
| **联动头像** (`--with-avatar`) | `avatar.png` / `avatar.gif`: **164×164** | — | **164 px** | `(498, 36)` (`halfW - 462`) | 仅开启 `--bg --with-avatar` 时同步裁出 |

*注：512×512 的平铺型 Steam 背景会自动平铺后再按上述坐标裁切。*

---

## 二、Steam 硬性限制与 GIF 二进制修补原理

1. **格式限制**：社区艺术作品与创意工坊仅接受 `.gif` / `.png` / `.jpg`，**不接受 `.webm` 或 `.mp4`**。
2. **文件大小上限**：单文件严格 **≤ 5 MB**（`5,242,880` 字节）。本工具默认以 **`4.90 MB`** 为目标留出冗余。
3. **GIF 尾字节修补 (`0x3B` → `0x21`)**：
   - 标准 GIF 文件末尾以 `0x3B`（Trailer）结束。
   - 上传长图到 Steam 时，将最后一个字节改为 `0x21`（Extension Introducer），可防止 Steam 后台解析器对图片执行二次缩放/裁切或在底部添加黑边，使长图以原始比例完整铺满展柜宽度。
   - 浏览器渲染时忽略缺失的 `0x3B` 照常循环播放；**但如果要重新用 PS/AE/ImageMagick 编辑已修补的 GIF，需先运行 `patch restore` 还原为 `0x3B`**（本工具的 `media.py` 已内置自动内存兼容，无需手动还原）。
4. **创意工坊 5 格展柜 100px 透明填充 + 逻辑屏高度回写**：
   - 创意工坊 5 格上传非正方形长图时，容易触发 Steam 方形裁切或底部黑条。
   - 标准解法：将每片 GIF 帧画布底部延伸 **`100 px` 透明区**，编码完成后把 GIF Header 的 **Logical Screen Height（第 8–9 字节，小端 `uint16`）改回原始高度 `H`**，再将尾字节设为 `0x21`。浏览器按逻辑高度 `H` 渲染无多余透明边，同时安全绕过 Steam 裁切。
5. **动态背景循环同步（Bresenham 厘秒分配）**：
   - GIF 帧延时最小单位是 `1 cs = 10 ms`（无法表达 30fps 的 `33.33 ms`），直接导出几秒后就会与 Steam 动态 WebM 背景错位。
   - 本工具精确读取背景循环总时长 `T`，用 Bresenham 算法把 `round(T * 100)` 厘秒均匀分配到每一帧的 Graphic Control Extension（`0x21 0xF9` 块偏移 `+4` 处），保证总循环时长与背景严丝合缝。
   - 如背景开启了 Steam 游戏主题（`backdrop-filter: blur(20px)` + `rgba(0,0,0,0.3)`），加 `--glass 20 --glass-dark 0.30` 即可消除展柜四周的磨砂接缝。

---

## 三、如何获取 Steam 个人资料背景直链（供 `--bg` 使用）

1. **Steam 点数商店 / 库存**：
   - 在浏览器中打开 Steam 个人资料页或点数商店背景预览页 → 右键页面背景“检查”（F12）→ 在 Elements/Network 中查找 `.webm`、`.mp4` 或 `.jpg`（通常在 `shared.fastly.steamstatic.com` 或 `cdn.akamai.steamstatic.com` 下）。
2. **第三方速查**：
   - 打开 `https://steam.design/` 登录或搜索背景名，即可直接获取高清背景直链。
3. 直接把该 URL 传给 `--bg "https://..."`，工具会自动下载并缓存到本地输出目录。

---

## 四、Steam 网页端上传流程与 F12 控制台代码

**前提**：Steam 账号等级需 **≥ 10 级**（每 10 级解锁 1 个展柜，也可在点数商店花点数额外购买展柜栏位）。

**统一上传入口（浏览器登录网页版 Steam）**：
```text
https://steamcommunity.com/sharedfiles/edititem/767/3/
```

**操作步骤**：
1. 填写标题（若想隐藏标题，见下方“空白标题”），选择对应切片 GIF 文件，勾选“我保证此艺术作品是我创作的”。**先不要点“保存并继续”！**
2. 按 `F12`（或右键 → 检查）切换到 **Console（控制台）**。
   - 若 Chrome / Edge / Firefox 首次粘贴弹出警告，先输入 `allow pasting` 回车解锁。
3. 粘贴并回车执行对应展柜代码：

### 1. 精选艺术作品展柜 / 艺术作品双联展柜（长图突破）
```javascript
$J('#image_width').val(1000).attr('id',''),$J('#image_height').val(1).attr('id','');
```
备用原生 JS：
```javascript
document.getElementsByName("image_width")[0].value=1000;document.getElementsByName("image_height")[0].value=1;
```

### 2. 创意工坊展柜（5 格依次上传，每张都要执行一次）
```javascript
$J('[name=consumer_app_id]').val(480);$J('[name=file_type]').val(0);$J('[name=visibility]').val(0);
```
备用写法：
```javascript
$J('#ConsumerAppID').val(480),$J('[name=file_type]').val(0),$J('[name=visibility]').val(0);
```

### 3. 屏幕截图展柜（长图伪装截图）
```javascript
$J('#image_width').val(1000).attr('id',''),$J('#image_height').val(1).attr('id',''),$J('[name=file_type]').val(5);
```

### 4. 指南展柜（扩展参考）
```javascript
$J('#ConsumerAppID').val(767);$J('[name=file_type]').val(9);$J('[name=visibility]').val(0);
```

### 5. 空白标题（让展柜下方不显示作品名字）
在控制台运行：
```javascript
v_trim=_=>{return _},$J('#title').val(' \n'+Array.from(Array(126),_=>'\t').join(''));
```
或直接复制隐形字符 `󠀡`（Unicode `U+E0021`）粘贴到标题输入框。

---

## 五、常见问题与避坑清单

| 现象 | 原因 | 解决方法 |
| :--- | :--- | :--- |
| 双联展柜右侧多出 2 个空小格，长图被压扁 | Steam 艺术作品展柜默认右侧是 3 个叠放小格 | 把右侧 **3 个小格全部选成同一张 `artwork_side.gif`** 并保存，Steam 会自动合并去重只留 1 个长格 |
| 上传报错或上传后变成静态不动图 | 单文件超过 `5 MB` 或未正确压缩 | 检查 `manifest.json`，缩短 `--duration` / 降低 `--height` / 设 `--target-mb 4.8` 重新生成 |
| 上传后图片缩成一小条或高度异常 | 漏跑了 F12 控制台代码，或未勾选原创就刷新导致代码失效 | 重新进入上传页，选文件后**立刻**跑控制台代码，不要刷新页面直接点“保存并继续” |
| 创意工坊 5 格图底部有黑条或被裁成正方形 | 缺少 100px 透明填充 + 高度回写或 `0x21` 尾字节 | 保持默认的 `--workshop-pad 100` 且不要传 `--no-patch` |
| 动态背景展柜和 Steam 背景画面播放几秒后错位 | 浏览器切标签页会暂停 WebM 但 GIF 继续跑，或帧率不对齐 | 1) 用 `--bg` 自动 Bresenham 同步循环时长；2) 加 `--effect frame` 细流光边框或暗角自然隐藏接缝 |
| 上传页提示标题为空无法保存 | Steam 前端会 trim 普通空格 | 使用上方“空白标题”控制台代码或 `U+E0021` 隐形字符 |
