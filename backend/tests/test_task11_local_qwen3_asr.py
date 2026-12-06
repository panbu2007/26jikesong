import asyncio
import base64
import io
import json
import shutil
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import ROOT, Settings
from backend.voice.asr_tts import HOTWORDS

LOCAL = "http://local-asr.invalid/v1/"
CLOUD = "https://cloud.invalid/v1"
MODEL = "Qwen/Qwen3-ASR-0.6B"


@pytest.fixture
def voice_app(tmp_path):
    wav = io.BytesIO()
    with wave.open(wav, "wb") as clip:
        clip.setparams((1, 2, 16000, 0, "NONE", "PCM"))
        clip.writeframes(b"\x20\x00" * 1600)
    audio = wav.getvalue()
    library = tmp_path / "library"
    (library / "upbeat_pop").mkdir(parents=True)
    (library / "upbeat_pop" / "晴天.wav").write_bytes(audio)
    shutil.copyfile(ROOT / "audio_library" / "manifest.json", library / "manifest.json")

    def client(provider, *, key="test-cloud-key", primary="local", fallbacks="", local_base=LOCAL, **overrides):
        settings = Settings(LLM_API_KEY=key, LLM_API_BASE=CLOUD, LOCAL_ASR_BASE=local_base,
                            ASR_MODEL=primary, ASR_FALLBACK_MODELS=fallbacks, **overrides)
        return TestClient(create_app(settings, hardware=False, library_dir=library,
                                     memory_path=tmp_path / "memory.json", http_transport=httpx.MockTransport(provider)))

    return client, {"file": ("speech.wav", audio, "audio/wav")}


def completion(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


@pytest.mark.parametrize("primary", ["local", "qwen3-asr-local", "local:studio", MODEL])
def test_local_multipart_normalizes_and_plays_once(voice_app, primary):
    client_for, files = voice_app
    calls = []

    def provider(request):
        calls.append(request.url.host)
        if request.url.host == "local-asr.invalid":
            assert request.url.path == "/v1/audio/transcriptions"
            assert request.extensions["timeout"] == {"connect": 0.8, "read": 120, "write": 8, "pool": 8}
            assert "authorization" not in request.headers
            assert request.headers["content-type"].startswith("multipart/form-data;")
            for key, value in {"model": MODEL, "language": "zh", "prompt": HOTWORDS}.items():
                assert f'name="{key}"\r\n\r\n{value}\r\n'.encode() in request.content
            assert b'filename="speech.wav"' in request.content and files["file"][1] in request.content
            return httpx.Response(200, json={"text": "現在臨時放手晴天"})
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-cloud-key"
        assert json.loads(request.content)["messages"][-1]["content"] == "现在临时放首晴天"
        return completion('{"intent":"ONE_SHOT_PLAY","profile":"upbeat_pop","track":"晴天"}')

    with client_for(provider, primary=primary) as client:
        result = client.post("/api/voice/transcribe", files=files).json()
        state = client.get("/api/state").json()
    assert result["status"] == "ok" and result["text"] == "现在临时放首晴天"
    assert result["route"]["intent"] == "ONE_SHOT_PLAY"
    assert state["playing"] and state["current_track"]["title"] == "晴天" and state["playback_revision"] == 1
    assert calls == ["local-asr.invalid", "cloud.invalid"]


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout])
def test_local_failure_replays_audio_to_omni(voice_app, error):
    client_for, files = voice_app
    calls = []

    def provider(request):
        if request.url.host == "local-asr.invalid":
            calls.append("local")
            assert request.extensions["timeout"]["connect"] == 0.8 and request.extensions["timeout"]["read"] == 120
            assert "authorization" not in request.headers
            raise error("local ASR unavailable", request=request)
        body = json.loads(request.content)
        calls.append(body["model"])
        assert request.headers["authorization"] == "Bearer test-cloud-key"
        if body["model"] == "qwen3-omni-flash":
            audio, _ = body["messages"][-1]["content"]
            assert request.extensions["timeout"]["read"] == 8
            assert audio["input_audio"] == {"data": "data:audio/wav;base64," +
                                            base64.b64encode(files["file"][1]).decode(), "format": "wav"}
            return completion("聲音輕一點")
        return completion('{"intent":"PLAYBACK_CONTROL","action":"VOLUME_DOWN"}')

    with client_for(provider, fallbacks="qwen3-omni-flash,whisper-1") as client:
        result = client.post("/api/voice/transcribe", files=files).json()
    assert result["status"] == "ok" and result["text"] == "声音轻一点"
    assert result["route"]["action"] == "VOLUME_DOWN" and calls == ["local", "qwen3-omni-flash", "gpt-4.1"]


@pytest.mark.parametrize(("primary", "fallbacks"), [("local", ""), ("whisper-1", "local")])
def test_local_only_without_cloud_key_uses_rules(voice_app, primary, fallbacks):
    client_for, files = voice_app
    calls = []

    def provider(request):
        calls.append(str(request.url))
        assert "authorization" not in request.headers
        return httpx.Response(200, json={"text": "把凳子騎的泡沫聲音調輕一點"})

    with client_for(provider, key="", primary=primary, fallbacks=fallbacks) as client:
        before = client.get("/api/state").json()
        assert before["cloud_asr_available"] is True
        assert not client.app.state.machine.router.remote_enabled
        result = client.post("/api/voice/transcribe", files=files).json()
        assert client.get("/api/state").json()["esp32"]["vol"] == before["esp32"]["vol"] - 10
    assert result["status"] == "ok" and result["text"] == "把邓紫棋的泡沫声音调轻一点"
    assert result["route"]["action"] == "VOLUME_DOWN" and calls == [LOCAL + "audio/transcriptions"]


def test_local_transcription_deadline_is_configurable_and_only_applies_locally(voice_app):
    client_for, files = voice_app
    hosts = []

    async def provider(request):
        hosts.append(request.url.host)
        if request.url.host == "local-asr.invalid":
            assert request.extensions["timeout"]["read"] == 0.05
            await asyncio.sleep(1)
            pytest.fail("the local deadline did not expire")
        assert request.extensions["timeout"]["read"] == 8
        return httpx.Response(200, json={"text": ""})

    with client_for(provider, fallbacks="whisper-1", LOCAL_ASR_TIMEOUT_S=0.05) as client:
        result = client.post("/api/voice/transcribe", files=files).json()
    assert result["status"] == "no_speech"
    assert hosts == ["local-asr.invalid", "cloud.invalid"]


def test_unreachable_local_without_key_skips_cloud(voice_app):
    client_for, files = voice_app

    def provider(request):
        assert request.url.host == "local-asr.invalid"
        raise httpx.ConnectError("connection refused", request=request)

    with client_for(provider, key=" ", fallbacks="qwen3-omni-flash,whisper-1") as client:
        result = client.post("/api/voice/transcribe", files=files).json()
    assert result == {"status": "browser_fallback", "reason": "asr_unavailable", "text": "", "route": None}


def test_local_hallucination_stops_fallback_and_routing(voice_app):
    client_for, files = voice_app

    def provider(request):
        assert request.url.host == "local-asr.invalid"
        return httpx.Response(200, json={"text": "謝謝大家的觀看"})

    with client_for(provider, fallbacks="qwen3-omni-flash") as client:
        result = client.post("/api/voice/transcribe", files=files).json()
    assert result == {"status": "no_speech", "reason": "empty_transcript", "text": "", "route": None}


@pytest.mark.parametrize("fallbacks", ["", "whisper-1"])
def test_missing_local_base_skips_only_local_node(voice_app, fallbacks):
    client_for, files = voice_app
    calls = []

    def provider(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"text": ""})

    with client_for(provider, local_base=" ", fallbacks=fallbacks) as client:
        result = client.post("/api/voice/transcribe", files=files).json()
    assert result["reason"] == ("empty_transcript" if fallbacks else "asr_unavailable")
    assert calls == ([CLOUD + "/audio/transcriptions"] if fallbacks else [])
