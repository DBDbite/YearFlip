#!/usr/bin/env bash
# 年度总结视频生成器（Linux 版）：启动本地网页界面，拖照片出片
set -e
cd "$(dirname "$0")"
if ! command -v ffmpeg >/dev/null; then
  echo "缺 ffmpeg，请先安装：sudo apt install ffmpeg fonts-noto-cjk"
  exit 1
fi
if ! python3 -c "import PIL, numpy" 2>/dev/null; then
  echo "缺 Python 依赖，正在建虚拟环境安装 Pillow/numpy…"
  python3 -m venv .venv
  .venv/bin/pip install -q Pillow numpy
  exec .venv/bin/python app.py "$@"
fi
exec python3 app.py "$@"
