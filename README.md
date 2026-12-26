# YearFlip

拖照片出片的年度总结视频生成器。翻页牌开场（GOOD BYE → HELLO）、自动卡点（纯音乐听鼓点 / 有人声按歌词起句）、照片完整显示不裁剪、谢幕滚动、结尾淡出。

## 下载

当前版本 **v1.2.1**（Windows 版 .NET Framework 4.8，系统自带运行时双击即跑）。源码在本仓库，Windows 版在 `desktop/`，Linux 版在 `linux/`。

## 三个版本

- `desktop/` — Windows 桌面软件（C# + WPF），有动画、拖拽排序、智能排序、开头编辑（粒子/背景/年份变换/自定义元素贴纸）。
- `linux/` — Linux 版，`./run.sh` 启动本地网页拖照片出片。
- `skill/` — 给 AI agent 用的 Skill：把这个文件夹给你的 agent，它读 `SKILL.md` 就能调用核心帮你出片。
- `core/` — 共享 Python 核心（Pillow + numpy + ffmpeg），命令行也能直接用。

## 核心用法

```bash
python3 core/generate.py 照片1.jpg 照片2.jpg ... --music 你的音乐.mp3 --out 年度总结.mp4
```

常用参数：`--beats-per-photo 2`（几拍一张）、`--target-duration 60`、`--aspect horizontal|vertical`、`--intro-bg purple`、`--intro-particles fireworks,snow`（可多选）、`--intro-element 贴纸.png`。

照片全程本地处理，不上传。
