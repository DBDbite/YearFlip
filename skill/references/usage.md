# 使用细节

## 卡点原理

- **纯音乐鼓点**：ffmpeg 解码单声道 → 谱通量 onset 包络 → 自相关估 BPM
  （60–190，带倍频惩罚）→ Ellis 动态规划节拍跟踪 → 每 2 拍切一张照片。
  开场在第一个可用强拍结束，第一张照片落在拍上；开场动画按实际长度等比缩放。
  实测：120/108/96 BPM 纯音乐检出误差 ≤1.5 BPM。
- **人声起句**：faster-whisper 词级时间戳与歌词行首逐字对齐，行首时刻作切点
  （借鉴 SongLyricStudio 的人声卡点经验：实测时间、不套现成时间轴、
  对齐结果缓存复用、低置信明说）。
- **回落**：可用切点不足时回落均匀节奏，报告 `mode=uniform-fallback` 并附说明。

## 封面设计

- `poster`：封面图全幅 + 暗渐变 + GOOD BYE 年份 / 大标题 / 副标题 / HELLO 下一年。
- `collage`：前 12 张照片拼贴 + 底部标题带。
- `flip`：星空翻页牌定格。
- 点缀色：gold/red/blue/green/pink/white。`--cover-out` 导出 JPG，
  `--cover-hold 秒` 让片头先展示封面再进开场动画（音乐蓄势段同步延后）。

## 内容设计

- 每张配文：`--captions` 每行一张，左上角半透明小牌，淡入淡出。
- 谢幕：竖屏底部渐变滚动，横屏右侧黑面板滚动（金色分隔线）。
- 结尾：最后一张压暗 + HELLO 下一年收尾字。

## 故障排查

- 找不到字体：Linux 装 `fonts-noto-cjk`，或 `--font 字体路径`。
- 找不到 ffmpeg：装 ffmpeg 或 `--ffmpeg 路径`；Windows 包自带 `tools/ffmpeg/`。
- 渲染慢：先用 `--width 540 --height 960` 出预览，确认后再出 1080p。
- 人声卡点没生效：检查是否装了 faster-whisper、是否给了 `--lyrics`；
  报告 `note` 字段会说明回落原因。
