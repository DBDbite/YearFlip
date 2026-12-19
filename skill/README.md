# 年度总结视频生成器 · Agent Skill

拖照片，卡点出片。给 AI Agent 用的 Skill：照片 + 可选音乐/歌词/配文 →
封面设计 + 开场翻页牌 + 照片按鼓点（纯音乐）或人声起句（有人声+歌词）切图
+ 谢幕滚动 → MP4。默认竖屏 1080×1920，可横屏。

- Agent 入口：`SKILL.md`
- 引擎：`scripts/generate.py`（CLI）、`scripts/app.py`（本地网页界面）
- 依赖：ffmpeg、Python 3.10+、Pillow、numpy；人声卡点可选 faster-whisper
- 内置 BGM 为原创合成节拍，可放心发布；照片只在本地处理

快速试：
```bash
python3 scripts/generate.py 照片文件夹 -o 年度总结.mp4 --cover-out 封面.jpg --cover-hold 1.2
python3 scripts/generate.py 照片文件夹 --music 你的纯音乐.mp3 --analyze-only
```
