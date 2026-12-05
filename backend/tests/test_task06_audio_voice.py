import base64
import io
import json
import shutil
import wave
from unittest.mock import AsyncMock

import httpx
import pyncm
import pytest
from fastapi.testclient import TestClient

from backend import schemas as s
from backend.app import create_app
from backend.brain.llm_router import local_route
from backend.config import ROOT, Settings
from backend.netease.client import _session
from backend.voice.text import normalize_utterance


@pytest.fixture
def wav():
    data = io.BytesIO()
    with wave.open(data, "wb") as clip:
        clip.setparams((1, 2, 16000, 0, "NONE", "PCM"))
        clip.writeframes(b"\x20\x00" * 320)
    return data.getvalue()


@pytest.fixture
def make_app(tmp_path, wav):
    library = tmp_path / "library"
    library.mkdir()
    shutil.copyfile(ROOT / "audio_library" / "manifest.json", library / "manifest.json")
    for profile, title in [("upbeat_pop", "晴天"), ("acoustic_jazz", "夜曲"), ("piano_calm", "钢琴")]:
        (library / profile).mkdir()
        (library / profile / f"{title}.wav").write_bytes(wav)

    def build(provider=None, *, cdn_transport=None, **models):
        settings = Settings(LLM_API_BASE="https://mock.invalid/v1/", LLM_API_KEY="test" if provider else "", **models)
        return create_app(settings, hardware=False, memory_path=tmp_path / "memory.json", library_dir=library,
                          http_transport=httpx.MockTransport(provider) if provider else None, cdn_transport=cdn_transport)
    return build


def completion(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_gemini_transcribes_wav_and_routes_normalized_text_once(make_app, wav):
    stages = []

    def gateway(request):
        assert request.url.path == "/v1/chat/completions" and request.headers["Authorization"] == "Bearer test"
        body = json.loads(request.content)
        assert body["model"] == "gemini-2.5-flash"
        content = body["messages"][-1]["content"]
        if isinstance(content, list):
            stages.append("asr")
            assert request.extensions["timeout"]["read"] == 8
            prompt, audio = content
            assert prompt["type"] == "text" and all(t in prompt["text"] for t in ("简体中文", "邓紫棋", "NONE"))
            assert audio == {"type": "image_url", "image_url": {"url": "data:audio/wav;base64," + base64.b64encode(wav).decode()}}
            return completion("現在臨時放手晴天")
        stages.append("route")
        assert body["response_format"] == {"type": "json_object"} and content == "现在临时放首晴天"
        return completion('{"intent":"ONE_SHOT_PLAY","profile":"upbeat_pop","track":"晴天"}')

    with TestClient(make_app(gateway)) as client:
        result = client.post("/api/voice/transcribe", files={"file": ("speech.wav", wav, "audio/wav")}).json()
        assert result["status"] == "ok" and result["text"] == "现在临时放首晴天"
        assert result["route"]["intent"] == "ONE_SHOT_PLAY" and stages == ["asr", "route"]
        snapshot = client.get("/api/state").json()
        assert snapshot["playing"] and snapshot["current_track"]["title"] == "晴天" and snapshot["playback_revision"] == 1


@pytest.mark.parametrize("reply", ["NONE", " “Ｎｏｎｅ。” ", "...？！", "  ", "", None])
def test_silence_is_never_routed(make_app, wav, monkeypatch, reply):
    with TestClient(make_app(lambda request: completion(reply))) as client:
        route = AsyncMock(side_effect=AssertionError("空语音不能路由"))
        monkeypatch.setattr(client.app.state.machine, "route_utterance", route)
        result = client.post("/api/voice/transcribe", files={"file": ("speech.wav", wav, "audio/wav")}).json()
        assert result == {"status": "no_speech", "reason": "empty_transcript", "text": "", "route": None}
        route.assert_not_awaited()


def test_empty_audio_skips_both_remote_calls(make_app):
    with TestClient(make_app(lambda request: pytest.fail("空文件不能调用网关"))) as client:
        result = client.post("/api/voice/transcribe", files={"file": ("speech.wav", b"", "audio/wav")}).json()
        assert result["status"] == "no_speech" and result["route"] is None


@pytest.mark.parametrize(("model", "filename", "declared", "mime"), [
    ("gemini-2.5-flash", "speech.bin", "audio/x-wav", "audio/wav"),
    ("qwen-omni", "speech.bin", "audio/webm;codecs=opus", "audio/webm"),
    ("other-audio", "speech.MP3", "application/octet-stream", "audio/mpeg"),
    ("gemini-2.5-flash", "speech.ogg", "audio/ogg", "audio/ogg"),
    ("gemini-2.5-flash", "speech.m4a", "application/octet-stream", "audio/mp4"),
])
def test_chat_audio_mime(make_app, model, filename, declared, mime):
    def gateway(request):
        assert request.url.path == "/v1/chat/completions"
        parts = json.loads(request.content)["messages"][0]["content"]
        assert parts[1]["image_url"]["url"] == f"data:{mime};base64,AQID"
        return completion("NONE")

    with TestClient(make_app(gateway, ASR_MODEL=model)) as client:
        assert client.post("/api/voice/transcribe", files={"file": (filename, b"\1\2\3", declared)}).json()["status"] == "no_speech"


@pytest.mark.parametrize("model", ["whisper-1", "whisper-audio", "gpt-4o-transcribe", "test-asr"])
def test_legacy_asr_keeps_multipart_and_chinese_hints(make_app, model, wav):
    calls = []

    def gateway(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/audio/transcriptions"):
            assert request.extensions["timeout"]["read"] == 6
            for field, value in [("language", "zh"), ("model", model)]:
                assert f'name="{field}"\r\n\r\n{value}\r\n'.encode() in request.content
            assert b'name="prompt"' in request.content and "邓紫棋".encode() in request.content
            assert wav in request.content
            return httpx.Response(200, json={"text": "以後看書給我放凳子騎"})
        assert json.loads(request.content)["messages"][-1]["content"] == "以后看书给我放邓紫棋"
        raise httpx.ReadTimeout("test local fallback", request=request)

    with TestClient(make_app(gateway, ASR_MODEL=model)) as client:
        result = client.post("/api/voice/transcribe", files={"file": ("speech.wav", wav, "audio/wav")}).json()
        assert result["status"] == "ok" and result["text"] == "以后看书给我放邓紫棋"
        assert result["route"]["intent"] == "LONG_TERM_PREF" and result["route"]["profile"] == "rock_band"
        assert calls == ["/v1/audio/transcriptions", "/v1/chat/completions"]


@pytest.mark.parametrize(("raw", "normalized", "intent", "field", "value"), [
    ("現在臨時放手晴天", "现在临时放首晴天", "ONE_SHOT_PLAY", "track", "晴天"),
    ("现在临时放手情天。", "现在临时放首晴天。", "ONE_SHOT_PLAY", "track", "晴天"),
    ("現 在 臨 時 放 手 《 晴 天 》 。", "现在临时放首《晴天》。", "ONE_SHOT_PLAY", "track", "晴天"),
    ("放 首 The Sound of Silence", "放首 The Sound of Silence", "ONE_SHOT_PLAY", "track", "The Sound of Silence"),
    ("以後看書給我放凳子騎", "以后看书给我放邓紫棋", "LONG_TERM_PREF", "context_activity", "STUDY"),
    ("放首周傑倫的稻香", "放首周杰伦的稻香", "ONE_SHOT_PLAY", "track", "周杰伦的稻香"),
    ("純器樂", "纯器乐", "TUNE_DIMENSION", "dimension", "VOCAL_OFF"),
    ("關掉專注計時", "关闭专注计时", "FOCUS_TIMER", "action", "CANCEL"),
    ("調低音量", "调低音量", "PLAYBACK_CONTROL", "action", "VOLUME_DOWN"),
    ("換回剛才的歌", "换回刚才的歌", "HISTORY_RECALL", "context_activity", None),
    ("放手《放手》", "放首《放手》", "ONE_SHOT_PLAY", "track", "放手"),
    ("放手光年之外", "放首光年之外", "ONE_SHOT_PLAY", "track", "光年之外"),
    ("給我放手音樂", "给我放首音乐", "PLAYBACK_CONTROL", "action", "RESUME"),
])
def test_command_normalization_in_local_fallback(raw, normalized, intent, field, value):
    assert normalize_utterance(raw) == normalized
    decision = local_route(raw)
    assert decision.intent == intent and getattr(decision, field) == value


@pytest.mark.parametrize("name", ["鄧紫棋", "邓子棋", "凳子騎", "凳子起"])
def test_artist_aliases(name):
    assert local_route("以後看書給我放" + name).profile == "rock_band"


@pytest.mark.parametrize("trigger", ["play", "touch", "skip", "player_event", "voice"])
def test_wake_from_empty_is_audible_and_preserves_synapses(make_app, trigger, wav):
    def gateway(request):
        content = json.loads(request.content)["messages"][-1]["content"]
        return completion("播放" if isinstance(content, list) else '{"intent":"PLAYBACK_CONTROL","action":"RESUME"}')

    with TestClient(make_app(gateway)) as client:
        machine = client.app.state.machine
        call = client.portal.call
        call(lambda: machine.memory.override(s.Activity.STUDY, s.LightLevel.DARK, "acoustic_jazz", clear_working=True))
        call(machine.sync_memory)
        call(machine.inject, s.MockPayload(activity="EMPTY", light_level="DARK"))
        before = client.get("/api/state").json()
        assert before["current_profile"] == "SILENCE" and not before["playing"]
        if trigger == "voice":
            response = client.post("/api/voice/transcribe", files={"file": ("speech.wav", wav, "audio/wav")}).json()
            assert response["route"]["action"] == "RESUME"
        elif trigger == "player_event":
            call(machine.handle, s.TrackEvent(payload=s.TrackEventPayload(event="TRACK_SKIPPED_EARLY", elapsed_s=0)))
        elif trigger == "touch":
            call(machine.tap, "single_tap")
        elif trigger == "skip":
            call(machine.skip)
        else:
            call(machine.play, True)
        state = client.get("/api/state").json()
        assert state["activity"] == "EMPTY" and state["playing"] and state["current_profile"] == "acoustic_jazz"
        assert client.get(state["current_track"]["url"]).content == wav
        assert state["synapses"] == before["synapses"] and state["playback_revision"] == before["playback_revision"] + 1
        call(machine.next, 0.05)
        after = client.get("/api/state").json()
        assert after["current_profile"] == "SILENCE" and not after["playing"] and after["synapses"] == before["synapses"]
        assert json.loads(machine.memory.path.read_bytes())["synapses"] == before["synapses"]


def test_explicit_dark_silence_can_wake_to_piano(make_app):
    with TestClient(make_app()) as client:
        machine = client.app.state.machine
        client.portal.call(machine.utterance, "以后晚上看书保持安静")
        client.portal.call(machine.play, True)
        client.portal.call(machine.inject, s.MockPayload(light_level="DARK"))
        before = client.get("/api/state").json()
        assert not before["playing"] and before["current_profile"] == "SILENCE"
        client.portal.call(machine.utterance, "开始专注计时")
        assert machine.state.focus_remaining_s and not machine.state.playing
        client.portal.call(machine.skip)
        state = client.get("/api/state").json()
        assert state["playing"] and state["current_profile"] == "piano_calm" and state["current_track"]["title"] == "钢琴"
        assert state["preferred_profile"] == "SILENCE" and state["synapses"] == before["synapses"]


def test_explicit_wake_prefers_current_scene_to_study_fallback(make_app):
    with TestClient(make_app(DEFAULT_TRANSITION_MODE="PROD_MODE")) as client:
        machine = client.app.state.machine
        client.portal.call(machine.confirm, s.Activity.EMPTY)
        client.portal.call(lambda: machine.confirm(s.Activity.GAMING, from_camera=True))
        assert machine.state.current_profile == "SILENCE" and machine.state.next_track_profile == "epic_battle"
        before = client.get("/api/state").json()["synapses"]
        client.portal.call(machine.play, True)
        state = client.get("/api/state").json()
        assert state["playing"] and state["current_profile"] == "epic_battle"
        assert not state["working_memory"]["active"] and state["synapses"] == before


def test_netease_sessions_and_stream_bypass_environment_proxy(make_app, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    with _session() as fresh, _session(pyncm.DumpSessionAsString(fresh)) as restored:
        assert fresh.trust_env is False and restored.trust_env is False

    def cdn(request):
        assert request.extensions["timeout"] == {"connect": 5.0, "read": 60.0, "write": 15.0, "pool": 10.0}
        return httpx.Response(206, content=b"range")

    with TestClient(make_app(cdn_transport=httpx.MockTransport(cdn))) as client:
        upstream = client.app.state.netease_cdn
        assert upstream.trust_env is False
        assert client.portal.call(upstream.get, "https://cdn.invalid/track").content == b"range"
