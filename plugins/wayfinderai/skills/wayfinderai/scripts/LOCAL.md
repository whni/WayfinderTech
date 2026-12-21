# 在自己的电脑上转写

只在文件夹只有录音时需要此步骤。已有完整的 Lark 逐字稿可直接继续。ChatGPT 网页不能启动电脑上的程序。无需在电脑配置 Lark 密钥或启动服务器。

1. 打开 WayfinderAI 提供的原录音链接，用本人 Lark 帐号下载。若 ChatGPT 说它不能把录音下载到自己的运行环境，仍可打开 Lark 原文件测试本人是否有下载权限。已有本地工具可直接导出 UTF-8 SRT，保留时间戳。或者下载本项目的 [local_transcribe.py](local_transcribe.py)，在脚本目录运行下方命令。脚本先找当前 Python 环境中的 faster-whisper 和 small 模型，再尝试 PATH 中的 Whisper CLI、FFmpeg 及缓存模型。默认离线，不覆盖同名字幕。
2. 把输出放回 Lark 同一个文件夹。举例来说，访谈.mp4 对应 访谈.srt。每个文件夹只放一份录音。字幕包含访谈原文，请保持与录音相同的访问范围。
3. 在原 ChatGPT 对话中说「已上传，继续翻译、生成报告、核对漏项，先预检」。核对后再确认入库。中断时使用同一连接和原文件夹继续。别在翻译中途替换 SRT。

## 在 ChatGPT 自带的 Python 和 Whisper 环境中运行

如果对话提供可运行 Python 并请求外部 HTTPS 的执行环境，可以让 WayfinderAI 调用 `wayfinder_download`。它用本人现有授权取得一个五分钟内有效的一次性录音下载地址，以及一个三十分钟内有效、只对应同一录音的 SRT 回传地址。执行环境可从同一工具结果里的脚本和依赖清单地址取文件，无需登录 GitHub。将工具结果的 JSON 通过标准输入交给 `python3 local_transcribe.py --handoff`，脚本自动取文件、创建虚拟环境（如需）、安装依赖、下载模型、运行 Whisper 并回传。回传地址失效时重新调用工具，然后用 `--return-srt` 续传已生成的字幕。随后继续原流程。不要把临时传输地址贴到聊天正文，也不需要上传录音附件。

## 已安装工具

macOS 或 Linux 用 `python3 local_transcribe.py "访谈.mp4"`，Windows 用 `py local_transcribe.py "访谈.mp4"`。如果模型安装在特定虚拟环境中，请用该环境的 Python。

## 用打包脚本自动配置

Marketplace 插件的 `skills/wayfinderai/scripts/` 包含本机程序、依赖版本和这份指南。手动排障时，请在该脚本目录运行命令。安装 Python 3.12 后，在目录内执行 `python3 local_transcribe.py --setup "访谈.mp4"`。Windows 用 `py -3.12`。脚本自动建虚拟环境、下载依赖和模型并转录。首次运行需联网，后续可用虚拟环境中的 Python 离线运行。

## 手动配置

先安装 [Python 3.12](https://www.python.org/downloads/)。首次安装依赖、下载公开模型需要网络，识别在本地进行。后续去掉 --download-model。路径中有空格时保留引号。

### macOS 和 Linux

```sh
python3 -m venv .wf-asr
.wf-asr/bin/python -m pip install faster-whisper
.wf-asr/bin/python local_transcribe.py --download-model "访谈.mp4"
```

### Windows PowerShell

```powershell
py -3.12 -m venv .wf-asr
.\.wf-asr\Scripts\python.exe -m pip install faster-whisper
.\.wf-asr\Scripts\python.exe local_transcribe.py --download-model "访谈.mp4"
```

若依赖安装成功但识别失败，先检查文件是否能正常播放、路径和写入权限，再尝试已有转录工具导出字幕。没有语音、字幕时间倒序或出现重复文件时先核对输入。专有名词、评分和价格应对照原音核实。
