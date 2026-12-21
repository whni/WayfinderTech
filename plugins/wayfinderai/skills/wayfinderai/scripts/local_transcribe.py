"""Offline transcription on the interviewer's machine. No Lark secrets required."""
import argparse
import importlib.util
import json
import re
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


def stamp(t):
    seconds, ms = divmod(round(float(t)*1000), 1000)
    return f'{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02},{ms:03}'


def captions(segments):
    n = 0
    for seg in segments:
        text = ' '.join(seg.text.split())
        if not text:
            continue
        n += 1
        yield f'{n}\n{stamp(seg.start)} --> {stamp(seg.end)}\n{text}\n\n'
    if not n:
        raise ValueError('未识别到语音')


def setup_help():
    win = sys.platform == 'win32'
    launcher = 'py -3.12' if win else 'python3'
    python = r'.\.wf-asr\Scripts\python.exe' if win else './.wf-asr/bin/python'
    return f"""请安装 Python 3.12，并在脚本目录执行以下命令。
{launcher} -m venv .wf-asr
{python} -m pip install faster-whisper
{python} local_transcribe.py --download-model "录音文件完整路径"
首次下载模型需要网络。之后可去掉 --download-model 离线运行。只上传同名 SRT 至原 Lark 文件夹，然后在 WayfinderAI 中继续。"""


def load_model(WhisperModel, model, download):
    # Prefer the cached model so a machine without access to Hugging Face still works once the model exists.
    try:
        return WhisperModel(model, device='cpu', compute_type='int8', local_files_only=True)
    except Exception:
        if not download:
            raise
        print('本机没有缓存模型，正在下载…', flush=True)
        return WhisperModel(model, device='cpu', compute_type='int8', local_files_only=False)


def run(path, model='small', download=False, handoff=False):
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in {'.mp4','.m4a','.mp3','.wav','.mov','.webm','.ogg','.aac','.flac','.wma'}:
        raise ValueError('请选择受支持的音视频文件。')
    target = path.with_suffix('.srt')
    if target.exists():
        raise ValueError('同名 SRT 已存在，请先核对或移走旧稿。')
    data = None
    try:
        from faster_whisper import WhisperModel
        print('正在使用本机 faster-whisper…', flush=True)
        decoder = load_model(WhisperModel, model, download)
        segments, _ = decoder.transcribe(str(path), vad_filter=True, beam_size=5)
        data = ''.join(captions(segments))
    except Exception as exc:
        print('faster-whisper 未能完成转写',type(exc).__name__,str(exc)[:300],file=sys.stderr)
    if not data and shutil.which('whisper') and shutil.which('ffmpeg'):
        cache = Path(os.getenv('XDG_CACHE_HOME',Path.home()/'.cache'))/'whisper'
        if download or (cache/(model+'.pt')).is_file():
            with tempfile.TemporaryDirectory() as tmp:
                print('尝试本机 Whisper CLI…',flush=True)
                result = subprocess.run(['whisper',str(path),'--model',model,'--output_dir',tmp,
                                         '--output_format','srt','--verbose','False'])
                srt = Path(tmp)/target.name
                if not result.returncode and srt.is_file():
                    data = srt.read_text(encoding='utf-8-sig')
    if not data or '-->' not in data:
        raise RuntimeError(setup_help())
    with open(target, 'x', encoding='utf-8', opener=lambda p,f:os.open(p,f,0o600)) as stream:
        stream.write(data)
    message=f'已生成 {target}，共 {data.count("-->")} 段。'
    print(message if handoff else message+'请上传至录音所在的 Lark 文件夹并回到 WayfinderAI。')
    return target


def bootstrap(file, model):
    root = Path(__file__).resolve().parent
    env = root / '.wf-asr'
    python = env / ('Scripts/python.exe' if sys.platform=='win32' else 'bin/python')
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(env)
    subprocess.run([str(python),'-m','pip','install','-r',str(root/'requirements-local.txt')],check=True)
    subprocess.run([str(python),str(Path(__file__).resolve()),'--download-model','--model',model,file],check=True)


class NoHandoffRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


# Cloudflare rejects Python's default urllib User-Agent with error 1010, so name the client explicitly.
USER_AGENT='WayfinderAI-local-transcribe'


def handoff_opener():
    opener=build_opener(NoHandoffRedirect())
    opener.addheaders=[('User-Agent',USER_AGENT)]
    return opener


def transfer_problem(exc):
    # Report the status or error type only. Never include the private transfer URL.
    return f'HTTP {exc.code}' if isinstance(exc,HTTPError) else type(getattr(exc,'reason',exc)).__name__


def handoff_url(value, purpose):
    url=urlsplit(value)
    pattern=rf'/recording/{purpose}/[a-f0-9]{{64}}/[A-Za-z0-9_-]{{43}}'
    if (url.scheme!='https' or url.netloc!='mcp.wayfindertea.com'
            or url.query or url.fragment or not re.fullmatch(pattern,url.path)):
        raise ValueError('不是 WayfinderAI 的原始传输地址，请重新调用 wayfinder_download。')
    return value


def return_subtitle(opener, url, path):
    data=path.read_bytes()
    if not data or len(data)>2_000_000:
        raise ValueError('SRT 为空或超过 2 MB。')
    request=Request(url,data=data,headers={'Content-Type':'text/plain; charset=utf-8'},method='POST')
    try:
        with opener.open(request,timeout=60) as response:
            state=json.load(response)
    except (HTTPError,URLError) as exc:
        raise RuntimeError(f'SRT 回传失败（{transfer_problem(exc)}）。请重新申请地址，用 --return-srt "{path}" 续传。') from None
    if state.get('status') not in ('subtitle_ready','existing'):
        raise RuntimeError(f'SRT 回传未确认。请用 --return-srt "{path}" 续传。')
    print('Lark 已确认字幕可用。')


def run_handoff(payload, model, existing_srt=None):
    upload=handoff_url(payload['subtitle_url'],'subtitle')
    opener=handoff_opener()
    if existing_srt:
        return return_subtitle(opener,upload,Path(existing_srt))
    download=handoff_url(payload['download_url'],'download')
    suffix=Path(payload['file_name']).suffix.lower()
    if suffix not in {'.mp4','.m4a','.mp3','.wav','.mov','.webm','.ogg','.aac','.flac','.wma'}:
        raise ValueError('请选择受支持的音视频文件。')
    work=Path(tempfile.mkdtemp(prefix='wayfinder-whisper-'))
    target=work/('recording'+suffix)
    preserve=False
    try:
        try:
            with opener.open(download,timeout=120) as response, target.open('xb') as dst:
                expected=int(response.headers.get('Content-Length') or 0)
                shutil.copyfileobj(response,dst,length=1024*1024)
        except (HTTPError,URLError) as exc:
            raise RuntimeError(f'录音传输失败（{transfer_problem(exc)}），请重新调用 wayfinder_download。') from None
        if not target.stat().st_size or expected and target.stat().st_size!=expected:
            raise RuntimeError('录音传输不完整，请重新申请地址。')
        if importlib.util.find_spec('faster_whisper'):
            subtitle=run(target,model,download=True,handoff=True)
        else:
            root=Path.home()/'.wayfinderai'/'whisper'
            python=root/('Scripts/python.exe' if sys.platform=='win32' else 'bin/python')
            if not python.exists():
                venv.EnvBuilder(with_pip=True).create(root)
            req=Path(__file__).resolve().with_name('requirements-local.txt')
            subprocess.run([str(python),'-m','pip','install','-r',str(req)],check=True)
            subprocess.run([str(python),str(Path(__file__).resolve()),'--download-model','--handoff-output','--model',model,str(target)],check=True)
            subtitle=target.with_suffix('.srt')
        preserve=True
        return_subtitle(opener,upload,subtitle)
        preserve=False
    finally:
        if preserve:
            target.unlink(missing_ok=True)
        else:
            shutil.rmtree(work)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file',nargs='?')
    parser.add_argument('--setup',action='store_true',help='创建虚拟环境，安装依赖，下载模型并转录')
    parser.add_argument('--handoff',action='store_true',help='从标准输入读取传输信息，自动下载、转录及回传')
    parser.add_argument('--return-srt',help='使用从标准输入收到的新地址续传已生成字幕')
    parser.add_argument('--download-model',action='store_true')
    parser.add_argument('--handoff-output',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--model',choices=['tiny','base','small','medium','large-v3'],default='small')
    args=parser.parse_args()
    try:
        if args.handoff or args.return_srt:
            run_handoff(json.load(sys.stdin),args.model,args.return_srt)
            sys.exit(0)
        file = args.file or input('本机录音文件路径 ').strip().strip('"')
        if args.setup:
            bootstrap(file,args.model)
        else:
            run(file,args.model,args.download_model,handoff=args.handoff_output)
    except (KeyError,OSError,RuntimeError,ValueError,subprocess.CalledProcessError) as e:
        sys.exit(str(e))
