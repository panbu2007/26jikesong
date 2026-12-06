"""Single-worker, OpenAI-compatible transcription for the SynapBox WSL service."""
import asyncio
import io
import json
import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

import av
import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from safetensors import SafetensorError, safe_open

MODEL_ID = os.getenv("QWEN_ASR_MODEL", "Qwen/Qwen3-ASR-0.6B")
MODEL_DIR = Path.home() / ".cache" / "huggingface" / "synapbox" / MODEL_ID
SAMPLE_RATE = 16000
GPU_LOCK = asyncio.Lock()
LOG = logging.getLogger("uvicorn.error")
LANGUAGES = {
    "zh": "Chinese", "en": "English", "yue": "Cantonese", "ar": "Arabic",
    "de": "German", "fr": "French", "es": "Spanish", "pt": "Portuguese",
    "id": "Indonesian", "it": "Italian", "ko": "Korean", "ru": "Russian",
    "th": "Thai", "vi": "Vietnamese", "ja": "Japanese", "tr": "Turkish",
    "hi": "Hindi", "ms": "Malay", "nl": "Dutch", "sv": "Swedish",
    "da": "Danish", "fi": "Finnish", "pl": "Polish", "cs": "Czech",
    "fil": "Filipino", "fa": "Persian", "el": "Greek", "hu": "Hungarian",
    "mk": "Macedonian", "ro": "Romanian",
}


def verify_snapshot() -> None:
    for name in ("config.json", "generation_config.json", "preprocessor_config.json", "tokenizer_config.json",
                 "chat_template.json", "vocab.json"):
        json.loads((MODEL_DIR / name).read_bytes())
    if not (MODEL_DIR / "merges.txt").stat().st_size:
        raise ValueError("Empty tokenizer merges")
    index = MODEL_DIR / "model.safetensors.index.json"
    weights = set(json.loads(index.read_bytes())["weight_map"].values()) if index.exists() else {"model.safetensors"}
    if not weights:
        raise ValueError("Empty weight index")
    for name in weights:
        with safe_open(str(MODEL_DIR / name), framework="pt") as shard:
            if not shard.keys():
                raise ValueError(f"Empty weights in {name}")


def prepare_model() -> None:
    try:
        verify_snapshot()
        return
    except (OSError, ValueError, KeyError, SafetensorError):
        pass
    default_source = "huggingface" if os.getenv("HF_ENDPOINT") else "modelscope"
    source = os.getenv("QWEN_ASR_SOURCE", default_source)
    print(f"Downloading {MODEL_ID} from {source} to {MODEL_DIR}", flush=True)
    if source == "modelscope":
        os.environ.setdefault("MODELSCOPE_DOWNLOAD_PARALLEL_WORKERS", "8")
        os.environ.setdefault("MODELSCOPE_DOWNLOAD_PART_SIZE_MB", "16")
        from modelscope import snapshot_download
        snapshot_download(MODEL_ID, local_dir=str(MODEL_DIR))
    elif source == "huggingface":
        from huggingface_hub import snapshot_download
        snapshot_download(MODEL_ID, local_dir=MODEL_DIR,
                          endpoint=os.getenv("HF_ENDPOINT", "https://hf-mirror.com"))
    else:
        raise ValueError("QWEN_ASR_SOURCE must be modelscope or huggingface")
    verify_snapshot()


def load_model():
    prepare_model()
    from qwen_asr import Qwen3ASRModel

    device, dtype = "cpu", torch.float32
    if torch.cuda.is_available():
        device = "cuda:0"
        dtype = torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float16
    elif torch.backends.mps.is_available():
        device, dtype = "mps", torch.float16
    model = Qwen3ASRModel.from_pretrained(
        str(MODEL_DIR), dtype=dtype, device_map=device, max_inference_batch_size=4, max_new_tokens=128,
    )
    return model, device, dtype


@asynccontextmanager
async def lifespan(app: FastAPI):
    started = time.perf_counter()
    app.state.asr, app.state.device, app.state.dtype = await asyncio.to_thread(load_model)
    app.state.load_ms = round((time.perf_counter() - started) * 1000)
    LOG.info("ASR ready model=%s device=%s dtype=%s load_ms=%d",
             MODEL_ID, app.state.device, app.state.dtype, app.state.load_ms)
    yield
    del app.state.asr


app = FastAPI(title="SynapBox local ASR", lifespan=lifespan)


@app.get("/health")
async def health():
    cuda = torch.cuda.is_available()
    return {"status": "ok", "model": MODEL_ID, "device": app.state.device, "cuda_available": cuda,
            "dtype": str(app.state.dtype), "load_ms": app.state.load_ms,
            "vram_allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1) if cuda else 0,
            "vram_peak_allocated_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1) if cuda else 0}


def decode_audio(data: bytes) -> np.ndarray:
    frames = []
    with av.open(io.BytesIO(data), options={"protocol_whitelist": "pipe"}) as container:
        if not container.streams.audio:
            raise ValueError("No audio stream")
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=SAMPLE_RATE)
        for frame in container.decode(container.streams.audio[0]):
            frames.extend(part.to_ndarray().ravel() for part in resampler.resample(frame))
        frames.extend(part.to_ndarray().ravel() for part in resampler.resample(None))
    pcm = np.concatenate(frames) if frames else np.empty(0, dtype=np.float32)
    np.nan_to_num(pcm, copy=False)
    return pcm.clip(-1.0, 1.0, out=pcm)


def language_name(language: str) -> str | None:
    tag = language.strip().casefold().replace("_", "-").split("-")[0]
    if tag in ("", "auto"):
        return None
    name = LANGUAGES.get(tag, tag.capitalize())
    if name not in LANGUAGES.values():
        raise HTTPException(422, f"Unsupported language: {language}")
    return name


def recognize(asr, pcm: np.ndarray, context: str, language: str | None) -> str:
    with torch.inference_mode():
        result = asr.transcribe(audio=(pcm, SAMPLE_RATE), context=context, language=language)
    return result[0].text.strip()


@app.post("/v1/audio/transcriptions")
async def transcriptions(request: Request, file: UploadFile, model: str = Form(""),
                         language: str = Form("zh"), prompt: str = Form("")):
    started = time.perf_counter()
    # OpenAI clients can omit language to request language detection.
    lang = language_name(language) if "language" in await request.form() else None
    data = await file.read()
    try:
        pcm = await asyncio.to_thread(decode_audio, data) if data else np.empty(0, dtype=np.float32)
    except (av.FFmpegError, ValueError) as exc:
        raise HTTPException(400, "Invalid audio upload") from exc
    text = ""
    if pcm.size >= SAMPLE_RATE // 20 and pcm.any():
        async with GPU_LOCK:
            job = asyncio.create_task(asyncio.to_thread(recognize, request.app.state.asr, pcm, prompt, lang))
            try:
                text = await asyncio.shield(job)
            except asyncio.CancelledError:
                # A cancelled HTTP request cannot stop the CUDA worker thread.
                await job
                raise
    LOG.info("ASR audio_ms=%.0f elapsed_ms=%.0f text=%r",
             pcm.size * 1000 / SAMPLE_RATE, (time.perf_counter() - started) * 1000, text)
    return {"text": text}


if __name__ == "__main__":
    if sys.argv[1:] == ["--prepare"]:
        prepare_model()
        print(f"Verified {MODEL_ID} in {MODEL_DIR}", flush=True)
    else:
        uvicorn.run(app, host=os.getenv("QWEN_ASR_HOST", "127.0.0.1"),
                    port=int(os.getenv("QWEN_ASR_PORT", "8001")), workers=1)
