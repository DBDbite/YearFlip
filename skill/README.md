# YearFlip · Agent Skill

拖照片，卡点出片。给 AI Agent 用的 Skill：照片 + 用户自己导入的歌曲
（可选歌词/配文）→ 封面设计 + 开场翻页牌 + 照片按鼓点（纯音乐）或人声起句
（有人声+歌词）切图 + 谢幕滚动 + 结尾淡出 → MP4。
默认横屏 1920×1080，可竖屏 1080×1920。没有内置 BGM，音乐由用户导入。

- Agent 入口：`SKILL.md`
- 引擎：`scripts/generate.py`（CLI）、`scripts/app.py`（本地网页界面）
- 依赖：ffmpeg、Python 3.10+、Pillow、numpy；人声卡点可选 faster-whisper
- 照片只在本地处理，不上传

快速试：
```bash
python3 scripts/generate.py 照片文件夹 --music 你的歌.mp3 --analyze-only
python3 scripts/generate.py 照片文件夹 -o 年度总结.mp4 --music 你的歌.mp3 --cover-out 封面.jpg
```
