---
name: yearflip
description: 生成卡点年度总结视频：用户给照片（和可选的音乐/歌词/配文/谢幕文字），自动设计封面、开场翻页牌、照片按鼓点或人声起句切图、谢幕滚动，导出 MP4。适用于「年度总结视频」「拖照片出片」「照片卡点视频」「年终回顾视频」等请求。纯音乐按鼓点卡点，有人声+歌词时按人声起句卡点。
---

# YearFlip 年度总结视频生成器（Agent Skill）

把一堆照片做成卡点年度总结 MP4：封面（可设计）→ 开场星空翻页牌
（GOOD BYE 年份 → HELLO 下一年，烟花 + 标题盖章）→ 照片快闪
（切图落在音乐鼓点/人声起句上）→ 谢幕文字滚动。
默认横屏 1920×1080，可切竖屏 1080×1920（发抖音）。照片只在本地处理。

## 前置检查

- 需要 `ffmpeg` 在 PATH（或 `--ffmpeg 路径`）、Python 3.10+、`Pillow`、`numpy`。
  缺依赖时先装：`pip install Pillow numpy`；Linux 还需中文字体
  （`fonts-noto-cjk`），Windows/macOS 用系统字体即可。
- 人声卡点额外需要 `faster-whisper`（可选，首次运行下载模型）。
  没装时不要假装人声卡点：工具会自动改用鼓点卡点并在报告里明说。

## 工作流程

1. **收集输入**：照片文件或文件夹（顺序即播放顺序，建议 12–40 张）；
   必需：用户自己导入的歌曲（没有内置 BGM 选项；用户没给音乐时先向他要，
   不要自行配版权歌曲，也不要打包任何版权歌曲进交付物）。
   可选：歌词文本、每张配文、谢幕文字、年份、标题。
2. **先分析卡点**，把结果报给用户确认：
   ```bash
   python3 scripts/generate.py 照片文件夹 --music 歌.mp3 --analyze-only
   ```
   输出 JSON：`mode`（beat/vocal/uniform-fallback）、`bpm`、切点时刻。
   - 纯音乐：`--beat-mode beat`，鼓点由谱通量 onset + 节拍跟踪实测，
     不套固定 BPM。
   - 有人声且有歌词：加 `--lyrics 歌词.txt`（每行一句），按人声起句切图。
   - `uniform-fallback` 表示拍点太少已回落均匀节奏，必须如实告诉用户。
3. **设计开头**（封面固定翻页牌，和用户确认样式，或按其偏好选）：
   `--intro-card dark|gold|red|glass`（翻页卡样式）、
   `--intro-particles fireworks,stars,snow,petals,gold`（粒子多选，逗号组合，空=无）、
   `--intro-bg navy|black|purple|warm|teal|aurora|photo`（背景，photo 需 `--intro-bg-photo 照片`）、
   `--intro-card-anim drop|rise|fade`、`--intro-title-anim stamp|fade|rise`、
   `--intro-year-anim flip|roll|fade|zoom`（年份过渡）、
   `--intro-element 贴纸.png --intro-element-pos bottom-right|bottom-left|top-right|top-left|top-center --intro-element-size small|medium|large`（用户自加元素）、
   `--accent gold|red|blue|green|pink|white`、`--cover-subtitle 副标题`、
   `--cover-out 封面.jpg`（同时导出封面图）。
4. **渲染**：
   ```bash
   python3 scripts/generate.py 照片文件夹 -o 年度总结.mp4 \
     --music 歌.mp3 --captions 配文.txt --credits 谢幕.txt \
     --cover-out 封面.jpg \
     --alignment-cache alignment.json
   ```
   1080p 渲染约 1–4 分钟。`--alignment-cache` 缓存对齐结果，
   改版式重跑时复用、不重算（尤其人声对齐贵）。
5. **验证再交付**：用 ffprobe 核对时长/分辨率/音轨；抽 2–3 帧
   （封面、开场、照片段）目检；报告卡点模式、BPM、时长。
   没听过成片不要声称「已验证同步」，只能说切点来自实测拍点。

## 常用参数

| 参数 | 说明 |
|---|---|
| `--aspect horizontal\|vertical` | 横屏（默认）/ 竖屏 |
| `--beats-per-photo 2` | 几拍一张照片（1/2/3/4，默认 2），切点自动对齐鼓点 |
| `--target-duration 30` | 目标视频时长（秒），切点吸附鼓点 |
| `--photo-motion fade\|zoom\|cut` | 照片切换：平滑过渡（默认）/推拉缩放/直接切换 |
| `--intro-hold-beats 6` | 开头翻页牌多停留几拍（期间粒子动画继续） |
| `--smart-sort` | 按图片类型+色调智能排序（输出 JSON） |
| `--crop-watermark` | 自动裁剪照片边角水印（默认关，手动开） |
| `--per-photo 0.76` | 无音乐/均匀模式每张秒数 |
| `--beat-mode auto\|beat\|vocal\|uniform` | 卡点方式，默认 auto |
| `--music-start 12.5` | 音乐从第几秒开始用 |
| `--captions 文件` | 每张配文，每行一张，空行跳过 |
| `--credits 文件` / `--no-credits` | 谢幕文字（`{year}`/`{next_year}` 自动替换） |
| `--year 2026 --title 年度总结` | 年份与开场大字 |
| `--width/--height` | 自定义分辨率（快速预览可用 540×960） |

完整参数：`python3 scripts/generate.py --help`。细节见 `references/usage.md`。

## 图形界面（给人用）

`python3 scripts/app.py` 启动本地网页：拖照片、设计封面（实时预览+下载）、
填配文/歌词/谢幕、选卡点方式、生成并下载。适合让用户自己操作时交付。

## 注意

- 音乐由用户自己导入，注意版权提醒；没有内置 BGM。
- 照片完整显示不裁剪（空余同图模糊填充）；谢幕与照片分隔（横屏右侧面板/竖屏底部面板），滚动速度跟随视频时长；结尾 3.2 秒 HELLO 下一年 + 音乐淡出。
- 照片顺序 = 输入顺序；文件夹模式按文件名排序，建议先重命名为 01、02…。
- 切点间隔被限制在 0.35–2.2 秒，照片太多而音乐太短时后段会按末拍间隔外推，
  报告里能看到全部切点，必要时建议用户加照片或换长一点的音乐片段。
