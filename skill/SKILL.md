---
name: annual-summary-video
description: 生成卡点年度总结视频：用户给照片（和可选的音乐/歌词/配文/谢幕文字），自动设计封面、开场翻页牌、照片按鼓点或人声起句切图、谢幕滚动，导出 MP4。适用于「年度总结视频」「拖照片出片」「照片卡点视频」「年终回顾视频」等请求。纯音乐按鼓点卡点，有人声+歌词时按人声起句卡点。
---

# 年度总结视频生成器（Agent Skill）

把一堆照片做成卡点年度总结 MP4：封面（可设计）→ 开场星空翻页牌
（GOOD BYE 年份 → HELLO 下一年，烟花 + 标题盖章）→ 照片快闪
（切图落在音乐鼓点/人声起句上）→ 谢幕文字滚动。
默认竖屏 1080×1920（发抖音），可切横屏 1920×1080。照片只在本地处理。

## 前置检查

- 需要 `ffmpeg` 在 PATH（或 `--ffmpeg 路径`）、Python 3.10+、`Pillow`、`numpy`。
  缺依赖时先装：`pip install Pillow numpy`；Linux 还需中文字体
  （`fonts-noto-cjk`），Windows/macOS 用系统字体即可。
- 人声卡点额外需要 `faster-whisper`（可选，首次运行下载模型）。
  没装时不要假装人声卡点：工具会自动改用鼓点卡点并在报告里明说。

## 工作流程

1. **收集输入**：照片文件或文件夹（顺序即播放顺序，建议 12–40 张）；
   可选：用户音乐、歌词文本、每张配文、谢幕文字、年份、标题。
   用户没给音乐时用内置原创 BGM（切图与鼓点严格对齐，可放心发布；
   不要把任何版权歌曲打包进交付物）。
2. **先分析卡点（有用户音乐时）**，把结果报给用户确认：
   ```bash
   python3 scripts/generate.py 照片文件夹 --music 歌.mp3 --analyze-only
   ```
   输出 JSON：`mode`（beat/vocal/uniform-fallback）、`bpm`、切点时刻。
   - 纯音乐：`--beat-mode beat`，鼓点由谱通量 onset + 节拍跟踪实测，
     不套固定 BPM。
   - 有人声且有歌词：加 `--lyrics 歌词.txt`（每行一句），按人声起句切图。
   - `uniform-fallback` 表示拍点太少已回落均匀节奏，必须如实告诉用户。
3. **设计封面**（和用户确认样式，或按其偏好选）：
   `--cover-style poster|collage|flip`、`--accent gold|red|blue|green|pink|white`、
   `--cover-index N`（用第几张照片，0 起）、`--cover-subtitle 文案`、
   `--cover-hold 1.2`（片头先展示封面）、`--cover-out 封面.jpg`（同时导出封面图）。
4. **渲染**：
   ```bash
   python3 scripts/generate.py 照片文件夹 -o 年度总结.mp4 \
     --music 歌.mp3 --captions 配文.txt --credits 谢幕.txt \
     --cover-style poster --cover-hold 1.2 --cover-out 封面.jpg \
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
| `--aspect vertical\|horizontal` | 竖屏（默认）/ 横屏 |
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

- 用户自己的音乐注意版权提醒；内置 BGM 为原创合成，可商用发布。
- 照片顺序 = 输入顺序；文件夹模式按文件名排序，建议先重命名为 01、02…。
- 切点间隔被限制在 0.35–2.2 秒，照片太多而音乐太短时后段会按末拍间隔外推，
  报告里能看到全部切点，必要时建议用户加照片或换长一点的音乐片段。
