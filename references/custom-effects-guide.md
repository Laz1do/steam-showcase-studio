# 自定义动态特效开发指南 (`--custom-effect`)

当用户想要内置特效以外的**个性化定制动效**（如局部瞳孔发光、剑气/刀光扫掠、飘落樱花瓣、赛博 HUD 扫描框、音频频谱条、粒子聚散、故障转场等），只需编写一个独立的 Python 脚本并通过 `--custom-effect <脚本路径>` 挂载即可，无需重写任何切片、背景融合、`<5MB` 压制或十六进制修补逻辑。

---

## 一、插件接口规范

脚本只需导出一个函数 `apply(frames, ctx)`：

```python
from typing import List
from PIL import Image

def apply(frames: List[Image.Image], ctx) -> List[Image.Image]:
    """
    参数:
        frames: List[PIL.Image.Image]  # RGBA 模式，长度 N >= 1，尺寸均为 (ctx.width, ctx.height)
        ctx: EffectContext
            - ctx.width (int): 画布宽（featured=630, artwork=615, workshop=766）
            - ctx.height (int): 画布高
            - ctx.fps (float): 帧率
            - ctx.duration (float): 总循环时长（秒）
            - ctx.spec (ShowcaseSpec): 展柜规格（可读取 ctx.spec.slices 获取各片 x/width，精准避开 9px/4px 缝隙！）
            - ctx.params (dict): 来自命令行 --effect-opt key=val 或 --effect-json 的自定义参数
            - ctx.parse_color(hex_str, default) -> (R, G, B)
            - ctx.load_font(size, path=None) -> ImageFont
            - ctx.bilinear_sample(arr, map_x, map_y, wrap=False) -> uint8 ndarray (纯 NumPy 双线性重采样)

    返回:
        List[PIL.Image.Image] 或 List[np.ndarray (H, W, 4) uint8 RGBA]
    """
    ...
```

调用方式（可与内置特效串联，按先内置、后自定义顺序执行）：
```powershell
python "<SKILL_DIR>/scripts/steam_showcase.py" build -m artwork -i "art.png" `
  --duration 4.0 --fps 16 --effect breathe `
  --custom-effect "my_custom_fx.py" `
  --effect-opt color=#ff4d8d --effect-opt intensity=1.2 `
  -o "out_custom"
```

---

## 二、高质量定制特效的 4 条黄金法则

1. **数学严格无缝循环（禁止首尾跳变）**：
   - 定义归一化相位 `t = idx / len(frames)`（区间 `[0, 1)`）。
   - 周期性运动用 `math.sin(2 * math.pi * k * t + phi)`（`k` 必须为整数）。
   - 位移/粒子穿屏用整周期取模 `(pos0 + k * span * t) % span`（`k` 为整数）。
   - 一次性爆发效果（如剑光/故障/闪烁）用高斯包络 `math.exp(-((t - t0) / sigma) ** 2)`，注意在 `t=0` 与 `t=1` 处衰减到接近 `0`。

2. **为 GIF `< 5MB` 体积留余量（极重要！）**：
   - FFmpeg 使用 `+transdiff` 仅编码帧间变化区域。**画面中保持静止的像素越多，GIF 体积越小、画质越高！**
   - 避免每帧全图随机噪点；局部动效（眼睛发光、武器流光、底部频谱、稀疏飘浮粒子、局部头发摇曳）比全图高频噪点体积小 5–10 倍，且更容易在 256 色 + 20fps 下轻松 `< 3 MB`。
   - 色彩渐变过渡尽量克制，避免每帧产生几百种新颜色导致 256 色调色盘抖动。

3. **感知展柜缝隙（双联 & 5 格专属优化）**：
   - 双联展柜（`artwork` / `screenshot`）在 `x ∈ [506, 515)` 之间有 `9px` 空白缝隙；重要主体元素（如文字、核心 HUD、瞄准镜）应放在 `ctx.spec.slices[0]`（主图 `0..506`）内，而连贯光效/粒子可以自然跨过整个画布营造“破框感”。

4. **性能优先（纯 NumPy 向量化 + Pillow）**：
   - 空间变形（波浪、呼吸、局部液化、径向缩放）用 `np.mgrid` + `ctx.bilinear_sample(...)`，避免 Python 像素级双层 `for` 循环。
   - 矢量图形/发光线条用 `ImageDraw` 画在透明层，再用 `ImageFilter.GaussianBlur(radius=...)` 生成柔和辉光后 `Image.alpha_composite` 叠加。

---

## 三、常见定制特效设计速查

| 用户想要的效果 | 核心实现思路 |
| :--- | :--- |
| **局部区域发光**（如眼睛/武器/符文） | 按 `--effect-opt box=x0,y0,x1,y1` 或色彩掩码提取区域 → 高斯模糊染色 → 随 `sin(2πt)` 叠加呼吸/电光脉冲 |
| **刀光 / 能量斩击扫掠** | 用高光斜带 `(x*cosθ + y*sinθ - sweep(t))` 的窄高斯包络 + 沿切线飞散的少量火星粒子，只在 `t ∈ [0.25, 0.55]` 爆发 |
| **音频频谱条 / 科技 HUD** | 见内置模板 [example_pulse_aura.py](../scripts/custom_effects/example_pulse_aura.py)，可叠加角落坐标框、旋转雷达环、心跳波形线 |
| **花瓣 / 羽毛 / 飘雪带旋转** | 多边形花瓣随 `t` 绕自身中心旋转 + 水平正弦摆动 + 整数周期下落，分前后两景（背景层轻微模糊制造景深） |
| **局部飘动（头发 / 披风）** | 用羽化蒙版限定变形区域，区域内施加行波 `dx = amp * mask * sin(2πy/λ - 2πt)`，其余背景与面部保持纹丝不动（超省体积！） |
| **老电影 / CRT 复古滤镜** | 柔和暗角 + 极轻色差偏移 + 缓慢滚动的一道亮扫描带（用整周期 `y = (t * h) % h`） |
