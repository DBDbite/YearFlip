# 使用细节

## 卡点原理

- **纯音乐鼓点**：ffmpeg 解码单声道 → 谱通量 onset 包络 → 自相关估 BPM
  （60–190，带倍频惩罚）→ Ellis 动态规划节拍跟踪。切点用固定拍网格吸附：
  每 N 拍一张（`--beats-per-photo`，默认 2），网格点吸附到最近实测拍点，
  漏检的拍由网格补齐，误差不累积。开头动画（卡片落下/翻页/标题/烟花）
  同样吸附拍点；开头多停留 `--intro-hold-beats` 拍（默认 6），
  停留期间粒子动画继续播放、不定格。
  实测：120/108/96 BPM 纯音乐检出误差 ≤1.5 BPM。
- **人声起句**：faster-whisper small+base 双模型词级时间戳，展开到字级与
  歌词全文 SequenceMatcher 对齐，未匹配行插值不丢行，每行给
  high/mid/low 置信，低置信行号在报告里明说；对齐可缓存复用。
- **目标时长**：`--target-duration 秒` 时切点按目标均分后吸附鼓点。
- **回落**：可用切点不足时回落均匀节奏，报告 `mode=uniform-fallback` 并附说明。

## 开头编辑（封面固定翻页牌）

- 翻页卡样式：`--intro-card dark|gold|red|glass`
- 粒子多选：`--intro-particles fireworks,stars,snow,petals,gold`（逗号组合，空=无）
- 背景：`--intro-bg navy|black|purple|warm|teal|aurora|photo`
  （photo 需 `--intro-bg-photo 照片`，模糊压暗作背景）
- 卡片入场：`--intro-card-anim drop|rise|fade`
- 标题动画：`--intro-title-anim stamp|fade|rise`
- 年份过渡：`--intro-year-anim flip|roll|fade|zoom`
- 自加元素：`--intro-element 贴纸.png` + `--intro-element-pos` 位置
  （bottom-right/bottom-left/top-right/top-left/top-center）
  + `--intro-element-size small|medium|large`
- 点缀色：`--accent gold|red|blue|green|pink|white`；
  副标题：`--cover-subtitle 文案`（开头与封面统一，只显示一行）；
  `--cover-out 封面.jpg` 导出封面图。

## 内容设计

- 照片完整显示不裁剪，空余用同图模糊压暗填充；
  切换动效 `--photo-motion fade|zoom|cut`（默认平滑过渡）。
- 每张配文：`--captions` 每行一张，淡入淡出。
- 谢幕与照片分隔：横屏右侧面板、竖屏底部面板，金线分界；
  滚动速度跟随视频总时长，末行在照片段结束时停在面板中央。
- 结尾：照片播完 3.2 秒星空 HELLO 下一年，音乐同步淡出，最后淡出到黑。
- 智能排序：`--smart-sort` 按图片类型（风景/建筑城市/人像/美食/夜景/
  文档/截图/其他）分组、同类型同色调相邻，输出 JSON 顺序。
- 自动裁水印：`--crop-watermark` 裁照片边角水印带，默认关，手动开。

## 故障排查

- 找不到字体：Linux 装 `fonts-noto-cjk`，或 `--font 字体路径`；视频字体优先宋体。
- 找不到 ffmpeg：装 ffmpeg 或 `--ffmpeg 路径`；Windows 包自带 `tools/ffmpeg/`。
- 渲染慢：先用 `--width 960 --height 540` 出预览，确认后再出 1080p。
- 人声卡点没生效：检查是否装了 faster-whisper、是否给了 `--lyrics`；
  报告 `note` 字段会说明回落原因。
- 没给音乐：没有内置 BGM，先向用户要他自己的歌曲再生成。
