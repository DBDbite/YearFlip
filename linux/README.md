# 年度总结视频生成器（Linux 版）

拖照片，卡点出片：封面设计 + 开场翻页牌（GOOD BYE 年份 → HELLO 下一年）
+ 照片快闪 + 每张配文 + 谢幕滚动。照片只在本机处理，不上传。

## 快速开始（图形界面）
```bash
./run.sh
```
浏览器会自动打开：拖入照片 → 设计封面 → 选音乐/卡点方式 → 生成 → 下载 MP4。
依赖：ffmpeg、中文字体（fonts-noto-cjk）；Pillow/numpy 缺失时脚本会自动建 venv 装。

## 命令行
```bash
python3 generate.py 照片文件夹 -o 年度总结.mp4
python3 generate.py 照片文件夹 -o 年度总结.mp4 --aspect horizontal
# 用自己的纯音乐，自动按鼓点卡点：
python3 generate.py 照片文件夹 -o 年度总结.mp4 --music 歌.mp3 --beat-mode beat
# 有人声+歌词，按人声起句卡点（需 pip install faster-whisper）：
python3 generate.py 照片文件夹 -o 年度总结.mp4 --music 歌.mp3 --lyrics 歌词.txt
# 先只看卡点分析，不渲染：
python3 generate.py 照片文件夹 --music 歌.mp3 --analyze-only
# 封面：
python3 generate.py 照片文件夹 -o 年度总结.mp4 --cover-style collage \
  --accent blue --cover-hold 1.2 --cover-out 封面.jpg
```
全部参数：`python3 generate.py --help`

## 卡点说明
- 内置 BGM 为原创合成节拍，切图与鼓点严格对齐，可放心发布。
- 自己的音乐：纯音乐自动检测鼓点（谱通量 onset + 节拍跟踪，不套固定 BPM）；
  有人声且给了歌词、装有 faster-whisper 时按人声起句切图；
  拍点太少会回落均匀节奏并明说，不假装卡上了。
- `--alignment-cache alignment.json` 可缓存对齐结果，改版式重跑不重算。
