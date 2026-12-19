#!/usr/bin/env python3
"""年度总结视频生成器 - 本地网页界面（Linux / Windows 通用）。

启动后自动打开浏览器：拖照片 -> 选设置 -> 生成 -> 下载 MP4。
照片只在本机处理，不上传任何服务器。
"""
from __future__ import annotations

import cgi
import json
import os
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate import DEFAULT_CREDITS, generate, render_cover  # noqa: E402

PAGE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>年度总结视频生成器</title>
<style>
*{box-sizing:border-box}body{margin:0;font-family:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif;
background:#0a0c1a;color:#f2ead8;min-height:100vh}
.wrap{max-width:860px;margin:0 auto;padding:28px 18px 60px}
h1{font-size:30px;margin:6px 0 4px}h1 .gold{color:#ffcd5a}
.sub{color:#aab; margin:0 0 22px;font-size:14px}
#drop{border:2px dashed #4a4f7a;border-radius:16px;padding:44px 20px;text-align:center;
cursor:pointer;background:#11142a;transition:.2s}
#drop.over{border-color:#ffcd5a;background:#1a1d38}
#drop b{font-size:19px}#drop p{color:#99a;margin:8px 0 0;font-size:13px}
#thumbs{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}
#thumbs figure{margin:0;position:relative;width:84px;height:84px;border-radius:10px;overflow:hidden}
#thumbs img{width:100%;height:100%;object-fit:cover}
#thumbs button{position:absolute;top:3px;right:3px;border:0;border-radius:50%;width:22px;height:22px;
background:rgba(0,0,0,.65);color:#fff;cursor:pointer}
#thumbs figcaption{position:absolute;left:4px;bottom:3px;font-size:11px;color:#fff;
text-shadow:0 1px 3px #000}
.row{display:flex;gap:14px;flex-wrap:wrap;margin:14px 0}
label{font-size:13px;color:#bcc;display:flex;flex-direction:column;gap:6px}
input,select,textarea{background:#171a33;color:#f2ead8;border:1px solid #3a3f66;
border-radius:9px;padding:9px 11px;font-size:15px}
textarea{width:100%;min-height:110px;line-height:1.6}
#go{width:100%;padding:16px;font-size:19px;font-weight:700;border:0;border-radius:14px;
background:linear-gradient(135deg,#ffcd5a,#ff9a3d);color:#2a1c00;cursor:pointer;margin-top:18px}
#go:disabled{opacity:.45;cursor:wait}
#bar{height:10px;background:#22264a;border-radius:6px;overflow:hidden;margin-top:16px;display:none}
#fill{height:100%;width:0;background:linear-gradient(90deg,#ffcd5a,#ff9a3d);transition:width .3s}
#msg{margin-top:12px;color:#cdd;font-size:14px;min-height:20px}
video{width:100%;max-height:70vh;border-radius:14px;margin-top:16px;background:#000}
a.dl{display:block;text-align:center;margin-top:12px;padding:14px;border-radius:12px;
background:#232850;color:#ffcd5a;text-decoration:none;font-weight:700}
.note{color:#889;font-size:12px;margin-top:22px;line-height:1.7}
</style></head><body><div class="wrap">
<h1>年度总结<span class="gold">视频生成器</span></h1>
<p class="sub">拖照片进来，卡点出片：开场翻页牌 + 照片快闪 + 谢幕滚动 + 原创 BGM。照片只在本机处理，不上传。</p>
<div id="drop"><b>把照片拖到这里</b><p>或点击选择（可多选，建议 12–40 张，按你想要的顺序选）</p></div>
<input type="file" id="file" accept="image/*" multiple hidden>
<div id="thumbs"></div>
<div class="row">
<label>年份<input id="year" type="number" value="2026" style="width:110px"></label>
<label>标题<input id="title" value="年度总结" style="width:150px"></label>
<label>画幅<select id="aspect"><option value="vertical">竖屏 9:16（抖音）</option>
<option value="horizontal">横屏 16:9</option></select></label>
<label>节奏<select id="per"><option value="0.76">快闪 0.76 秒/张</option>
<option value="1.14">适中 1.14 秒/张</option><option value="1.52">慢放 1.52 秒/张</option></select></label>
<label>自己的音乐（可选）<input id="music" type="file" accept="audio/*"></label>
</div>
<label style="width:100%">每张照片配文（每行一张，如「2026.04 雪山」，空行=不显示）
<textarea id="captions" style="min-height:64px" placeholder="2026.01 出发&#10;2026.04 雪山"></textarea></label>
<label style="width:100%">歌词（可选：填了且装有 faster-whisper 时按人声起句卡点；纯音乐不用填，自动按鼓点卡）
<textarea id="lyrics" style="min-height:64px"></textarea></label>
<div class="row">
<label>卡点方式<select id="beatmode">
<option value="auto">自动（纯音乐鼓点 / 有歌词人声）</option>
<option value="beat">纯音乐鼓点</option>
<option value="vocal">人声起句</option>
<option value="uniform">均匀节奏（不卡点）</option></select></label>
<label>音乐从第几秒开始<input id="musicstart" type="number" value="0" step="0.1" style="width:100px"></label>
</div>
<h2 style="font-size:19px;margin:26px 0 4px">封面设计</h2>
<p class="sub">选样式、封面图、颜色和副标题，预览满意可下载封面图，也可让片头先展示封面。</p>
<div class="row">
<label>样式<select id="coverstyle"><option value="poster">大字海报</option>
<option value="collage">照片拼贴</option><option value="flip">翻页牌</option></select></label>
<label>点缀色<select id="accent"><option value="gold">金</option><option value="red">红</option>
<option value="blue">蓝</option><option value="green">绿</option><option value="pink">粉</option>
<option value="white">白</option></select></label>
<label>封面用第几张照片<input id="coverindex" type="number" value="1" min="1" style="width:90px"></label>
<label>副标题<input id="subtitle" value="这一年，值得被记住" style="width:200px"></label>
<label>片头展示封面<select id="coverhold"><option value="0">不展示</option>
<option value="1.2" selected>展示 1.2 秒</option><option value="2">展示 2 秒</option></select></label>
</div>
<button id="coverbtn" style="padding:12px 22px;border-radius:11px;border:1px solid #4a4f7a;background:#1a1d38;color:#ffcd5a;cursor:pointer;font-size:15px">预览封面</button>
<div id="coverout"></div>
<label style="width:100%;margin-top:20px">谢幕文字（每行一句，可改）
<textarea id="credits"></textarea></label>
<button id="go">生成视频</button>
<div id="bar"><div id="fill"></div></div>
<div id="msg"></div><div id="out"></div>
<p class="note">内置音乐为原创合成节拍，可放心发布。用自己的音乐请注意版权。
生成 1080p 约需 1–4 分钟（看照片张数和电脑性能），生成时别关这个页面。</p>
</div>
<script>
let photos=[];
const drop=document.getElementById('drop'),file=document.getElementById('file');
drop.onclick=()=>file.click();
['dragover','dragenter'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.add('over')}));
['dragleave','drop'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.remove('over')}));
drop.addEventListener('drop',ev=>add(ev.dataTransfer.files));
file.onchange=()=>add(file.files);
function add(fs){for(const f of fs)if(f.type.startsWith('image/'))photos.push(f);render()}
function render(){const t=document.getElementById('thumbs');t.innerHTML='';
photos.forEach((f,i)=>{const fig=document.createElement('figure');
const img=document.createElement('img');img.src=URL.createObjectURL(f);
const cap=document.createElement('figcaption');cap.textContent=i+1;
const b=document.createElement('button');b.textContent='×';
b.onclick=()=>{photos.splice(i,1);render()};
fig.append(img,cap,b);t.append(fig)});
document.getElementById('msg').textContent=photos.length?`已选 ${photos.length} 张，预计约 ${(4.2+photos.length*parseFloat(document.getElementById('per').value)+2.6).toFixed(0)} 秒`:''}
fetch('/credits').then(r=>r.text()).then(t=>document.getElementById('credits').value=t);
function buildForm(){const fd=new FormData();
photos.forEach((f,i)=>fd.append('photo',f,String(i).padStart(3,'0')+'-'+f.name));
fd.append('year',document.getElementById('year').value);
fd.append('title',document.getElementById('title').value);
fd.append('aspect',document.getElementById('aspect').value);
fd.append('per',document.getElementById('per').value);
fd.append('credits',document.getElementById('credits').value);
fd.append('captions',document.getElementById('captions').value);
fd.append('lyrics',document.getElementById('lyrics').value);
fd.append('beatmode',document.getElementById('beatmode').value);
fd.append('musicstart',document.getElementById('musicstart').value);
fd.append('coverstyle',document.getElementById('coverstyle').value);
fd.append('accent',document.getElementById('accent').value);
fd.append('coverindex',document.getElementById('coverindex').value);
fd.append('subtitle',document.getElementById('subtitle').value);
fd.append('coverhold',document.getElementById('coverhold').value);
const m=document.getElementById('music').files[0];if(m)fd.append('music',m,m.name);
return fd}
document.getElementById('coverbtn').onclick=async()=>{
if(!photos.length){alert('先拖几张照片进来');return}
const r=await fetch('/cover',{method:'POST',body:buildForm()});
if(!r.ok){alert(await r.text());return}
const url=URL.createObjectURL(await r.blob());
document.getElementById('coverout').innerHTML=
`<img src="${url}" style="width:min(340px,100%);border-radius:14px;margin-top:14px">
<a class="dl" href="${url}" download="年度总结封面.jpg">下载封面图</a>`};
document.getElementById('go').onclick=async()=>{
if(!photos.length){alert('先拖几张照片进来');return}
const btn=document.getElementById('go');btn.disabled=true;
const bar=document.getElementById('bar'),fill=document.getElementById('fill');
bar.style.display='block';fill.style.width='2%';
document.getElementById('out').innerHTML='';
const fd=buildForm();
document.getElementById('msg').textContent='上传到本机渲染中…';
const poll=setInterval(async()=>{try{const r=await fetch('/progress');
const j=await r.json();if(j.total>0){fill.style.width=(j.done/j.total*100)+'%';
document.getElementById('msg').textContent=`渲染中 ${Math.round(j.done/j.total*100)}%`}}catch(e){}},700);
try{const r=await fetch('/generate',{method:'POST',body:fd});
clearInterval(poll);
if(!r.ok)throw new Error(await r.text());
const blob=await r.blob();const url=URL.createObjectURL(blob);
fill.style.width='100%';
document.getElementById('msg').textContent='完成！先预览，满意就下载。';
document.getElementById('out').innerHTML=
`<video controls autoplay src="${url}"></video>
<a class="dl" href="${url}" download="年度总结.mp4">下载视频 MP4</a>`;
}catch(e){clearInterval(poll);document.getElementById('msg').textContent='出错了：'+e.message}
btn.disabled=false};
</script></body></html>"""

PROGRESS = {"done": 0, "total": 0}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # 安静
        pass

    def do_GET(self):
        if self.path == "/credits":
            body = "\n".join(DEFAULT_CREDITS).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/progress":
            body = json.dumps(PROGRESS).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        else:
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def do_POST(self):
        if self.path not in ("/generate", "/cover"):
            self.send_error(404)
            return
        try:
            form = cgi.FieldStorage(
                fp=self.rfile, headers=self.headers,
                environ={"REQUEST_METHOD": "POST",
                         "CONTENT_TYPE": self.headers["Content-Type"]})
            with tempfile.TemporaryDirectory(prefix="year-review-ui-") as td:
                td = Path(td)
                items = form["photo"]
                if not isinstance(items, list):
                    items = [items]
                photos = []
                for it in items:
                    name = Path(it.filename or "photo.jpg").name
                    p = td / name
                    p.write_bytes(it.file.read())
                    photos.append(p)
                photos.sort(key=lambda p: p.name)
                music = None
                if "music" in form and form["music"].filename:
                    music = td / Path(form["music"].filename).name
                    music.write_bytes(form["music"].file.read())
                credits = form.getvalue("credits", "").splitlines()
                captions = form.getvalue("captions", "").splitlines() or None
                lyrics = [ln for ln in form.getvalue("lyrics", "").splitlines()
                          if ln.strip()] or None
                cover = {"style": form.getvalue("coverstyle", "poster"),
                         "accent": form.getvalue("accent", "gold"),
                         "subtitle": form.getvalue("subtitle", "这一年，值得被记住"),
                         "cover_index": max(int(form.getvalue("coverindex", "1")) - 1, 0)}
                aspect = form.getvalue("aspect", "vertical")
                if self.path == "/cover":
                    W, H = (960, 540) if aspect == "horizontal" else (540, 960)
                    img = render_cover(
                        photos, W, H,
                        year=int(form.getvalue("year", "2026")),
                        title=form.getvalue("title", "年度总结") or "年度总结",
                        **cover)
                    import io
                    buf = io.BytesIO()
                    img.save(buf, "JPEG", quality=92)
                    data = buf.getvalue()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                PROGRESS.update(done=0, total=0)

                def prog(done, total):
                    PROGRESS.update(done=done, total=total)

                out = td / "年度总结.mp4"
                generate(photos, out,
                         year=int(form.getvalue("year", "2026")),
                         title=form.getvalue("title", "年度总结") or "年度总结",
                         aspect=form.getvalue("aspect", "vertical"),
                         per_photo=float(form.getvalue("per", "0.76")),
                         music=str(music) if music else None,
                         credits=credits, progress=prog,
                         beat_mode=form.getvalue("beatmode", "auto"),
                         lyrics=lyrics, captions=captions, cover=cover,
                         intro_subtitle=cover["subtitle"],
                         cover_hold=float(form.getvalue("coverhold", "0")),
                         music_start=float(form.getvalue("musicstart", "0") or 0),
                         width=int(os.environ["YEAR_REVIEW_WIDTH"]) if os.environ.get("YEAR_REVIEW_WIDTH") else None,
                         height=int(os.environ["YEAR_REVIEW_HEIGHT"]) if os.environ.get("YEAR_REVIEW_HEIGHT") else None)
                data = out.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as e:  # noqa: BLE001
            body = str(e).encode()
            self.send_response(500)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)


def main():
    port = int(os.environ.get("YEAR_REVIEW_PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"年度总结视频生成器已启动：{url}")
    print("用完关掉这个窗口即可。")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
