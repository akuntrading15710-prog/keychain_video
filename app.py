import os, re, tempfile, subprocess, secrets, ipaddress, socket
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, UploadFile, File, Form, Header, HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
import numpy as np

APP_DIR = Path(__file__).parent
app = FastAPI(title='KeyChain Video Studio')
app.mount('/static', StaticFiles(directory=APP_DIR/'static'), name='static')
API_KEY = os.getenv('KEYCHAIN_API_KEY', '')
MAX_BYTES = 80 * 1024 * 1024
FRAME_BYTES = 1024

@app.get('/', response_class=HTMLResponse)
def home():
    return (APP_DIR/'templates'/'index.html').read_text(encoding='utf-8')

def auth(authorization):
    if API_KEY and not secrets.compare_digest((authorization or '').removeprefix('Bearer ').strip(), API_KEY):
        raise HTTPException(401, 'API key tidak valid')

def validate_public_url(url):
    p = urlparse(url)
    if p.scheme != 'https' or not p.hostname or p.username or p.password:
        raise HTTPException(400, 'Gunakan URL HTTPS langsung ke file video publik.')
    try:
        infos = socket.getaddrinfo(p.hostname, 443, type=socket.SOCK_STREAM)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                raise HTTPException(400, 'Alamat tujuan tidak diizinkan.')
    except socket.gaierror:
        raise HTTPException(400, 'Host URL tidak dapat ditemukan.')
    return url

def run_ffmpeg(input_path, fps, duration_limit=45):
    probe = subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(input_path)], capture_output=True, text=True, timeout=15)
    try: duration = float(probe.stdout.strip())
    except: raise HTTPException(400, 'Video tidak dapat dibaca atau durasinya tidak diketahui.')
    if duration <= 0 or duration > duration_limit:
        raise HTTPException(400, f'Durasi video harus 1 sampai {duration_limit} detik pada versi gratis ini.')
    cmd=['ffmpeg','-v','error','-i',str(input_path),'-vf',f'fps={fps},scale=128:64:force_original_aspect_ratio=decrease:flags=lanczos,pad=128:64:(ow-iw)/2:(oh-ih)/2:black','-frames:v','450','-f','rawvideo','-pix_fmt','gray','pipe:1']
    proc=subprocess.run(cmd,capture_output=True,timeout=90)
    if proc.returncode != 0: raise HTTPException(400, 'FFmpeg gagal membaca video. Coba MP4 H.264 yang dapat diakses publik.')
    raw=proc.stdout
    n=len(raw)//(128*64)
    if n<1: raise HTTPException(400, 'Tidak ada frame yang berhasil dibuat.')
    return [raw[i*8192:(i+1)*8192] for i in range(n)]

def make_frame(raw, opts):
    im=Image.frombytes('L',(128,64),raw)
    if opts.get('rotate') in ('90','180','270'):
        im=im.rotate(int(opts['rotate']), expand=False)
    im=ImageEnhance.Brightness(im).enhance(max(0.1,min(2.0,float(opts.get('brightness',100))/100)))
    im=ImageEnhance.Contrast(im).enhance(max(0.1,min(3.0,float(opts.get('contrast',100))/100)))
    if opts.get('invert')=='true': im=ImageOps.invert(im)
    bias=max(0,min(255,int(opts.get('dither_bias',128))))
    a=np.asarray(im,dtype=np.int16)
    # Dither ringan: threshold disesuaikan dengan bias; output bitmap 1-bit.
    threshold=bias
    if opts.get('dither')=='true':
        yy,xx=np.indices(a.shape); threshold_map=threshold + (((xx%4)+(yy%4)*4)-7.5)*3
        bw=a>=threshold_map
    else: bw=a>=threshold
    xoff=max(-127,min(127,int(opts.get('x_offset',0)))); yoff=max(-63,min(63,int(opts.get('y_offset',0))))
    out=np.zeros((64,128),dtype=np.uint8)
    ys,xs=np.where(bw)
    nx=xs+xoff; ny=ys+yoff
    valid=(nx>=0)&(nx<128)&(ny>=0)&(ny<64)
    out[ny[valid],nx[valid]]=1
    packed=bytearray(1024)
    for y in range(64):
        for x in range(128):
            if out[y,x]: packed[(y*128+x)//8] |= 0x80 >> ((y*128+x)%8)
    return bytes(packed), Image.fromarray((out*255).astype('uint8'))

def convert(path, opts):
    fps=max(1,min(20,int(opts.get('fps',10))))
    raws=run_ffmpeg(path,fps)
    out=bytearray(); preview=None
    for raw in raws:
        frame,preview=make_frame(raw,opts); out.extend(frame)
    return bytes(out),len(raws),preview

@app.post('/api/convert-file')
async def convert_file(file: UploadFile=File(...), fps: int=Form(10), rotate: str=Form('0'), brightness: int=Form(100), contrast: int=Form(100), dither_bias: int=Form(128), dither: str=Form('false'), invert: str=Form('false'), x_offset: int=Form(0), y_offset: int=Form(0), authorization: str|None=Header(default=None)):
    auth(authorization)
    suffix=Path(file.filename or 'video.mp4').suffix[:10] or '.mp4'
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/('input'+suffix); data=await file.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES: raise HTTPException(413,'Ukuran file maksimal 80 MB.')
        p.write_bytes(data)
        opts=locals(); blob,count,preview=convert(p,opts)
    return Response(blob, media_type='application/octet-stream', headers={'Content-Disposition':'attachment; filename="keychain_video.bin"','X-Frame-Count':str(count),'X-Frame-Bytes':str(FRAME_BYTES)})

@app.post('/api/convert-url')
def convert_url(url: str=Form(...), fps: int=Form(10), rotate: str=Form('0'), brightness: int=Form(100), contrast: int=Form(100), dither_bias: int=Form(128), dither: str=Form('false'), invert: str=Form('false'), x_offset: int=Form(0), y_offset: int=Form(0), authorization: str|None=Header(default=None)):
    auth(authorization); validate_public_url(url)
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/'input.mp4'
        # URL input deliberately limited to direct HTTPS media URLs; no platform scraping/login/DRM bypass.
        proc=subprocess.run(['ffmpeg','-v','error','-i',url,'-t','45','-fs',str(MAX_BYTES),'-c','copy','-y',str(p)],capture_output=True,timeout=60)
        if proc.returncode or not p.exists() or p.stat().st_size==0: raise HTTPException(400,'URL tidak dapat diunduh sebagai video langsung. Gunakan tautan HTTPS MP4 publik.')
        opts=locals(); blob,count,preview=convert(p,opts)
    return Response(blob, media_type='application/octet-stream', headers={'Content-Disposition':'attachment; filename="keychain_video.bin"','X-Frame-Count':str(count),'X-Frame-Bytes':str(FRAME_BYTES)})
