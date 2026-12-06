#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export PATH="${PATH:-/usr/bin:/bin}:$HOME/.volta/bin:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/sbin:/sbin"

if [[ ! -x backend/.venv/bin/python ]]; then
    command -v uv >/dev/null || { echo "首次启动需要 uv。" >&2; exit 1; }
    uv venv --allow-existing --python 3.11 backend/.venv
fi

exec backend/.venv/bin/python -u - "$@" <<'PY'
import argparse
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

parser = argparse.ArgumentParser(description="启动灵犀声场控制台")
parser.add_argument("--no-browser", action="store_true", help="启动后只显示控制台地址")
args = parser.parse_args()
ROOT = Path.cwd()
frontend = ROOT / "frontend"
console = "http://127.0.0.1:5173"
api = "http://127.0.0.1:8000/api/health"
children = []

def local_get(url):
    endpoint = urlsplit(url)
    conn = http.client.HTTPConnection(endpoint.hostname, endpoint.port, timeout=2)
    try:
        conn.request("GET", endpoint.path or "/")
        response = conn.getresponse()
        return response.read(32768) if response.status == 200 else b""
    except (OSError, http.client.HTTPException):
        return b""
    finally:
        conn.close()

def healthy(url, **expected):
    try:
        data = json.loads(local_get(url))
    except (ValueError, UnicodeError):
        return False
    return isinstance(data, dict) and data.get("status") == "ok" and all(
        data.get(key) == value for key, value in expected.items())

def frontend_ready():
    return b"<title>SynapBox" in local_get(console)

def console_ready():
    return healthy(api, service="SynapBox") and frontend_ready() and healthy(console + "/api/health", service="SynapBox")

def port_in_use(host, port):
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False

def show_console(message):
    print(f"{message}  {console}")
    if not args.no_browser:
        subprocess.run(["/usr/bin/open", console], check=False)

def take_lock(lock):
    waiting = False
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if console_ready():
                return False
            if not waiting:
                print("已有启动窗口，正在等待控制台就绪…")
                waiting = True
            time.sleep(0.5)

def prepare_frontend():
    stamp = frontend / "node_modules" / ".synapbox-lock"
    fingerprint = hashlib.sha256((frontend / "package-lock.json").read_bytes()).hexdigest()
    if ((frontend / "node_modules/vite/bin/vite.js").is_file() and stamp.is_file()
            and stamp.read_text().strip().lower() == fingerprint):
        return
    subprocess.run(["npm", "ci", "--prefer-offline", "--no-audit", "--no-fund"], cwd=frontend, check=True)
    stamp.write_text(fingerprint + "\n")

def start(name, command, **kwargs):
    proc = subprocess.Popen(command, start_new_session=True, **kwargs)
    children.append((name, proc))

def check_children():
    for name, proc in children:
        code = proc.poll()
        if code is not None:
            raise SystemExit(f"{name}已退出（{code}），请查看上方日志。")

def stop(_signum, _frame):
    raise KeyboardInterrupt

def start_local_asr(settings):
    from backend.voice.asr_tts import _is_local_asr_model

    endpoint = urlsplit(settings.LOCAL_ASR_BASE.strip())
    if endpoint.scheme != "http" or endpoint.hostname not in ("127.0.0.1", "localhost", "::1"):
        return None
    if not any(_is_local_asr_model(name, settings) for name in settings.asr_model_chain()):
        return None
    model = settings.LOCAL_ASR_MODEL
    health_url = f"{endpoint.scheme}://{endpoint.netloc}/health"
    if healthy(health_url, model=model):
        print("已连接正在运行的本地语音转写服务。")
        return (health_url, model)
    port = str(endpoint.port or 80)
    if port in ("8000", "5173") or port_in_use(endpoint.hostname, int(port)):
        raise SystemExit(f"本地语音转写端口 {port} 已被占用或与控制台冲突，请检查 LOCAL_ASR_BASE。")
    venv = ROOT / "wsl_asr" / ".venv"
    python = venv / "bin" / "python"
    if not python.is_file():
        subprocess.run(["uv", "venv", "--python", sys.executable, venv], check=True)
    subprocess.run(["uv", "pip", "install", "--python", python, "torch==2.8.0", "torchvision==0.23.0",
                    "qwen-asr==0.0.6", "fastapi", "uvicorn", "python-multipart", "av", "numpy<2", "modelscope"],
                   check=True)
    print(f"正在载入语音模型 {model} …")
    start("本地语音转写", [python, ROOT / "wsl_asr" / "server.py"],
          env={**os.environ, "QWEN_ASR_MODEL": model, "QWEN_ASR_HOST": endpoint.hostname, "QWEN_ASR_PORT": port})
    return (health_url, model)

for sig in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
    signal.signal(sig, stop)

try:
    lock = (ROOT / "backend" / ".venv" / ".synapbox-launch.lock").open("a")
    if not take_lock(lock) or console_ready():
        show_console("灵犀声场已在运行")
        sys.exit(0)
    backend_up = healthy(api, service="SynapBox")
    frontend_up = frontend_ready()
    for port, recognized in [(8000, backend_up), (5173, frontend_up)]:
        if not recognized and port_in_use("127.0.0.1", port):
            raise SystemExit(f"端口 {port} 已有服务监听，未能确认是灵犀声场。请检查占用该端口的服务。")
    if backend_up and frontend_up:
        raise SystemExit("网页无法通过 /api/health 访问灵犀声场后端，请检查网页代理。")
    for tool in (["uv"] if frontend_up else ["uv", "node", "npm"]):
        if not shutil.which(tool):
            raise SystemExit(f"启动需要 {tool}，请安装后重试。")
    if not (ROOT / ".env").exists():
        with (ROOT / ".env.example").open("rb") as source, os.fdopen(
                os.open(ROOT / ".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as target:
            shutil.copyfileobj(source, target)
    subprocess.run(["uv", "sync", "--project", "backend", "--locked", "--python", "3.11"], check=True)
    from backend.config import Settings
    if not frontend_up:
        prepare_frontend()
    asr = start_local_asr(Settings.load())
    if not backend_up:
        start("后端", [sys.executable, "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1",
                      "--port", "8000"])
    if not frontend_up:
        start("网页", ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1",
                      "--port", "5173", "--strictPort"], cwd=frontend)
    while asr and not healthy(asr[0], model=asr[1]):
        check_children()
        time.sleep(0.5)
    while not console_ready():
        check_children()
        time.sleep(0.5)
    show_console("控制台已就绪")
    print("在此窗口按 Ctrl+C 结束运行。")
    while True:
        check_children()
        time.sleep(0.5)
except KeyboardInterrupt:
    pass
finally:
    for _, proc in reversed(children):
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for _, proc in children:
        try:
            proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
PY
