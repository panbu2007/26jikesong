#!/usr/bin/env bash
set -euo pipefail

uv=/home/pb/.local/bin/uv
venv=/home/pb/.cache/synapbox-qwen3-asr/.venv
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

case "${1:-}" in
    --serve)
        port=${QWEN_ASR_PORT:-8001}
        mkdir -p "${venv%/*}"
        exec 9>"${venv%/*}/listen-$port.lock"
        if ! flock -n 9 || [[ -n "$(ss -H -ltn "sport = :$port")" ]]; then
            echo "ASR port $port is already in use or starting." >&2
            exit 1
        fi
        ;;
    "") ;;
    *) echo "Usage: bash setup_wsl.sh [--serve]" >&2; exit 2 ;;
esac

if [[ ! -x "$venv/bin/python" ]]; then
    "$uv" venv --python 3.11 "$venv"
fi
# The PyPI Linux wheels for this matched pair use CUDA 12.8 and support Ampere.
"$uv" pip install --python "$venv/bin/python" 'torch==2.8.0' 'torchvision==0.23.0' \
    'qwen-asr==0.0.6' fastapi uvicorn python-multipart av numpy modelscope

if [[ ${1:-} == --serve ]]; then
    exec "$venv/bin/python" server.py
fi
exec "$venv/bin/python" server.py --prepare
