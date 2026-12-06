# SynapBox 本地语音转写

在项目根目录打开 Windows PowerShell 并运行以下命令。

```powershell
.\start_wsl_asr.ps1
```

脚本会检查监听端口，在 WSL2 的 `Ubuntu-22.04` 中准备依赖与模型，然后在前台启动服务。看到 `ASR ready` 后，可在另一个 PowerShell 窗口检查服务或上传录音。按 Ctrl+C 退出并释放显存。

```powershell
Invoke-RestMethod http://127.0.0.1:8001/health
curl.exe -sS http://127.0.0.1:8001/v1/audio/transcriptions -F "file=@speech.webm" -F "model=Qwen/Qwen3-ASR-0.6B" -F "language=zh"
```

在这台机器上，`/health` 的 `device` 应为 `cuda:0`，`dtype` 应为 `torch.bfloat16`。`vram_allocated_mb` 和 `vram_peak_allocated_mb` 分别报告 PyTorch 当前与峰值分配量，单位为 MiB。接口接受 WAV、WebM/Opus、MP3、Ogg 和 M4A。可选的 `prompt` 作为热词上下文，省略 `language` 或传 `auto` 时由模型判断语言。空文件、短于 50 ms 的录音或数字静音返回 `{"text": ""}`。

## 单独准备环境

```powershell
wsl.exe -d Ubuntu-22.04 -- bash wsl_asr/setup_wsl.sh
```

脚本使用 `/home/pb/.local/bin/uv` 和 Python 3.11。虚拟环境位于 `/home/pb/.cache/synapbox-qwen3-asr/.venv`，权重位于 `/home/pb/.cache/huggingface/synapbox/Qwen/Qwen3-ASR-0.6B`。默认从 ModelScope 下载。设置 `HF_ENDPOINT=https://hf-mirror.com` 可选择 Hugging Face 镜像，也可用 `QWEN_ASR_SOURCE` 显式选择 `modelscope` 或 `huggingface`。完整的本地快照可直接复用。音频由 PyAV 在内存中解码和重采样。

PowerShell 启动脚本会将 `HF_ENDPOINT`、`QWEN_ASR_SOURCE`、`QWEN_ASR_MODEL`、`QWEN_ASR_HOST`、`QWEN_ASR_PORT` 传给 WSL。默认监听 `127.0.0.1:8001`。修改端口时，同步更新 Windows 后端的 `LOCAL_ASR_BASE`。

## 后端配置

项目根目录的 `.env` 使用以下配置。后端重启时加载新值。

```dotenv
ASR_MODEL=local
ASR_FALLBACK_MODELS=qwen3-omni-flash,whisper-1,gemini-2.5-flash
LOCAL_ASR_BASE=http://127.0.0.1:8001/v1
LOCAL_ASR_MODEL=Qwen/Qwen3-ASR-0.6B
LOCAL_ASR_TIMEOUT_S=120
```

SynapBox 会将录音和热词发送给本地服务。连接限时 0.8 秒，本地转写请求默认最多等待 120 秒，可用 `LOCAL_ASR_TIMEOUT_S` 调整。发生错误时，后端按配置顺序尝试有凭据的云端候选。留空 `LLM_API_KEY` 可用本地转写和离线规则播控。静音会结束本次请求。

Apple 芯片的 Mac 通过 MPS 使用 GPU 转写，`/health` 会显示 `device=mps` 和 `dtype=torch.float16`。首次推理需要准备 GPU 运算，通常比后续请求慢。
