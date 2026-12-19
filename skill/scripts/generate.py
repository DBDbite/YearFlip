#!/usr/bin/env python3
"""年度总结视频生成器核心引擎。

拖入照片 -> 卡点年度总结 MP4：
  开场 4.2s（星空流星 + 翻页牌 GOOD BYE 年份 -> HELLO 下一年 + 烟花 + 标题盖章）
  照片快闪（每张 2 拍，叠化转场，轻微推拉）
  谢幕文字滚动
  内置原创合成 BGM（节拍与切图严格对齐），也可换用户自己的音乐。

依赖：Python 3.10+、Pillow、numpy、ffmpeg（PATH 里或同目录 tools/ffmpeg/）。
照片只在本地处理，不上传任何服务器。
"""
from __future__ import annotations

import argparse
import difflib
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

INTRO_DUR = 4.2          # 开场时长（秒），第一张照片落在大鼓点上
FLIP_T = 2.697           # 翻页落定时刻
IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}

DEFAULT_CREDITS = [
    "谢谢你，{year}",
    "",
    "所有的相遇、努力、遗憾",
    "都值得被记住",
    "",
    "那些熬过的夜",
    "没说出口的话",
    "突然的惊喜",
    "默默的坚持",
    "都成了这一年的光",
    "",
    "感谢每一个努力的自己",
    "感谢一路同行的人",
    "",
    "愿 {next_year}",
    "顺顺利利、平平安安、心想事成",
    "",
    "山高水长，我们顶峰相见",
    "",
    "— {year}，再见 —",
]

FONT_CANDIDATES = [
    # 宋体优先（用户指定）
    # Windows
    r"C:\Windows\Fonts\simsun.ttc", r"C:\Windows\Fonts\STSONG.TTF",
    r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    # Linux（思源宋体）
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    # macOS
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
]


def find_font(explicit: str | None = None) -> str:
    if explicit:
        if not Path(explicit).exists():
            raise SystemExit(f"字体文件不存在: {explicit}")
        return explicit
    env = os.environ.get("YEAR_REVIEW_FONT")
    if env and Path(env).exists():
        return env
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return p
    raise SystemExit(
        "找不到中文字体。Linux 请装 fonts-noto-cjk，或用 --font 指定字体文件路径。")


def find_ffmpeg(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    here = Path(__file__).resolve().parent
    for cand in [here / "tools" / "ffmpeg" / "ffmpeg.exe",
                 here / "tools" / "ffmpeg" / "ffmpeg",
                 here.parent / "tools" / "ffmpeg" / "ffmpeg.exe",
                 here.parent / "tools" / "ffmpeg" / "ffmpeg",
                 here / "ffmpeg.exe", here / "ffmpeg"]:
        if cand.exists():
            return str(cand)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise SystemExit("找不到 ffmpeg。请安装 ffmpeg 并加入 PATH，或把 ffmpeg 放到 tools/ffmpeg/ 下。")


class Fonts:
    def __init__(self, path: str):
        self.path = path
        self._cache: dict[int, ImageFont.FreeTypeFont] = {}

    def get(self, size: int) -> ImageFont.FreeTypeFont:
        size = max(8, int(size))
        if size not in self._cache:
            self._cache[size] = ImageFont.truetype(self.path, size)
        return self._cache[size]


def text_size(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[int, int]:
    bb = draw.textbbox((0, 0), text, font=font)
    return bb[2] - bb[0], bb[3] - bb[1]


def draw_center(draw, cx, y, text, font, fill):
    w, _ = text_size(draw, text, font)
    draw.text((cx - w / 2, y), text, font=font, fill=fill)


def ease_out_back(x: float, s: float = 1.70158) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def ease_out_cubic(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def clamp01(x: float) -> float:
    return min(max(x, 0.0), 1.0)


# ---------------------------------------------------------------- 音乐合成

def synth_bgm(duration: float, per_photo: float, path: Path,
              beats_per_photo: int = 2,
              intro_dur: float = INTRO_DUR) -> None:
    """原创合成 BGM：开场蓄势 -> 4.2s 大鼓 -> 卡点鼓组+贝斯+琶音。"""
    sr = 44100
    n = int(duration * sr)
    audio = np.zeros((n, 2), dtype=np.float64)
    beat = per_photo / max(1, beats_per_photo)  # 每张照片 N 拍

    def add_tone(freq, start, dur, amp, kind="sine", pan=0.0, decay=3.0):
        i0 = int(start * sr)
        i1 = min(n, int((start + dur) * sr))
        if i1 <= i0:
            return
        t = np.arange(i1 - i0) / sr
        if kind == "sine":
            wave_ = np.sin(2 * np.pi * freq * t)
        elif kind == "tri":
            wave_ = 2 * np.abs(2 * (t * freq - np.floor(t * freq + 0.5))) - 1
        elif kind == "saw":
            wave_ = 2 * (t * freq - np.floor(t * freq + 0.5))
            wave_ = np.tanh(wave_ * 1.5)
        else:
            wave_ = np.sin(2 * np.pi * freq * t)
        env = np.exp(-decay * t) * np.minimum(1.0, t / 0.005)
        sig = wave_ * env * amp
        audio[i0:i1, 0] += sig * (1 - max(pan, 0) * 0.6)
        audio[i0:i1, 1] += sig * (1 + min(pan, 0) * 0.6)

    def add_kick(start, amp=0.9):
        i0 = int(start * sr)
        dur = 0.28
        i1 = min(n, int((start + dur) * sr))
        if i1 <= i0:
            return
        t = np.arange(i1 - i0) / sr
        freq = 55 + 110 * np.exp(-t * 28)
        phase = 2 * np.pi * np.cumsum(freq) / sr
        sig = np.sin(phase) * np.exp(-t * 11) * amp
        audio[i0:i1, 0] += sig
        audio[i0:i1, 1] += sig

    def add_hat(start, amp=0.16, open_=False):
        rng = np.random.default_rng(int(start * 1000) + 7)
        dur = 0.16 if open_ else 0.05
        i0 = int(start * sr)
        i1 = min(n, int((start + dur) * sr))
        if i1 <= i0:
            return
        t = np.arange(i1 - i0) / sr
        noise = rng.standard_normal(i1 - i0)
        noise = np.diff(np.concatenate([[0], noise]))  # 高通感
        sig = noise * np.exp(-t * (28 if open_ else 90)) * amp
        audio[i0:i1, 0] += sig
        audio[i0:i1, 1] += sig * 0.9

    def add_snare(start, amp=0.34):
        rng = np.random.default_rng(int(start * 1000) + 13)
        dur = 0.18
        i0 = int(start * sr)
        i1 = min(n, int((start + dur) * sr))
        if i1 <= i0:
            return
        t = np.arange(i1 - i0) / sr
        noise = rng.standard_normal(i1 - i0)
        sig = (noise * 0.7 + np.sin(2 * np.pi * 190 * t) * 0.5) * np.exp(-t * 22) * amp
        audio[i0:i1, 0] += sig
        audio[i0:i1, 1] += sig

    # 开场：低音垫 + 逐张卡片落下的轻敲，翻页一记，之后静默蓄势
    for f in (110.0, 164.81, 220.0):  # A2 E3 A3
        add_tone(f, 0.0, 2.6, 0.05, "tri", decay=0.7)
    for i, t in enumerate((0.35, 0.95, 1.55, 2.15)):
        add_tone(660 + i * 110, t, 0.18, 0.10, "sine", decay=14)
        add_hat(t, 0.05)
    flip_t = intro_dur - (INTRO_DUR - FLIP_T)
    add_kick(flip_t, 0.55)
    add_tone(880, flip_t, 0.5, 0.10, "sine", decay=6)
    add_tone(1318.5, flip_t, 0.6, 0.06, "sine", decay=6)

    # 照片段：Am - F - C - G，每小节 4 拍 = 2 张照片
    chords = [
        (55.00, [220.00, 261.63, 329.63]),   # Am
        (43.65, [174.61, 220.00, 261.63]),   # F
        (65.41, [261.63, 329.63, 392.00]),   # C
        (49.00, [196.00, 246.94, 293.66]),   # G
    ]
    t = intro_dur
    bar = 0
    add_kick(intro_dur, 1.0)
    add_hat(intro_dur, 0.20, open_=True)
    while t < duration - 0.05:
        root, notes = chords[bar % 4]
        for b in range(4):
            bt = t + b * beat
            if bt >= duration:
                break
            if b in (0, 2):
                add_kick(bt, 0.85)
            if b in (1, 3):
                add_snare(bt)
            add_hat(bt, 0.13)
            add_hat(bt + beat / 2, 0.08)
            add_tone(root * 2, bt, beat * 0.95, 0.20, "tri", decay=2.2)
            # 琶音：每拍一个音，左右交替
            note = notes[(bar * 4 + b) % len(notes)] * 2
            add_tone(note, bt, beat * 1.4, 0.085, "sine",
                     pan=-0.5 if b % 2 == 0 else 0.5, decay=3.5)
            add_tone(note * 2, bt, beat, 0.028, "sine",
                     pan=0.5 if b % 2 == 0 else -0.5, decay=5)
        t += 4 * beat
        bar += 1

    # 结尾淡出
    fade = int(min(3.2, duration * 0.25) * sr)  # 结尾音乐淡出
    if fade > 0:
        audio[-fade:] *= np.linspace(1, 0, fade)[:, None]
    peak = np.max(np.abs(audio)) or 1.0
    audio = audio / peak * 0.89
    pcm = (audio * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def crop_watermark(im: Image.Image) -> Image.Image:
    """检测四边/四角的水印文字带，自动裁掉（每边最多裁 12%）。"""
    w, h = im.size
    if min(w, h) < 200:
        return im
    small = im.copy()
    small.thumbnail((320, 320))
    a = np.asarray(small).astype(np.float64) / 255.0
    gray = a.mean(axis=2)
    ex = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    ey = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    edge = np.maximum(ex, ey) > 0.14
    H, W = edge.shape

    def strip_score(band: np.ndarray, inner: np.ndarray) -> bool:
        # 水印带：细边缘密集，且明显比相邻内侧密
        return band.mean() > 0.007 and band.mean() > inner.mean() * 1.8 + 0.004

    left = right = top = bottom = 0
    for frac in (0.04, 0.06, 0.08, 0.10, 0.12):
        bw, bh = max(2, int(W * frac)), max(2, int(H * frac))
        if strip_score(edge[:, :bw], edge[:, bw:2 * bw]):
            left = frac
        if strip_score(edge[:, W - bw:], edge[:, W - 2 * bw:W - bw]):
            right = frac
        if strip_score(edge[:bh, :], edge[bh:2 * bh, :]):
            top = frac
        if strip_score(edge[H - bh:, :], edge[H - 2 * bh:H - bh, :]):
            bottom = frac
    # 角落水印：只在角落密集时也裁对应边
    cw, ch = int(W * 0.34), int(H * 0.16)
    corners = [
        (edge[:ch, :cw], "top", "left"), (edge[:ch, W - cw:], "top", "right"),
        (edge[H - ch:, :cw], "bottom", "left"),
        (edge[H - ch:, W - cw:], "bottom", "right"),
    ]
    for band, vname, hname in corners:
        outer = band[:max(2, ch // 2)] if vname == "top" else band[-max(2, ch // 2):]
        if outer.mean() > 0.013 and outer.mean() > band.mean() * 1.5:
            if vname == "top":
                top = max(top, 0.07)
            else:
                bottom = max(bottom, 0.07)
    if not any((left, right, top, bottom)):
        return im
    box = (int(w * left), int(h * top),
           w - int(w * right), h - int(h * bottom))
    if box[2] - box[0] < w * 0.7 or box[3] - box[1] < h * 0.7:
        return im
    return im.crop(box)


# ---------------------------------------------------------------- 画面渲染

class Renderer:
    def __init__(self, photos, width, height, fps, year, title,
                 per_photo, credits, fonts: Fonts, boundaries=None,
                 captions=None, cover_img=None, cover_hold=0.0,
                 photo_motion="fade", intro_beats=None,
                 crop_watermark_on=False,
                 intro_dur: float = INTRO_DUR, bpm: float | None = None,
                 intro_accent: tuple = (255, 205, 90), intro_card: str = "dark",
                 intro_particles: str = "both", intro_bg: str = "navy",
                 intro_title_anim: str = "stamp", intro_card_anim: str = "drop",
                 intro_year_anim: str = "flip", intro_element=None,
                 intro_element_pos: str = "bottom-right", intro_element_size: float = 0.22,
                 intro_subtitle: str = "这一年，值得被记住"):
        self.photos = photos            # list[Path]
        self.W, self.H = width, height
        self.fps = fps
        self.year = year
        self.next_year = year + 1
        self.title = title
        self.per_photo = per_photo
        self.credits = credits
        self.fonts = fonts
        self.vertical = height > width
        self.captions = captions or []
        self.cover_img = cover_img
        self.cover_hold = cover_hold if cover_img is not None else 0.0
        self.photo_motion = photo_motion
        self.crop_watermark_on = crop_watermark_on
        if boundaries is None:
            start = self.cover_hold + intro_dur
            boundaries = [round(start + i * per_photo, 3)
                          for i in range(len(photos) + 1)]
        self.boundaries = boundaries
        self.intro_end = boundaries[0]
        self.bpm = bpm
        self.intro_accent = intro_accent
        self.intro_card = intro_card
        _parts = {x.strip() for x in str(intro_particles).split(",") if x.strip()}
        if "both" in _parts:
            _parts |= {"fireworks", "stars"}
        _parts.discard("both"); _parts.discard("none")
        self.intro_particles = _parts
        self.intro_bg = intro_bg
        self.intro_title_anim = intro_title_anim
        self.intro_card_anim = intro_card_anim
        self.intro_year_anim = intro_year_anim
        self.intro_element = intro_element
        self.intro_element_pos = intro_element_pos
        self.intro_element_size = intro_element_size
        self.intro_subtitle = intro_subtitle
        self.photo_dur = boundaries[-1] - boundaries[0]
        self.outro_dur = 3.2   # 照片播完后的结尾段
        self.duration = boundaries[-1] + self.outro_dur
        self._photo_cache: dict[int, Image.Image] = {}
        self._region_cache: dict[int, Image.Image] = {}
        rng = random.Random(2026)
        self.stars = [(rng.random(), rng.random(), rng.uniform(0.6, 2.2),
                       rng.uniform(0, 6.28)) for _ in range(180)]
        self.meteors = [(rng.uniform(0, INTRO_DUR), rng.uniform(0.1, 0.9),
                         rng.uniform(0.05, 0.4)) for _ in range(7)]
        self.fireworks = []
        for i in range(6):
            self.fireworks.append((
                FLIP_T + 0.15 + i * 0.22,
                rng.uniform(0.15, 0.85), rng.uniform(0.12, 0.42),
                rng.choice([(255, 205, 90), (255, 120, 130),
                            (140, 200, 255), (190, 255, 170), (255, 170, 240)]),
                rng.randint(0, 9999)))
        # 开场动画卡点：卡片落下/翻页/标题/烟花吸附到音乐拍点
        self.drop_times = [0.35, 0.95, 1.55, 2.15]
        self.flip_t = FLIP_T
        self.title_t = 3.05
        if intro_beats:
            span = max(self.intro_end - self.cover_hold, 0.1)
            def snap(ideal_internal: float) -> float:
                if span >= INTRO_DUR:
                    actual = self.cover_hold + ideal_internal
                    near = min(intro_beats, key=lambda b: abs(b - actual))
                    if abs(near - actual) <= 0.35:
                        return near - self.cover_hold
                    return ideal_internal
                actual = self.cover_hold + ideal_internal * span / INTRO_DUR
                near = min(intro_beats, key=lambda b: abs(b - actual))
                if abs(near - actual) <= 0.35:
                    return (near - self.cover_hold) * INTRO_DUR / span
                return ideal_internal
            self.drop_times = [max(0.0, snap(d + 0.45) - 0.45)
                               for d in self.drop_times]
            self.flip_t = snap(FLIP_T)
            self.title_t = snap(3.05)
            self.fireworks = [(snap(ft), fx, fy, col, seed)
                              for ft, fx, fy, col, seed in self.fireworks]

    # ---- 照片预处理：cover 裁切到画幅（留推拉余量）
    def photo_img(self, idx: int) -> Image.Image:
        if idx in self._photo_cache:
            return self._photo_cache[idx]
        # 只缓存最近几张，避免大图吃内存
        if len(self._photo_cache) > 4:
            self._photo_cache.pop(next(iter(self._photo_cache)))
        with Image.open(self.photos[idx]) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            # 轻调色：对比/饱和微提，不改色相
            if self.crop_watermark_on:
                im = crop_watermark(im)
            im = ImageOps.autocontrast(im, cutoff=0.5)
            # 保留原图比例，不为迎合画幅裁剪
            scale = min(1.0, max(self.W, self.H) * 1.15 / max(im.width, im.height))
            if scale < 1.0:
                im = im.resize((max(1, int(im.width * scale)),
                                max(1, int(im.height * scale))), Image.LANCZOS)
        self._photo_cache[idx] = im
        return im

    def photo_region(self) -> tuple[int, int]:
        """照片区尺寸：有谢幕时与谢幕面板分隔（竖屏下 30% / 横屏右 30%）。"""
        if not any(self.credits):
            return self.W, self.H
        if self.vertical:
            return self.W, int(self.H * 0.70)
        return int(self.W * 0.70), self.H

    def photo_frame(self, idx: int, prog: float) -> Image.Image:
        """prog 0..1：轻微推近（偶数张）或拉远（奇数张）。"""
        pw, ph = self.photo_region()
        zoom = (1.0 + 0.07 * (prog if idx % 2 == 0 else 1 - prog)
                if self.photo_motion == "zoom" else 1.0)
        if zoom == 1.0 and idx in self._region_cache:
            region = self._region_cache[idx]
        else:
            im = self.photo_img(idx)
            # 背景：同图放大模糊压暗填满；前景：整图完整显示，不裁剪
            bg_scale = max(pw / im.width, ph / im.height)
            bg = im.resize((max(pw, int(im.width * bg_scale) + 1),
                            max(ph, int(im.height * bg_scale) + 1)),
                           Image.BILINEAR)
            bx = (bg.width - pw) // 2
            by = (bg.height - ph) // 2
            region = bg.crop((bx, by, bx + pw, by + ph)).filter(
                ImageFilter.GaussianBlur(radius=max(8, pw // 60)))
            region = Image.blend(region, Image.new("RGB", (pw, ph), (5, 6, 14)), 0.35)
            fg_scale = min(pw / im.width, ph / im.height) * zoom
            fw = max(1, int(im.width * fg_scale))
            fh = max(1, int(im.height * fg_scale))
            fg = im.resize((fw, fh), Image.LANCZOS)
            region.paste(fg, ((pw - fw) // 2, (ph - fh) // 2))
            if zoom == 1.0:
                if len(self._region_cache) > 4:
                    self._region_cache.pop(next(iter(self._region_cache)))
                self._region_cache[idx] = region
        if (pw, ph) == (self.W, self.H):
            return region.copy()
        frame = Image.new("RGB", (self.W, self.H), (7, 9, 22))
        frame.paste(region, (0, 0))
        return frame

    # ---- 开场
    def intro_frame(self, t: float, fade_p: float | None = None,
                    live_t: float | None = None) -> Image.Image:
        lt = t if live_t is None else live_t
        W, H = self.W, self.H
        bg_top, bg_bot = {
            "navy": ((7, 9, 22), (7, 9, 22)),
            "black": ((0, 0, 0), (0, 0, 0)),
            "purple": ((24, 8, 44), (66, 18, 72)),
            "warm": ((34, 18, 6), (74, 38, 10)),
            "teal": ((4, 26, 34), (8, 52, 58)),
            "aurora": ((4, 16, 28), (10, 40, 44)),
            "photo": ((7, 9, 22), (7, 9, 22)),
        }.get(self.intro_bg, ((7, 9, 22), (7, 9, 22)))
        if bg_top == bg_bot:
            img = Image.new("RGB", (W, H), bg_top)
        else:
            grad = Image.linear_gradient("L").resize((1, H))
            img = Image.composite(Image.new("RGB", (W, H), bg_bot),
                                  Image.new("RGB", (W, H), bg_top),
                                  grad.resize((W, H)))
        if self.intro_bg == "photo" and self.photos:
            try:
                base = self.photo_img(0)
                scale = max(W / base.width, H / base.height)
                base = base.resize((int(base.width * scale) + 1,
                                    int(base.height * scale) + 1), Image.LANCZOS)
                img = base.crop(((base.width - W) // 2, (base.height - H) // 2,
                                 (base.width - W) // 2 + W,
                                 (base.height - H) // 2 + H))
                img = img.filter(ImageFilter.GaussianBlur(radius=max(6, W // 160)))
                img = Image.blend(img, Image.new("RGB", (W, H), (5, 6, 16)), 0.55)
            except Exception:
                pass
        d = ImageDraw.Draw(img, "RGBA")
        if self.intro_bg == "aurora":
            for band_i, (col_a, ybase, amp) in enumerate(
                    [((60, 255, 170), 0.16, 0.05), ((90, 200, 255), 0.24, 0.07),
                     ((190, 120, 255), 0.32, 0.06)]):
                pts = []
                for xi in range(0, W + 40, 40):
                    yy = H * ybase + math.sin(xi / W * 5 + lt * 0.7 + band_i * 2) * H * amp
                    pts.append((xi, yy))
                for (x1, y1) in pts:
                    d.line([x1, y1, x1, y1 + H * 0.16],
                           fill=col_a + (26,), width=38)
        # 星空
        for sx, sy, r, ph in (self.stars if "stars" in self.intro_particles else []):
            a = int(120 + 110 * math.sin(lt * 2 + ph))
            d.ellipse([sx * W - r, sy * H - r, sx * W + r, sy * H + r],
                      fill=(255, 255, 255, max(30, a)))
        # 流星
        for mt, mx, my in (self.meteors if "stars" in self.intro_particles else []):
            age = lt - mt
            if age >= 0.7 and lt > INTRO_DUR:
                age = (lt - mt) % 2.3
            if 0 <= age < 0.7:
                p = age / 0.7
                x = (mx - p * 0.35) * W
                y = (my + p * 0.22) * H
                for k in range(14):
                    kk = k / 14
                    d.line([x + kk * 0.10 * W, y - kk * 0.063 * H,
                            x + (kk + 0.02) * 0.10 * W, y - (kk + 0.02) * 0.063 * H],
                           fill=(255, 255, 255, int(220 * (1 - kk) * (1 - p))),
                           width=max(2, W // 640))
        # 飘落粒子：雪花 / 花瓣 / 金粉
        for _kind in ("snow", "petals", "gold"):
         if _kind in self.intro_particles:
            rng_p = random.Random(777)
            for _ in range(90):
                bx, by = rng_p.random(), rng_p.random()
                spd = rng_p.uniform(0.03, 0.09)
                sway = rng_p.uniform(0.5, 1.6)
                size = rng_p.uniform(0.002, 0.006) * W
                px = (bx + math.sin(lt * sway + bx * 20) * 0.012) * W
                py = ((by + lt * spd) % 1.05) * H
                if _kind == "snow":
                    d.ellipse([px - size, py - size, px + size, py + size],
                              fill=(255, 255, 255, 200))
                elif _kind == "petals":
                    ang = lt * sway + bx * 10
                    ex, ey = math.cos(ang) * size * 1.6, math.sin(ang) * size
                    d.ellipse([px - abs(ex) - 2, py - abs(ey) - 2,
                               px + abs(ex) + 2, py + abs(ey) + 2],
                              fill=(255, 170, 200, 190))
                else:
                    tw = int(140 + 115 * math.sin(lt * 3 + bx * 40))
                    d.ellipse([px - size * 0.7, py - size * 0.7,
                               px + size * 0.7, py + size * 0.7],
                              fill=(255, 215, 110, max(40, tw)))
        # 翻页卡
        year_s, next_s = str(self.year), str(self.next_year)
        card_w = int(min(W * 0.205, H * 0.30)) if self.vertical else int(min(W * 0.19, H * 0.26))
        card_h = int(card_w * 1.32)
        gap = int(W * 0.022)
        total_w = card_w * 4 + gap * 3
        x_start = (W - total_w) // 2
        card_y = int(H * (0.28 if not self.vertical else 0.36))
        drop_times = self.drop_times
        flipped = t >= self.flip_t + 0.25
        for i in range(4):
            cx = x_start + i * (card_w + gap)
            age = t - drop_times[i]
            if age < 0:
                continue
            p = ease_out_back(clamp01(age / 0.45))
            if self.intro_card_anim == "rise":
                y = card_y + int((1 - p) * H * 0.18)
            elif self.intro_card_anim == "fade":
                y = card_y
            else:
                y = card_y - int((1 - p) * H * 0.55)
            y += int(math.sin(lt * 1.6 + i * 1.3) * H * 0.006 * clamp01(age))
            tilt = (1 - clamp01(age / 0.6)) * (4 if i % 2 == 0 else -4)
            def make_card(digit, color):
                card = Image.new("RGBA", (card_w + 24, card_h + 24), (0, 0, 0, 0))
                cd = ImageDraw.Draw(card, "RGBA")
                fill_c, line_c = {
                    "dark": ((18, 20, 34, 255), (255, 255, 255, 60)),
                    "gold": ((32, 26, 10, 255), self.intro_accent + (200,)),
                    "red": ((42, 12, 16, 255), (255, 110, 110, 160)),
                    "glass": ((60, 70, 110, 120), (255, 255, 255, 110)),
                }.get(self.intro_card, ((18, 20, 34, 255), (255, 255, 255, 60)))
                cd.rounded_rectangle([12, 12, 12 + card_w, 12 + card_h], radius=18,
                                     fill=fill_c, outline=line_c, width=2)
                f = self.fonts.get(int(card_h * 0.62))
                cd.text(((card_w + 24) / 2, (card_h + 24) / 2), digit, font=f,
                        fill=color + (255,), anchor="mm")
                cd.line([12, 12 + card_h // 2, 12 + card_w, 12 + card_h // 2],
                        fill=(0, 0, 0, 120), width=3)
                return card

            changes = year_s[i] != next_s[i]
            new_color = (255, 77, 79) if i == 3 else (245, 245, 250)
            fp = clamp01((t - self.flip_t) / 0.5) if changes else 1.0
            if not changes or fp <= 0:
                card = make_card(year_s[i], (245, 245, 250))
            elif fp >= 1:
                card = make_card(next_s[i], new_color)
            elif self.intro_year_anim == "fade":
                card = Image.blend(make_card(year_s[i], (245, 245, 250)),
                                   make_card(next_s[i], new_color), fp)
            elif self.intro_year_anim == "roll":
                # 老虎机滚动：旧数字上滚、新数字跟进
                old_card = make_card(year_s[i], (245, 245, 250))
                new_card = make_card(next_s[i], new_color)
                card = Image.new("RGBA", old_card.size, (0, 0, 0, 0))
                off = int(ease_out_cubic(fp) * (card_h + 24))
                card.paste(old_card, (0, -off), old_card)
                card.paste(new_card, (0, card_h + 24 - off), new_card)
            elif self.intro_year_anim == "zoom":
                old_card = make_card(year_s[i], (245, 245, 250))
                new_card = make_card(next_s[i], new_color)
                card = Image.blend(old_card, new_card, fp)
                k = 1 + 0.35 * math.sin(fp * math.pi)
                big = card.resize((int(card.width * k), int(card.height * k)),
                                  Image.BILINEAR)
                card = Image.new("RGBA", old_card.size, (0, 0, 0, 0))
                card.paste(big, ((old_card.width - big.width) // 2,
                                 (old_card.height - big.height) // 2), big)
            else:
                # 真翻页：上半页绕中线翻下，下半页再展开
                old_card = make_card(year_s[i], (245, 245, 250))
                new_card = make_card(next_s[i], new_color)
                card = Image.new("RGBA", old_card.size, (0, 0, 0, 0))
                mid = 12 + card_h // 2
                top_box = (0, 0, card_w + 24, mid)
                bot_box = (0, mid, card_w + 24, card_h + 24)
                if fp < 0.5:
                    card.paste(new_card.crop(top_box), (0, 0))
                    card.paste(old_card.crop(bot_box), (0, mid))
                    k = math.cos(fp * math.pi)  # 1 -> 0
                    flap = old_card.crop(top_box)
                    flap = flap.resize(
                        (flap.width, max(1, int(flap.height * k))),
                        Image.BILINEAR)
                    shade = Image.new("RGBA", flap.size,
                                      (0, 0, 0, int(150 * (1 - k))))
                    flap.alpha_composite(shade)
                    card.paste(flap, (0, mid - flap.height), flap)
                else:
                    card.paste(new_card.crop(top_box), (0, 0))
                    card.paste(old_card.crop(bot_box), (0, mid))
                    k = -math.cos(fp * math.pi)  # 0 -> 1
                    flap = new_card.crop(bot_box)
                    flap = flap.resize(
                        (flap.width, max(1, int(flap.height * k))),
                        Image.BILINEAR)
                    shade = Image.new("RGBA", flap.size,
                                      (0, 0, 0, int(150 * (1 - k))))
                    flap.alpha_composite(shade)
                    card.paste(flap, (0, mid), flap)
                # 中线阴影
                cd = ImageDraw.Draw(card, "RGBA")
                cd.line([12, mid, 12 + card_w, mid], fill=(0, 0, 0, 160), width=3)
            if abs(tilt) > 0.2:
                card = card.rotate(tilt, resample=Image.BILINEAR, expand=False)
            img.paste(card, (cx - 12, y - 12), card)
        d = ImageDraw.Draw(img, "RGBA")
        # GOOD BYE / HELLO
        small = self.fonts.get(int(W * (0.034 if not self.vertical else 0.042)))
        if not flipped:
            word, col, t0 = "GOOD BYE", (200, 205, 220), 0.35
        else:
            word, col, t0 = "HELLO", self.intro_accent, self.flip_t
        # 逐字母蹦出
        widths = [text_size(d, ch, small)[0] if ch != " " else int(W * 0.02)
                  for ch in word]
        spacing = int(W * 0.012)
        ww = sum(widths) + spacing * (len(word) - 1)
        x = (W - ww) / 2
        wy = card_y - int(H * 0.085)
        for i, ch in enumerate(word):
            lp = clamp01((t - t0 - i * 0.07) / 0.28)
            if lp > 0 and ch != " ":
                bounce = ease_out_back(lp)
                d.text((x, wy - (1 - bounce) * H * 0.03), ch, font=small,
                       fill=col + (int(255 * lp),))
            x += widths[i] + spacing
        # 烟花（定格期间按拍继续放，不停）
        bursts = list(self.fireworks) if "fireworks" in self.intro_particles else []
        if lt > INTRO_DUR and "fireworks" in self.intro_particles:
            beat = 60.0 / self.bpm if self.bpm else 0.76
            k = int((lt - INTRO_DUR) / beat)
            for kk in range(max(0, k - 2), k + 1):
                rng_b = random.Random(9000 + kk)
                bursts.append((INTRO_DUR + kk * beat, rng_b.uniform(0.12, 0.88),
                               rng_b.uniform(0.10, 0.34),
                               rng_b.choice([(255, 210, 90), (255, 110, 110),
                                             (120, 200, 255), (170, 255, 170)]),
                               9000 + kk))
        for ft, fx, fy, col, seed in bursts:
            age = lt - ft
            if 0 <= age < 1.15:
                rng = random.Random(seed)
                for _ in range(90):
                    ang = rng.uniform(0, 6.283)
                    spd = rng.uniform(0.25, 1.0)
                    px = fx * W + math.cos(ang) * spd * age * W * 0.16
                    py = fy * H + math.sin(ang) * spd * age * H * 0.16 + age * age * H * 0.05
                    a = int(255 * max(0.0, 1 - age / 1.15))
                    r = max(2.5, W * 0.0035)
                    tx = fx * W + math.cos(ang) * spd * max(age - 0.09, 0) * W * 0.16
                    ty = fy * H + math.sin(ang) * spd * max(age - 0.09, 0) * H * 0.16 + max(age - 0.09, 0) ** 2 * H * 0.05
                    d.line([tx, ty, px, py], fill=col + (a // 2,), width=max(2, W // 540))
                    d.ellipse([px - r, py - r, px + r, py + r], fill=col + (a,))
        # 标题盖章
        tp = clamp01((t - self.title_t) / 0.4)
        if tp > 0:
            if self.intro_title_anim == "fade":
                scale = 1.0
            elif self.intro_title_anim == "rise":
                scale = 1.0
            else:
                scale = 1.6 - 0.6 * ease_out_cubic(tp)
            fsize = int(W * (0.085 if not self.vertical else 0.115) * scale)
            f = self.fonts.get(fsize)
            ty = card_y + card_h + int(H * 0.055)
            if self.intro_title_anim == "rise":
                ty += int((1 - ease_out_cubic(tp)) * H * 0.06)
            tw, th = text_size(d, self.title, f)
            alpha = int(255 * tp)
            d.text(((W - tw) / 2 + 3, ty + 3), self.title, font=f,
                   fill=(0, 0, 0, alpha // 2))
            d.text(((W - tw) / 2, ty), self.title, font=f,
                   fill=(255, 240, 210, alpha))
            sub_f = self.fonts.get(int(W * (0.026 if not self.vertical else 0.034)))
            sub = self.intro_subtitle.strip()
            if sub:
                sw, _ = text_size(d, sub, sub_f)
                sy = ty + th + int(H * 0.035)
                d.line([(W - sw) / 2 - W * 0.06, sy + W * 0.014,
                        (W - sw) / 2 - W * 0.015, sy + W * 0.014],
                       fill=(230, 190, 90, alpha), width=max(2, W // 480))
                d.line([(W + sw) / 2 + W * 0.015, sy + W * 0.014,
                        (W + sw) / 2 + W * 0.06, sy + W * 0.014],
                       fill=(230, 190, 90, alpha), width=max(2, W // 480))
                d.text(((W - sw) / 2, sy), sub, font=sub_f,
                       fill=(220, 215, 200, alpha))
        if self.intro_element is not None:
            try:
                el = self.intro_element
                ew = int(W * self.intro_element_size)
                eh = int(el.height * ew / max(1, el.width))
                elr = el.resize((ew, eh), Image.LANCZOS)
                bob = int(math.sin(lt * 1.8) * H * 0.008)
                pos = {
                    "bottom-right": (W - ew - int(W * 0.04), H - eh - int(H * 0.05) + bob),
                    "bottom-left": (int(W * 0.04), H - eh - int(H * 0.05) + bob),
                    "top-right": (W - ew - int(W * 0.04), int(H * 0.05) + bob),
                    "top-left": (int(W * 0.04), int(H * 0.05) + bob),
                    "center": ((W - ew) // 2, int(H * 0.06) + bob),
                }.get(self.intro_element_pos, (W - ew - 40, H - eh - 40))
                img.paste(elr, pos, elr)
                d = ImageDraw.Draw(img, "RGBA")
            except Exception:
                pass
        # 开场末尾淡出到第一张照片（定格多留几拍期间不提前淡入照片）
        fade = fade_p if fade_p is not None else clamp01((t - (INTRO_DUR - 0.18)) / 0.18)
        if fade > 0 and self.photos:
            first = self.photo_frame(0, 0)
            img = Image.blend(img, first, fade)
        return img

    # ---- 每张照片配文
    def caption_overlay(self, img, idx, prog):
        if idx >= len(self.captions) or not self.captions[idx].strip():
            return img
        text = self.captions[idx].strip()
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay, "RGBA")
        f = self.fonts.get(int(self.W * (0.034 if self.vertical else 0.026)))
        tw, th = text_size(d, text, f)
        pad = int(self.W * 0.018)
        x, y = int(self.W * 0.045), int(self.H * 0.045)
        a = int(255 * clamp01(min(prog / 0.18, (1 - prog) / 0.18, 1)))
        d.rounded_rectangle([x, y, x + tw + pad * 2, y + th + pad * 1.5],
                            radius=pad, fill=(0, 0, 0, int(a * 0.55)))
        d.text((x + pad, y + pad * 0.7), text, font=f,
               fill=(255, 246, 225, a))
        return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    # ---- 谢幕滚动
    def credits_overlay(self, img: Image.Image, t: float,
                        seg_start: float, seg_dur: float) -> Image.Image:
        lines = [ln.format(year=self.year, next_year=self.next_year)
                 if "{year}" in ln or "{next_year}" in ln else ln
                 for ln in self.credits]
        if not any(lines):
            return img
        W, H = self.W, self.H
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay, "RGBA")
        if self.vertical:
            # 底部独立谢幕面板（与照片分隔，金线分界）
            band_h = H - int(H * 0.70)
            d.rectangle([0, H - band_h, W, H], fill=(7, 9, 22, 255))
            d.line([0, H - band_h, W, H - band_h],
                   fill=(230, 190, 90, 200), width=max(2, W // 480))
            f = self.fonts.get(int(W * 0.040))
            fb = self.fonts.get(int(W * 0.047))
            line_h = int(W * 0.072)
            cx = W // 2
            clip_top, clip_bot = H - band_h, H - int(H * 0.02)
        else:
            panel_w = W - int(W * 0.70)
            d.rectangle([W - panel_w, 0, W, H], fill=(7, 9, 22, 255))
            d.line([W - panel_w, 0, W - panel_w, H],
                   fill=(230, 190, 90, 200), width=3)
            f = self.fonts.get(int(W * 0.023))
            fb = self.fonts.get(int(W * 0.027))
            line_h = int(H * 0.072)
            cx = W - panel_w // 2
            clip_top, clip_bot = int(H * 0.04), int(H * 0.96)
        total_h = len(lines) * line_h
        # 滚动速度跟随视频时长：从第一张照片开始滚，
        # 最后一行在视频结束时停在面板中央（不滚出画面）
        prog = clamp01((t - seg_start) / max(seg_dur, 0.01))
        center_y = (clip_top + clip_bot) / 2
        start_y0 = clip_bot + line_h
        end_y0 = center_y - (len(lines) - 1) * line_h
        y0 = start_y0 + (end_y0 - start_y0) * prog
        for i, ln in enumerate(lines):
            if not ln:
                continue
            y = y0 + i * line_h
            if y < clip_top - line_h or y > clip_bot:
                continue
            edge = min((y - clip_top) / (line_h * 1.6),
                       (clip_bot - y) / (line_h * 1.6), 1.0)
            a = int(255 * clamp01(edge))
            font = fb if i == 0 or ln.startswith("愿") or ln.startswith("—") else f
            tw, _ = text_size(d, ln, font)
            d.text((cx - tw / 2 + 2, y + 2), ln, font=font, fill=(0, 0, 0, a // 2))
            d.text((cx - tw / 2, y), ln, font=font, fill=(255, 248, 235, a))
        return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    # ---- 照片段 + 结尾
    def frame_at(self, t: float) -> Image.Image:
        if self.cover_hold and t < self.cover_hold:
            # 封面展示：轻微推近
            zoom = 1.0 + 0.04 * clamp01(t / self.cover_hold)
            cw, ch = int(self.W / zoom), int(self.H / zoom)
            x0, y0 = (self.W - cw) // 2, (self.H - ch) // 2
            frame = self.cover_img.crop((x0, y0, x0 + cw, y0 + ch)).resize(
                (self.W, self.H), Image.BILINEAR)
            fade = clamp01((t - (self.cover_hold - 0.25)) / 0.25)
            if fade > 0:
                frame = Image.blend(frame, self.intro_frame(0), fade)
            return frame
        if t < self.intro_end:
            # 开场动画按实际 intro 长度等比缩放，翻页/落点随之对齐拍点
            span = max(self.intro_end - self.cover_hold, 0.1)
            if span >= INTRO_DUR:
                # 动画 4.2s 播完后，定格画面多留几拍再进照片
                it = min(t - self.cover_hold, INTRO_DUR)
                fade_p = clamp01((t - (self.intro_end - 0.18)) / 0.18)
            else:
                it = (t - self.cover_hold) * INTRO_DUR / span
                fade_p = None
            return self.intro_frame(it, fade_p, live_t=t - self.cover_hold)
        pt = t - self.intro_end
        if pt < self.photo_dur:
            idx = 0
            for i in range(len(self.photos)):
                if self.boundaries[i] <= t < self.boundaries[i + 1]:
                    idx = i
                    break
            else:
                idx = len(self.photos) - 1
            seg = self.boundaries[idx + 1] - self.boundaries[idx]
            local = t - self.boundaries[idx]
            prog = clamp01(local / max(seg, 0.01))
            frame = self.photo_frame(idx, prog)
            if self.photo_motion == "cut":
                fade_dur = 0.0
            elif self.photo_motion == "fade":
                fade_dur = min(0.22, seg * 0.22)
            else:
                fade_dur = min(0.2, seg * 0.3)
            if fade_dur > 0 and idx + 1 < len(self.photos) and local > seg - fade_dur:
                nxt = self.photo_frame(idx + 1, 0)
                frame = Image.blend(frame, nxt,
                                    (local - (seg - fade_dur)) / fade_dur)
            frame = self.caption_overlay(frame, idx, prog)
            frame = self.credits_overlay(frame, t, self.intro_end,
                                         self.photo_dur)
            return frame
        # 结尾段：照片播完 -> 星空结尾画面，音乐同步淡出
        ot = pt - self.photo_dur
        frame = self.ending_frame(ot)
        if ot < 0.6:
            last = self.photo_frame(len(self.photos) - 1, 1)
            last = self.credits_overlay(last, self.intro_end + self.photo_dur,
                                        self.intro_end, self.photo_dur)
            frame = Image.blend(last, frame, clamp01(ot / 0.6))
        fade_black = clamp01((ot - (self.outro_dur - 0.6)) / 0.6)
        if fade_black > 0:
            frame = Image.blend(frame, Image.new("RGB", frame.size, (0, 0, 0)),
                                fade_black)
        return frame

    def ending_frame(self, ot: float) -> Image.Image:
        W, H = self.W, self.H
        img = Image.new("RGB", (W, H), (7, 9, 22))
        d = ImageDraw.Draw(img, "RGBA")
        for sx, sy, r, ph in self.stars:
            a = int(120 + 110 * math.sin(ot * 2 + ph))
            d.ellipse([sx * W - r, sy * H - r, sx * W + r, sy * H + r],
                      fill=(255, 255, 255, max(30, a)))
        a_in = int(255 * clamp01(ot / 0.7))
        unit = min(W, H * 1.6)
        small = self.fonts.get(int(unit * 0.045))
        scale = 1.25 - 0.25 * ease_out_cubic(clamp01(ot / 0.7))
        big = self.fonts.get(int(unit * 0.17 * scale))
        sub_f = self.fonts.get(int(unit * 0.038))
        lines = [("HELLO", small, (255, 205, 90)),
                 (str(self.next_year), big, (255, 240, 210)),
                 ("这一年，值得被记住", sub_f, (220, 215, 200))]
        heights = [int(f.size * 1.18) for _, f, _ in lines]
        gap = int(unit * 0.05)
        total = sum(heights) + gap * (len(lines) - 1)
        y = (H - total) / 2
        for (txt, f, col), h in zip(lines, heights):
            draw_center(d, W // 2, int(y), txt, f, col + (a_in,))
            y += h + gap
        return img


def collect_photos(inputs: list[str]) -> list[Path]:
    photos: list[Path] = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            photos += sorted([f for f in p.iterdir()
                              if f.suffix.lower() in IMG_EXTS],
                             key=lambda f: f.name.lower())
        elif p.is_file():
            photos.append(p)
        else:
            raise SystemExit(f"找不到照片/文件夹: {item}")
    if not photos:
        raise SystemExit("没有照片。把照片文件或装照片的文件夹传进来。")
    return photos


def generate(photos, out: Path, year=2026, title="年度总结",
             aspect="horizontal", per_photo=0.76, fps=30,
             music=None, credits=None, font=None, ffmpeg=None,
             width=None, height=None, progress=None,
             beat_mode="auto", lyrics=None, captions=None,
             cover=None, cover_hold=0.0, music_start=0.0,
             alignment_cache=None, report_out=None,
             beats_per_photo: int = 2,
             target_duration: float = 0.0,
             photo_motion: str = "fade",
             crop_watermark_on: bool = False,
             intro_hold_beats: int = 6, intro_card: str = "dark",
             intro_particles: str = "both",
             intro_bg: str = "navy", intro_title_anim: str = "stamp",
             intro_card_anim: str = "drop", intro_year_anim: str = "flip",
             intro_element=None, intro_element_pos: str = "bottom-right",
             intro_element_size: float = 0.22,
             intro_subtitle: str = "这一年，值得被记住") -> Path:
    """beat_mode: auto（有歌词走人声起句、否则鼓点）/ beat（纯音乐鼓点）/
    vocal（人声起句，需 faster-whisper）/ uniform（均匀节奏）。
    cover: dict(style, subtitle, accent, cover_index, title_scale) 或 None。
    """
    if width and height:
        W, H = width, height
    elif aspect == "horizontal":
        W, H = 1920, 1080
    else:
        W, H = 1080, 1920
    W -= W % 2
    H -= H % 2
    fonts = Fonts(find_font(font))
    ffmpeg_bin = find_ffmpeg(ffmpeg)
    hold_est = intro_hold_beats * per_photo / max(1, beats_per_photo)
    intro_total = cover_hold + INTRO_DUR + hold_est
    report: dict = {"mode": "builtin-bgm", "bpm": None, "cuts": [],
                    "intro_hold_beats": intro_hold_beats}
    boundaries = None
    if target_duration and target_duration > 0:
        # 目标总时长 = 开场(含多留几拍) + 照片段 + 结尾 3.2s，反推每张间隔
        step = (target_duration - intro_total - 3.2) / max(1, len(photos))
        per_photo = max(0.3, step)
        report["target_duration"] = target_duration

    if music:
        music_path = Path(music)
        if not music_path.exists():
            raise SystemExit(f"音乐文件不存在: {music}")
        if beat_mode != "uniform":
            analysis = vocal = None
            cache = Path(alignment_cache) if alignment_cache else None
            if cache and cache.exists():
                import json
                saved = json.loads(cache.read_text(encoding="utf-8"))
                analysis, vocal = saved.get("analysis"), saved.get("vocal")
                report["alignment"] = "复用缓存对齐结果，未重算"
            else:
                analysis = analyze_music(ffmpeg_bin, music_path)
                want_vocal = beat_mode == "vocal" or (beat_mode == "auto" and lyrics)
                if want_vocal:
                    vocal = vocal_onsets(music_path, lyrics)
                    if vocal is None:
                        report["note"] = ("未装 faster-whisper，人声卡点不可用，"
                                          "已改用鼓点卡点（纯音乐同样适用）")
                if cache:
                    import json
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(json.dumps(
                        {"analysis": analysis, "vocal": vocal},
                        ensure_ascii=False), encoding="utf-8")
            if music_start:
                if analysis:
                    analysis = dict(analysis)
                    analysis["beats"] = [round(b - music_start, 3)
                                         for b in analysis["beats"]
                                         if b >= music_start]
                if vocal and vocal.get("onsets"):
                    vocal = dict(vocal)
                    vocal["onsets"] = [round(t - music_start, 3)
                                       for t in vocal["onsets"]
                                       if t >= music_start]
            if analysis and analysis.get("bpm"):
                intro_total = (cover_hold + INTRO_DUR
                               + intro_hold_beats * 60.0 / analysis["bpm"])
            boundaries, report = plan_cuts(
                len(photos), per_photo, analysis, vocal,
                beats_per_photo=beats_per_photo,
                intro_dur=intro_total,
                target_duration=target_duration)
            if analysis:
                report["bpm"] = analysis["bpm"]
                report["beats_found"] = len(analysis["beats"])

    cover_img = None
    if cover is not None:
        cover_img = render_cover(
            photos, W, H, year=year, title=title,
            subtitle=cover.get("subtitle", "这一年，值得被记住"),
            style=cover.get("style", "poster"),
            accent=cover.get("accent", "gold"),
            cover_index=int(cover.get("cover_index", 0)),
            title_scale=float(cover.get("title_scale", 1.0)),
            font=font,
            intro_card=cover.get("intro_card", intro_card),
            intro_particles=cover.get("intro_particles", intro_particles),
            intro_bg=cover.get("intro_bg", intro_bg),
            intro_element=cover.get("intro_element", intro_element),
            intro_element_pos=cover.get("intro_element_pos", intro_element_pos),
            intro_element_size=cover.get("intro_element_size", intro_element_size),
            intro_title_anim=cover.get("intro_title_anim", intro_title_anim),
            intro_card_anim=cover.get("intro_card_anim", intro_card_anim),
            intro_year_anim=cover.get("intro_year_anim", intro_year_anim))
    intro_beats: list[float] = []
    if music and beat_mode != "uniform":
        src = []
        if vocal and vocal.get("onsets"):
            src = vocal["onsets"]
        elif analysis and analysis.get("beats"):
            src = analysis["beats"]
        intro_end = boundaries[0] if boundaries else intro_total
        intro_beats = [b for b in src if 0 <= b <= intro_end + 0.4]
    elif not music:
        beat_iv = per_photo / max(1, beats_per_photo)
        t_b = intro_total
        while t_b > 0:
            intro_beats.append(round(t_b, 3))
            t_b -= beat_iv
        intro_beats.sort()
    report["intro_beats"] = len(intro_beats)
    renderer = Renderer(photos, W, H, fps, year, title, per_photo,
                        credits if credits is not None else DEFAULT_CREDITS,
                        fonts, boundaries=boundaries, captions=captions,
                        cover_img=cover_img, cover_hold=cover_hold,
                        photo_motion=photo_motion,
                        crop_watermark_on=crop_watermark_on,
                        intro_beats=intro_beats or None,
                        intro_dur=intro_total - cover_hold,
                        bpm=report.get("bpm"),
                        intro_accent=ACCENTS.get((cover or {}).get("accent", "gold"), ACCENTS["gold"]),
                        intro_card=intro_card, intro_particles=intro_particles,
                        intro_bg=intro_bg, intro_title_anim=intro_title_anim,
                        intro_card_anim=intro_card_anim,
                        intro_year_anim=intro_year_anim,
                        intro_element=intro_element,
                        intro_element_pos=intro_element_pos,
                        intro_element_size=intro_element_size,
                        intro_subtitle=intro_subtitle)
    report["duration"] = round(renderer.duration, 3)
    report["cuts"] = renderer.boundaries
    if report_out is not None:
        report_out.update(report)
    total_frames = int(renderer.duration * fps)
    out.parent.mkdir(parents=True, exist_ok=True)

    # 手动建临时目录：mkdtemp 的 0o700 权限在部分 Windows 沙箱里会让自己也写不进去
    import contextlib
    @contextlib.contextmanager
    def _workdir():
        base = out.parent / f".year-review-tmp-{os.getpid()}"
        base.mkdir(parents=True, exist_ok=True)
        try:
            yield base
        finally:
            shutil.rmtree(base, ignore_errors=True)
    with _workdir() as td:
        if music:
            audio_args = ["-ss", f"{music_start:.3f}", "-i", str(music)]
            audio_filter = (f"[1:a]atrim=0:{renderer.duration:.3f},"
                            f"afade=t=out:st={max(0, renderer.duration - 3.2):.3f}:d=3.2[a]")
        else:
            audio_path = td / "bgm.wav"
            synth_bgm(renderer.duration, per_photo, audio_path,
                      beats_per_photo=beats_per_photo,
                      intro_dur=intro_total)
            audio_args = ["-i", str(audio_path)]
            audio_filter = "[1:a]anull[a]"

        cmd = [ffmpeg_bin, "-v", "error", "-y",
               "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
               *audio_args,
               "-filter_complex", audio_filter,
               "-map", "0:v", "-map", "[a]",
               "-c:v", "libx264", "-preset", "medium", "-crf", "18",
               "-pix_fmt", "yuv420p", "-r", str(fps),
               "-c:a", "aac", "-b:a", "192k",
               "-t", f"{renderer.duration:.3f}",
               "-movflags", "+faststart",
               str(out)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for fi in range(total_frames):
                frame = renderer.frame_at(fi / fps)
                proc.stdin.write(frame.tobytes())
                if progress and (fi % fps == 0 or fi == total_frames - 1):
                    progress(fi + 1, total_frames)
            proc.stdin.close()
        except BrokenPipeError:
            pass
        err = proc.stderr.read().decode("utf-8", "replace")
        proc.wait()
        if proc.returncode != 0:
            raise SystemExit("ffmpeg 导出失败: " + err[-3000:])
    return out



# ---------------------------------------------------------------- 智能排序
SMART_ORDER = ["风景", "建筑城市", "人像", "美食", "夜景", "文档", "截图", "其他"]


def classify_photo(path: Path) -> str:
    """多特征打分粗分图片类型（本地启发式，不联网、不下载模型）。"""
    try:
        with Image.open(path) as im0:
            im = ImageOps.exif_transpose(im0).convert("RGB")
            w0, h0 = im.size
            im.thumbnail((128, 128))
            a = np.asarray(im).astype(np.float64) / 255.0
    except Exception:
        return "其他"
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = a.max(axis=2), a.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    bright = float(mx.mean())
    H, W = mx.shape
    top, mid, bot = a[:H // 3], a[H // 3:2 * H // 3], a[2 * H // 3:]
    center = a[H // 4:3 * H // 4, W // 4:3 * W // 4]
    gray = a.mean(axis=2)
    ex = np.abs(np.diff(gray, axis=1))
    ey = np.abs(np.diff(gray, axis=0))
    edge = float((ex > 0.12).mean() + (ey > 0.12).mean())
    # 直线感：整行/整列边缘对齐（建筑、截图、文档）
    straight = float((ex.mean(axis=0) > 0.05).mean()
                     + (ey.mean(axis=1) > 0.05).mean()) / 2
    flat = float((sat < 0.08).mean())
    ratio = max(w0, h0) / max(1, min(w0, h0))
    scores = {k: 0.0 for k in SMART_ORDER}

    # 截图：PNG/屏幕比例 + 大面积纯色 + 文字型细边缘
    if path.suffix.lower() == ".png":
        scores["截图"] += 1.2
    if ratio > 1.7:
        scores["截图"] += 0.7
    scores["截图"] += flat * 2.2 + straight * 1.2
    if bright > 0.75 and flat > 0.5:
        scores["截图"] += 1.0
    # 文档：白底 + 深色细密边缘
    white = float(((mx > 0.85) & (sat < 0.1)).mean())
    dark_px = float((mx < 0.35).mean())
    scores["文档"] = white * 3.0 + (1.2 if 0.03 < dark_px < 0.35 else 0) + edge * 2
    # 夜景：整体暗 + 局部亮点
    lights = float((mx > 0.75).mean())
    scores["夜景"] = (0.35 - bright) * 6 + min(lights, 0.12) * 8
    if bright < 0.22:
        scores["夜景"] += 2.5
        scores["风景"] = scores.get("风景", 0)  # 暗图不算风景，下面统一压制
    # 人像：中心肤色 + 肤色上方常有深色头发
    skin = (r > 0.32) & (r > g) & (g > b) & ((r - b) > 0.07) & ((r - b) < 0.5) & (sat > 0.08)
    skin_c = float(skin[H // 4:3 * H // 4, W // 4:3 * W // 4].mean())
    hair = float((mx[:H // 3] < 0.3).mean())
    scores["人像"] = skin_c * 7 + (0.8 if skin_c > 0.08 and hair > 0.15 else 0)
    if skin_c > 0.35:
        scores["人像"] += 1.0
    # 风景：天空（顶部蓝/亮）+ 植被绿 + 水面蓝
    sky = float(((top[..., 2] > top[..., 0]) & (top[..., 2] > 0.35)).mean())
    green = float(((g > r) & (g > b) & (sat > 0.12)).mean())
    blue = float(((b > r) & (b >= g) & (sat > 0.1)).mean())
    scores["风景"] = sky * 2.4 + green * 3.2 + blue * 1.6
    if float(top.mean()) > float(bot.mean()) + 0.12:
        scores["风景"] += 0.6  # 上亮下暗的地平线结构
    # 美食：中心暖色高饱和 + 中心细节多、四周相对糊/暗
    cr, cg, cb = center[..., 0], center[..., 1], center[..., 2]
    cmx, cmn = center.max(axis=2), center.min(axis=2)
    csat = np.where(cmx > 0, (cmx - cmn) / np.maximum(cmx, 1e-6), 0)
    warm_c = float(((cr > cg) & (cg > cb) & (csat > 0.3) & (cmx > 0.35)).mean())
    scores["美食"] = warm_c * 4.2
    if skin_c > 0.16:
        scores["美食"] -= 1.5  # 肤色多更像人像
    # 建筑城市：直线多、灰调多、边缘密但不像截图那么平
    scores["建筑城市"] = straight * 3.0 + edge * 2.4 + flat * 0.8
    if green > 0.3:
        scores["建筑城市"] -= 1.2
    if bright < 0.22:
        scores["风景"] -= 3.0
    best = max(scores, key=scores.get)
    return best if scores[best] >= 1.1 else "其他"


def smart_sort(photos: list[Path]) -> list[tuple[Path, str]]:
    """按类型分组（风景->建筑->人像->美食->夜景->截图->其他），组内按拍摄/修改时间。"""
    def when(p: Path) -> float:
        try:
            with Image.open(p) as im:
                exif = im.getexif()
                for tag in (36867, 306):  # DateTimeOriginal / DateTime
                    v = exif.get(tag)
                    if v:
                        import datetime
                        return datetime.datetime.strptime(
                            str(v), "%Y:%m:%d %H:%M:%S").timestamp()
        except Exception:
            pass
        try:
            return p.stat().st_mtime
        except Exception:
            return 0.0
    items = [(p, classify_photo(p)) for p in photos]
    # 同类型内按色调相近排：主色调向量最近邻串联，过渡不跳色
    def tone(p: Path) -> tuple[float, float, float]:
        try:
            with Image.open(p) as im0:
                im = ImageOps.exif_transpose(im0).convert("RGB")
                im.thumbnail((48, 48))
                a = np.asarray(im).astype(np.float64) / 255.0
            mx, mn = a.max(axis=2), a.min(axis=2)
            sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
            # 以饱和度为权重的主色调方向
            r, g, b = a[..., 0], a[..., 1], a[..., 2]
            x = float(((r - (g + b) / 2) * sat).mean())
            y = float(((g - b) * 0.866 * sat).mean())
            return x, y, float(mx.mean())
        except Exception:
            return 0.0, 0.0, 0.5

    result: list[tuple[Path, str]] = []
    for label in SMART_ORDER:
        group = [it for it in items if it[1] == label]
        if not group:
            continue
        group.sort(key=lambda it: when(it[0]))
        if len(group) > 2:
            tones = {id(it): tone(it[0]) for it in group}
            ordered = [group[0]]
            rest = group[1:]
            while rest:
                last = tones[id(ordered[-1])]
                nxt = min(rest, key=lambda it: sum(
                    (tones[id(it)][k] - last[k]) ** 2 for k in range(3)))
                ordered.append(nxt)
                rest.remove(nxt)
            group = ordered
        result.extend(group)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="年度总结视频生成器：拖照片，卡点出片（开场翻页牌+快闪+谢幕+原创BGM）")
    ap.add_argument("photos", nargs="+", help="照片文件（可多个）或装照片的文件夹")
    ap.add_argument("-o", "--out", default="年度总结.mp4", help="输出 MP4 路径")
    ap.add_argument("--year", type=int, default=2026, help="总结的年份（默认 2026）")
    ap.add_argument("--title", default="年度总结", help="开场大字标题")
    ap.add_argument("--aspect", choices=["vertical", "horizontal"],
                    default="horizontal", help="横屏 16:9（默认）或竖屏 9:16")
    ap.add_argument("--intro-card", choices=["dark", "gold", "red", "glass"],
                    default="dark", help="开头翻页卡样式")
    ap.add_argument("--intro-particles", default="fireworks,stars",
                    help="粒子效果，可逗号多选：fireworks,stars,snow,petals,gold")
    ap.add_argument("--intro-bg", choices=["navy", "black", "purple", "warm", "teal", "aurora", "photo"],
                    default="navy", help="开头背景")
    ap.add_argument("--intro-title-anim", choices=["stamp", "fade", "rise"],
                    default="stamp", help="开头标题动画")
    ap.add_argument("--intro-card-anim", choices=["drop", "rise", "fade"],
                    default="drop", help="开头翻页卡入场")
    ap.add_argument("--intro-year-anim", choices=["flip", "roll", "fade", "zoom"],
                    default="flip", help="年份变换方式")
    ap.add_argument("--intro-element", help="开头自定义元素图片（贴纸）")
    ap.add_argument("--intro-element-pos",
                    choices=["bottom-right", "bottom-left", "top-right", "top-left", "center"],
                    default="bottom-right", help="元素位置")
    ap.add_argument("--intro-element-size", type=float, default=0.22,
                    help="元素宽度占画面比例")
    ap.add_argument("--crop-watermark", action="store_true",
                    help="开启自动裁剪照片水印（默认关）")
    ap.add_argument("--no-crop-watermark", action="store_true",
                    help="关闭自动裁剪照片水印（默认关）")
    ap.add_argument("--smart-sort", action="store_true",
                    help="只做智能排序，输出 JSON（路径+类型）后退出")
    ap.add_argument("--intro-hold-beats", type=int, default=6,
                    help="开头定格画面多留几拍（默认 6 拍）")
    ap.add_argument("--photo-motion", choices=["fade", "zoom", "cut"],
                    default="fade", help="照片动效：平滑过渡/推拉缩放/直接切换")
    ap.add_argument("--target-duration", type=float, default=0.0,
                    help="目标总时长（秒，0=按拍数自动；切点仍吸附鼓点）")
    ap.add_argument("--beats-per-photo", type=int, default=2,
                    help="每张照片几拍（自动对齐鼓点，默认 2）")
    ap.add_argument("--per-photo", type=float, default=0.76,
                    help="每张照片秒数（默认 0.76 快闪，2 拍一张）")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--music", help="用自己的音乐文件替换内置 BGM（版权自负）")
    ap.add_argument("--credits", help="谢幕文字文件（每行一句，{year}/{next_year} 会替换）")
    ap.add_argument("--no-credits", action="store_true", help="不要谢幕滚动文字")
    ap.add_argument("--font", help="中文字体文件路径")
    ap.add_argument("--ffmpeg", help="ffmpeg 路径")
    ap.add_argument("--beat-mode", choices=["auto", "beat", "vocal", "uniform"],
                    default="auto",
                    help="自动卡点：auto=有歌词走人声起句否则鼓点；beat=纯音乐鼓点；"
                         "vocal=人声起句(需faster-whisper)；uniform=均匀节奏")
    ap.add_argument("--lyrics", help="歌词文件（每行一句，人声卡点对齐行首）")
    ap.add_argument("--captions", help="每张照片配文文件（每行一张，空行跳过该张）")
    ap.add_argument("--music-start", type=float, default=0.0,
                    help="音乐从第几秒开始用")
    ap.add_argument("--alignment-cache",
                    help="对齐缓存 json：有则复用不重算，无则算完存入")
    ap.add_argument("--cover-style", choices=["poster", "collage", "flip"],
                    default="poster", help="封面样式")
    ap.add_argument("--cover-subtitle", default="这一年，值得被记住")
    ap.add_argument("--accent", choices=list(ACCENTS), default="gold",
                    help="封面点缀色")
    ap.add_argument("--cover-index", type=int, default=0,
                    help="用第几张照片做封面图（从 0 数）")
    ap.add_argument("--cover-hold", type=float, default=0.0,
                    help="片头先展示封面几秒（0=不展示，只导出封面图）")
    ap.add_argument("--cover-out", help="同时导出封面图 JPG 到这个路径")
    ap.add_argument("--cover-only", action="store_true",
                    help="只导出封面图（需配合 --cover-out），不渲染视频")
    ap.add_argument("--analyze-only", action="store_true",
                    help="只分析音乐卡点并打印报告 JSON，不渲染")
    ap.add_argument("--width", type=int, help="自定义宽（与 --height 一起）")
    ap.add_argument("--height", type=int, help="自定义高")
    args = ap.parse_args(argv)
    if args.smart_sort:
        import json
        items = smart_sort(collect_photos(args.photos))
        print(json.dumps([{"path": str(p), "label": lb} for p, lb in items],
                         ensure_ascii=False))
        return 0

    photos = collect_photos(args.photos)
    if args.analyze_only:
        import json
        if not args.music:
            raise SystemExit("--analyze-only 需要 --music")
        analysis = analyze_music(find_ffmpeg(args.ffmpeg), Path(args.music))
        vocal = None
        if args.beat_mode in ("auto", "vocal") and args.lyrics:
            vocal = vocal_onsets(Path(args.music),
                                 Path(args.lyrics).read_text(encoding="utf-8").splitlines())
        boundaries, report = plan_cuts(len(photos), args.per_photo,
                                       analysis, vocal,
                                       beats_per_photo=args.beats_per_photo)
        report.update(bpm=analysis["bpm"], beats_found=len(analysis["beats"]),
                      boundaries=boundaries)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    credits = None
    if args.no_credits:
        credits = []
    elif args.credits:
        credits = Path(args.credits).read_text(encoding="utf-8").splitlines()

    def prog(done, total):
        pct = done * 100 // total
        print(f"\r渲染中 {pct}%  ({done}/{total} 帧)", end="", flush=True)

    lyrics = (Path(args.lyrics).read_text(encoding="utf-8").splitlines()
              if args.lyrics else None)
    captions = (Path(args.captions).read_text(encoding="utf-8").splitlines()
                if args.captions else None)
    cover = {"style": args.cover_style, "subtitle": args.cover_subtitle,
             "accent": args.accent, "cover_index": args.cover_index,
             "intro_card": args.intro_card, "intro_particles": args.intro_particles,
             "intro_bg": args.intro_bg,
             "intro_element": (Image.open(args.intro_element).convert("RGBA")
                               if args.intro_element else None),
             "intro_element_pos": args.intro_element_pos,
             "intro_element_size": args.intro_element_size,
             "intro_title_anim": args.intro_title_anim,
             "intro_card_anim": args.intro_card_anim,
             "intro_year_anim": args.intro_year_anim}
    if args.cover_out:
        W, H = (args.width, args.height) if args.width else (
            (1920, 1080) if args.aspect == "horizontal" else (1080, 1920))
        img = render_cover(photos, W, H, year=args.year, title=args.title,
                           font=args.font, **cover)
        Path(args.cover_out).parent.mkdir(parents=True, exist_ok=True)
        img.save(args.cover_out, quality=92)
        print(f"封面已导出：{args.cover_out}")
        if args.cover_only:
            return 0
    report: dict = {}
    out = generate(photos, Path(args.out), year=args.year, title=args.title,
                   aspect=args.aspect, per_photo=args.per_photo, fps=args.fps,
                   music=args.music, credits=credits, font=args.font,
                   ffmpeg=args.ffmpeg, width=args.width, height=args.height,
                   progress=prog, beat_mode=args.beat_mode, lyrics=lyrics,
                   captions=captions, cover=cover if args.cover_hold else None,
                   cover_hold=args.cover_hold, music_start=args.music_start,
                   beats_per_photo=args.beats_per_photo,
                   target_duration=args.target_duration,
                   photo_motion=args.photo_motion,
                   intro_hold_beats=args.intro_hold_beats,
                   crop_watermark_on=args.crop_watermark and not args.no_crop_watermark,
                   intro_card=args.intro_card, intro_particles=args.intro_particles,
                   intro_bg=args.intro_bg, intro_title_anim=args.intro_title_anim,
                   intro_card_anim=args.intro_card_anim,
                   intro_year_anim=args.intro_year_anim,
                   intro_element=(Image.open(args.intro_element).convert("RGBA")
                                  if args.intro_element else None),
                   intro_element_pos=args.intro_element_pos,
                   intro_element_size=args.intro_element_size,
                   intro_subtitle=args.cover_subtitle,
                   alignment_cache=args.alignment_cache, report_out=report)
    print(f"\n完成：{out}（{len(photos)} 张照片）")
    print(f"卡点模式：{report.get('mode')}  BPM：{report.get('bpm')}  "
          f"时长：{report.get('duration')}s")
    if report.get("note"):
        print("注意：" + report["note"])
    return 0




# ---------------------------------------------------------------- 自动卡点
# 人声卡点移植自工位「歌曲 MP3-MP4-脚本版」实测实现（2026-12-19 设备恢复后逐行核对）：
#  - small+base 双模型字级对齐、繁转简、vad/上下文条件关闭、低置信明说；
#  - 不套固定 BPM，用实测的鼓点/人声起句时间切图；
#  - 对齐结果可缓存复用（alignment json），改版式不重算；
#  - 给出置信信息，低置信时回落到均匀节奏并明说，不假装卡上了。

def _decode_mono(ffmpeg_bin: str, music: Path, sr: int = 22050) -> np.ndarray:
    proc = subprocess.run(
        [ffmpeg_bin, "-v", "error", "-i", str(music),
         "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
        capture_output=True)
    if proc.returncode != 0:
        raise SystemExit(f"音乐解码失败: {proc.stderr.decode('utf-8', 'replace')[-500:]}")
    return np.frombuffer(proc.stdout, dtype=np.float32).astype(np.float64)


def onset_envelope(y: np.ndarray, sr: int = 22050,
                   hop: int = 512, win: int = 2048) -> tuple[np.ndarray, float]:
    """谱通量 onset 包络。返回 (包络, 每帧秒数)。"""
    if len(y) < win:
        return np.zeros(1), hop / sr
    window = np.hanning(win)
    frames = []
    for start in range(0, len(y) - win, hop):
        spec = np.abs(np.fft.rfft(y[start:start + win] * window))
        frames.append(np.log1p(spec * 8))
    mag = np.array(frames)
    flux = np.sum(np.maximum(np.diff(mag, axis=0), 0), axis=1)
    flux = np.concatenate([[0], flux])
    # 局部归一化，压掉音量差异
    kernel = 43
    pad = np.pad(flux, kernel // 2, mode="edge")
    local_mean = np.convolve(pad, np.ones(kernel) / kernel, mode="valid")
    env = np.maximum(flux - local_mean * 0.9, 0)
    peak = env.max()
    if peak > 0:
        env = env / peak
    return env, hop / sr


def estimate_tempo(env: np.ndarray, frame_sec: float) -> float:
    """自相关估 BPM（60–190），带倍频惩罚。"""
    if len(env) < 100:
        return 120.0
    e = env - env.mean()
    corr = np.correlate(e, e, mode="full")[len(e) - 1:]
    best_bpm, best_score = 120.0, -1e18
    for bpm in np.arange(60, 191, 0.5):
        lag = int(round(60.0 / bpm / frame_sec))
        if lag >= len(corr):
            continue
        score = corr[lag] + 0.5 * (corr[2 * lag] if 2 * lag < len(corr) else 0)
        # 偏好 90–160，惩罚极端倍频
        score *= math.exp(-0.5 * ((math.log2(bpm / 125.0)) ** 2) / 0.55 ** 2)
        if score > best_score:
            best_score, best_bpm = score, float(bpm)
    return best_bpm


def track_beats(env: np.ndarray, frame_sec: float, bpm: float) -> list[float]:
    """Ellis 动态规划节拍跟踪：onset 强 + 间隔接近拍长。"""
    period = 60.0 / bpm / frame_sec
    n = len(env)
    if n == 0:
        return []
    tightness = 90.0
    score = env.copy()
    back = np.full(n, -1, dtype=int)
    lo, hi = int(period * 0.55), int(period * 1.9)
    for i in range(n):
        best, best_j = 0.0, -1
        for lag in range(lo, min(hi, i) + 1):
            j = i - lag
            penalty = -tightness * (math.log(lag / period) ** 2) / max(period, 1)
            cand = score[j] + penalty
            if cand > best:
                best, best_j = cand, j
        if best_j >= 0:
            score[i] = env[i] + best
            back[i] = best_j
    end = int(np.argmax(score[int(n * 0.75):])) + int(n * 0.75) if n > 40 else int(np.argmax(score))
    beats_idx = []
    i = end
    while i >= 0:
        beats_idx.append(i)
        i = back[i]
    beats_idx.reverse()
    # 只留 onset 不太弱的拍（去掉静默段硬凑的拍）
    beats = [i * frame_sec for i in beats_idx if env[i] > 0.08]
    return beats


def analyze_music(ffmpeg_bin: str, music: Path) -> dict:
    y = _decode_mono(ffmpeg_bin, music)
    env, frame_sec = onset_envelope(y)
    bpm = estimate_tempo(env, frame_sec)
    beats = track_beats(env, frame_sec, bpm)
    # 强拍：onset 包络在拍点附近的峰值强度
    strengths = []
    for b in beats:
        i = int(b / frame_sec)
        strengths.append(float(env[max(0, i - 1):i + 2].max()) if len(env) else 0)
    return {"bpm": round(bpm, 1), "beats": [round(b, 3) for b in beats],
            "strengths": [round(s, 3) for s in strengths],
            "duration": round(len(y) / 22050, 3)}


_opencc = None
_opencc_tried = False


def _t2s(text: str) -> str:
    """繁转简（与 MP3MP4 相同修正）；没装 opencc 时原样返回，不报错。"""
    global _opencc, _opencc_tried
    if not text:
        return text
    if not _opencc_tried:
        _opencc_tried = True
        try:
            from opencc import OpenCC
            _opencc = OpenCC("t2s")
        except Exception:
            _opencc = None
    if _opencc is None:
        return text
    out = _opencc.convert(text)
    out = out.replace("迳", "径").replace("什麽", "什么")
    return re.sub(r"(?<![显土])著(?![作名称])", "着", out)


def _clean_chars(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", text)


def _whisper_chars(music: Path, model_name: str):
    """faster-whisper 词级时间戳展开到字级（MP3MP4 原法）。

    vad_filter=False、condition_on_previous_text=False：唱歌时 VAD 会切掉
    起句弱音，上下文条件会让重复副歌的时间漂移，MP3MP4 实测后关掉的。
    返回 ([(字, start, end)], 句首时间列表)。
    """
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, _info = model.transcribe(
        str(music), language="zh", word_timestamps=True, beam_size=5,
        condition_on_previous_text=False, vad_filter=False)
    chars, seg_starts = [], []
    for seg in segments:
        seg_starts.append(round(float(seg.start), 3))
        for w in (seg.words or []):
            txt = _clean_chars(_t2s(w.word.strip()))
            if not txt:
                continue
            step = (w.end - w.start) / len(txt)
            for i, ch in enumerate(txt):
                chars.append((ch, w.start + i * step, w.start + (i + 1) * step))
    del model
    return chars, seg_starts


def _align_lyric_lines(lines: list[str], wchars) -> tuple[list[float], list[float]]:
    """歌词全文与转写全文做 SequenceMatcher 字级对齐（MP3MP4 原法）。

    返回 (每行行首时间, 每行匹配率)；没匹配上的行按相邻已知行插值，
    不再像旧版那样直接丢行。时间单调递增、行间隔至少 0.5s。
    """
    lyric_chars, owner = [], []
    for li, line in enumerate(lines):
        for ch in _clean_chars(_t2s(line)):
            lyric_chars.append(ch)
            owner.append(li)
    a = "".join(lyric_chars)
    b = "".join(c for c, _, _ in wchars)
    char_time: list = [None] * len(a)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            char_time[blk.a + k] = (wchars[blk.b + k][1], wchars[blk.b + k][2])
    times, ratios = [], []
    for li in range(len(lines)):
        idx = [i for i, o in enumerate(owner) if o == li]
        got = [char_time[i] for i in idx if char_time[i] is not None]
        ratios.append(len(got) / max(1, len(idx)))
        times.append(got[0][0] if got else None)
    known = [i for i, t in enumerate(times) if t is not None]
    for i in range(len(times)):
        if times[i] is not None:
            continue
        prev = max([k for k in known if k < i], default=None)
        nxt = min([k for k in known if k > i], default=None)
        if prev is not None and nxt is not None:
            times[i] = times[prev] + (times[nxt] - times[prev]) * (i - prev) / (nxt - prev)
        elif prev is not None:
            times[i] = times[prev] + 4.0 * (i - prev)
        elif nxt is not None:
            times[i] = max(0.0, times[nxt] - 4.0 * (nxt - i))
        else:
            times[i] = 4.0 * i
    for i in range(1, len(times)):
        times[i] = max(times[i], times[i - 1] + 0.5)
    return [round(float(t), 3) for t in times], [round(r, 2) for r in ratios]


def vocal_onsets(music: Path, lyrics_lines: list[str] | None = None,
                 model_name: str = "small") -> dict | None:
    """人声起句：移植工位「歌曲 MP3-MP4」实测过的双模型对齐。

    给了歌词时 small+base 双模型各对齐一遍：两模型行首差 <=0.8s 取平均，
    差太多信 small；按匹配率与两模型一致性给每行 high/mid/low 置信，
    低置信行数写进结果明说。base 跑不起来时退回单 small 并标注。
    没给歌词时用 small 转写的句首。没装 faster-whisper 返回 None，
    调用方回落到鼓点卡点并明说。
    """
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return None
    lines = [ln for ln in (lyrics_lines or []) if _clean_chars(ln)]
    chars_small, seg_starts = _whisper_chars(music, model_name)
    if not lines:
        return {"mode": "vocal-segments", "onsets": seg_starts,
                "words": len(chars_small)}
    times_s, ratios = _align_lyric_lines(lines, chars_small)
    times, confidence, dual = times_s, [], False
    try:
        chars_base, _ = _whisper_chars(music, "base")
        times_b, _ = _align_lyric_lines(lines, chars_base)
        dual = True
        times = []
        for i in range(len(lines)):
            agree = abs(times_s[i] - times_b[i])
            times.append(round((times_s[i] + times_b[i]) / 2, 3)
                         if agree <= 0.8 else times_s[i])
            confidence.append(
                "high" if (ratios[i] >= 0.6 and agree <= 0.5) else
                "mid" if (ratios[i] >= 0.4 and agree <= 1.0) else "low")
        for i in range(1, len(times)):
            times[i] = max(times[i], times[i - 1] + 0.5)
    except Exception:
        confidence = ["high" if r >= 0.6 else "mid" if r >= 0.4 else "low"
                      for r in ratios]
    return {"mode": "vocal-lyrics", "onsets": times,
            "words": len(chars_small), "dual_model": dual,
            "match_ratios": ratios, "confidence": confidence,
            "low_confidence_lines": [i + 1 for i, c in enumerate(confidence)
                                     if c == "low"]}

def plan_cuts(n_photos: int, per_photo: float, analysis: dict | None,
              vocal: dict | None = None, beats_per_photo: int = 2,
              intro_dur: float = INTRO_DUR,
              target_duration: float = 0.0) -> tuple[list[float], dict]:
    """算每张照片的起始时刻（相对视频开头）。切点落在拍/人声起句上。

    返回 (boundaries, report)。boundaries 长度 n_photos+1，
    boundaries[0] 是第一张照片出现的时刻（开场结束）。
    """
    report: dict = {"mode": "uniform", "bpm": None, "cuts": []}
    candidates: list[float] = []
    if vocal and vocal.get("onsets"):
        candidates = [t for t in vocal["onsets"] if t >= intro_dur - 0.05]
        report["mode"] = vocal["mode"]
    elif analysis and analysis.get("beats"):
        beats = [b for b in analysis["beats"] if b >= intro_dur - 0.05]
        # 按目标步长逐张选最近的拍点，而不是每隔 N 个拍取一个：
        # 漏检一拍时每隔 N 个会把这张拉长、误差还一路叠加
        ivs = sorted(beats[i + 1] - beats[i] for i in range(len(beats) - 1)) if len(beats) > 2 else []
        step = beats_per_photo * ivs[len(ivs) // 2] if ivs else per_photo
        candidates = []
        if beats:
            # 固定网格（锚定第一拍）逐点吸附最近拍点，误差不叠加
            for i in range(n_photos):
                target = beats[0] + i * step
                near = min(beats, key=lambda b: abs(b - target))
                candidates.append(near if abs(near - target) <= 0.12 else target)
        report["mode"] = "beat"
        report["bpm"] = analysis["bpm"]
    if target_duration and target_duration > 0:
        # 目标时长模式：理想切点均匀分布，有拍点就吸附到最近的拍上
        ideal = [intro_dur + i * per_photo for i in range(n_photos)]
        pool: list[float] = []
        if vocal and vocal.get("onsets"):
            pool = [t for t in vocal["onsets"] if t >= intro_dur - 0.05]
            report["mode"] = vocal["mode"]
        elif analysis and analysis.get("beats"):
            pool = [b for b in analysis["beats"] if b >= intro_dur - 0.05]
            report["mode"] = "beat"
            report["bpm"] = analysis["bpm"]
        cuts = []
        for t in ideal:
            snapped = t
            if pool:
                near = min(pool, key=lambda b: abs(b - t))
                if abs(near - t) <= max(0.22, per_photo * 0.45):
                    snapped = near
            if cuts and snapped - cuts[-1] < 0.25:
                snapped = cuts[-1] + max(0.25, per_photo)
            cuts.append(round(snapped, 3))
        boundaries = cuts + [round(cuts[-1] + per_photo, 3)]
        report["cuts"] = boundaries
        report["intro_end"] = boundaries[0]
        report["target_duration"] = target_duration
        return boundaries, report
    # 候选切点要够、且间隔合理（0.35–2.2 秒），否则回落均匀
    cuts: list[float] = []
    min_gap = 0.25 if beats_per_photo <= 1 else 0.35
    for c in candidates:
        if not cuts or c - cuts[-1] >= min_gap:
            cuts.append(round(c, 3))
        if len(cuts) >= n_photos:
            break
    if len(cuts) < max(3, n_photos // 2):
        cuts = [round(intro_dur + i * per_photo, 3) for i in range(n_photos)]
        report["mode"] = "uniform-fallback"
        report["note"] = "音乐里可用拍点太少，已回落均匀节奏"
    while len(cuts) < n_photos:
        step = cuts[-1] - cuts[-2] if len(cuts) >= 2 else per_photo
        cuts.append(round(cuts[-1] + min(max(step, 0.4), 2.2), 3))
    cuts = cuts[:n_photos]
    last_step = cuts[-1] - cuts[-2] if len(cuts) >= 2 else per_photo
    boundaries = cuts + [round(cuts[-1] + min(max(last_step, 0.4), 2.2), 3)]
    report["cuts"] = boundaries
    report["intro_end"] = boundaries[0]
    return boundaries, report


# ---------------------------------------------------------------- 封面设计
ACCENTS = {
    "gold": (255, 205, 90), "red": (255, 77, 79), "blue": (110, 190, 255),
    "green": (140, 255, 190), "pink": (255, 150, 210), "white": (245, 245, 250),
}


def _cover_photo(path: Path, W: int, H: int) -> Image.Image:
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        scale = max(W / im.width, H / im.height)
        im = im.resize((int(im.width * scale) + 1, int(im.height * scale) + 1),
                       Image.LANCZOS)
        x = (im.width - W) // 2
        y = (im.height - H) // 2
        return im.crop((x, y, x + W, y + H))


def render_cover(photos, W, H, year=2026, title="年度总结",
                 subtitle="这一年，值得被记住", style="poster",
                 accent="gold", cover_index=0, title_scale=1.0,
                 font=None, intro_card="dark", intro_particles="both",
                 intro_bg="navy", intro_element=None,
                 intro_element_pos="bottom-right",
                 intro_element_size=0.22, intro_title_anim="stamp",
                 intro_card_anim="drop", intro_year_anim="flip") -> Image.Image:
    """用户可设计的封面：poster 大字海报 / collage 照片拼贴 / flip 翻页牌。"""
    fonts = Fonts(find_font(font))
    acc = ACCENTS.get(accent, ACCENTS["gold"])
    vertical = H > W
    if style == "flip":
        r = Renderer(photos, W, H, 30, year, title, 0.76, [], fonts,
                     intro_accent=acc, intro_card=intro_card,
                     intro_particles=intro_particles, intro_bg=intro_bg,
                     intro_title_anim=intro_title_anim,
                     intro_card_anim=intro_card_anim,
                     intro_year_anim=intro_year_anim,
                     intro_element=intro_element,
                     intro_element_pos=intro_element_pos,
                     intro_element_size=intro_element_size,
                     intro_subtitle=subtitle)
        # 开头画面本身已带副标题，不再叠一遍（叠了会重影）
        return r.intro_frame(3.8)
    if style == "collage" and len(photos) >= 4:
        img = Image.new("RGB", (W, H), (10, 11, 24))
        cols = 3
        rows = 4 if vertical else 3
        cw, ch = W // cols, int(H * 0.78) // rows
        for i in range(cols * rows):
            p = photos[i % len(photos)]
            tile = _cover_photo(p, cw, ch)
            img.paste(tile, ((i % cols) * cw, (i // cols) * ch))
        d = ImageDraw.Draw(img, "RGBA")
        band_y = int(H * 0.78)
        d.rectangle([0, band_y, W, H], fill=(8, 9, 20, 255))
        d.line([0, band_y, W, band_y], fill=acc + (255,), width=max(3, W // 360))
        f = fonts.get(int(W * 0.085 * title_scale))
        draw_center(d, W // 2, band_y + int(H * 0.025),
                    f"{year} {title}", f, (255, 243, 220, 255))
        fs = fonts.get(int(W * 0.032))
        draw_center(d, W // 2, band_y + int(H * 0.025) + int(W * 0.105),
                    subtitle, fs, acc + (240,))
        return img
    # poster（默认）：封面图全幅 + 暗渐变 + 大字
    idx = min(max(cover_index, 0), len(photos) - 1)
    img = _cover_photo(photos[idx], W, H)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay, "RGBA")
    for i in range(H):
        a = int(215 * (i / H) ** 1.8)
        d.line([0, i, W, i], fill=(5, 6, 16, a))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    fy = fonts.get(int(W * 0.075))
    draw_center(d, W // 2, int(H * 0.60), f"GOOD BYE {year}", fy, acc + (255,))
    f = fonts.get(int(W * (0.16 if vertical else 0.11) * title_scale))
    tw, th = text_size(d, title, f)
    ty = int(H * 0.60) + int(W * 0.10)
    d.text(((W - tw) / 2 + 4, ty + 4), title, font=f, fill=(0, 0, 0, 160))
    d.text(((W - tw) / 2, ty), title, font=f, fill=(255, 246, 228, 255))
    fs = fonts.get(int(W * 0.036))
    draw_center(d, W // 2, ty + th + int(H * 0.03), subtitle, fs,
                (235, 230, 218, 245))
    fh = fonts.get(int(W * 0.040))
    draw_center(d, W // 2, int(H * 0.055), f"HELLO {year + 1}", fh, acc + (255,))
    return img


if __name__ == "__main__":
    sys.exit(main())
