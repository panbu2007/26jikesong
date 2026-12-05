import asyncio
import base64
import json
import shutil
import time
from contextlib import contextmanager
from threading import Event
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import httpx
import pyncm
import pytest
from fastapi.testclient import TestClient
from pyncm.apis import cloudsearch, login, playlist, track

from backend.app import create_app
from backend.brain.llm_router import LlmRouter, local_route
from backend.config import ROOT, Settings
from backend.netease.client import NeteaseClient


def song(i, artist, name):
    return {"id": i, "ar": [{"name": artist}], "name": name}


class Provider:
    def __init__(self, monkeypatch):
        self.queries = {
            "久石让 Summer": [song(1, "久石让", "Summer")],
            "TheFatRat Unity": [song(2, "TheFatRat", "Unity")],
            "窗外雨声 白噪音": [song(3, "自然", "中雨")],
            "篝火 柴火 白噪音": [song(4, "自然", "壁炉")],
            "陶喆": [song(10 + i, "陶喆", title) for i, title in enumerate(
                ["普通朋友", "爱很简单", "飞机场的十点半", "流沙", "小镇姑娘"])],
            "加州旅馆": [song(20, "Eagles", "Hotel California")],
        }
        self.quality = {}  # (id, bitrate) -> full, trial, dead
        self.audio_calls, self.searches, self.cookies = [], [], []
        self.polled = []
        self.codes = iter([801, 802, 803])
        self.guest_calls = 0
        self.users = {"qr-cookie": "扫码听众", "env-cookie": "环境账户"}
        monkeypatch.setattr(login, "LoginViaAnonymousAccount", self.guest)
        monkeypatch.setattr(login, "GetCurrentLoginStatus", self.account)
        monkeypatch.setattr(login, "LoginQrcodeUnikey", lambda dtype: {"code": 200, "unikey": f"key-{dtype}"})
        monkeypatch.setattr(login, "LoginQrcodeCheck", self.poll)
        monkeypatch.setattr(cloudsearch, "GetSearchResult", self.search)
        monkeypatch.setattr(track, "GetTrackAudio", self.audio)
        monkeypatch.setattr(playlist, "GetPlaylistInfo", lambda i, limit: {"code": 200, "playlist": {
            "tracks": [song(88, "自选", f"歌单 {i}")]}})

    def guest(self):
        self.guest_calls += 1
        return {"success": True}

    def account(self):
        cookie = pyncm.GetCurrentSession().cookies.get("MUSIC_U")
        self.cookies.append(cookie)
        profile = {"nickname": self.users[cookie], "vipType": 11, "userId": 123} if cookie in self.users else None
        return {"code": 200, "profile": profile, "account": {"id": 123} if profile else None}

    def poll(self, key):
        self.polled.append(key)
        code = next(self.codes)
        if code == 803:
            pyncm.GetCurrentSession().cookies.set("MUSIC_U", "qr-cookie", domain=".music.163.com")
        return {"code": code}

    def search(self, query, limit):
        self.searches.append(query)
        return {"code": 200, "result": {"songs": self.queries.get(query, [])[:limit]}}

    def audio(self, ids, bitrate):
        self.audio_calls.append((ids, bitrate, pyncm.GetCurrentSession().cookies.get("MUSIC_U")))
        rows = []
        for i in reversed(ids):  # NetEase does not guarantee request order.
            kind = self.quality.get((i, bitrate), "full")
            rows.append({"id": i, "url": None if kind == "dead" else
                         f"https://m1.music.126.net/{i}.mp3?signature={len(self.audio_calls)}",
                         "type": "mp3", "freeTrialInfo": {} if kind == "trial" else None})
        return {"code": 200, "data": rows}


@pytest.fixture
def provider(monkeypatch):
    return Provider(monkeypatch)


@pytest.fixture
def console(tmp_path, provider):
    library = tmp_path / "audio"
    library.mkdir()
    shutil.copyfile(ROOT / "audio_library/manifest.json", library / "manifest.json")

    @contextmanager
    def open_app(settings=None, transport=None, *, warmed=True):
        settings = settings or Settings()
        music = NeteaseClient(settings, tmp_path)
        app = create_app(settings, library_dir=library, memory_path=tmp_path / "memory.json", hardware=False,
                         netease_client=music, cdn_transport=transport)
        with TestClient(app) as client:
            if warmed:
                wait_for_sync(client)
            yield client, music
    return open_app


def wait_for_sync(client):
    async def wait():
        await asyncio.wait_for(client.app.state.netease.sync_task, timeout=4)
    client.portal.call(wait)


def send(ws, kind, **payload):
    ws.send_json({"type": kind, "payload": payload})


def until(ws, kind, predicate):
    for _ in range(100):
        message = ws.receive_json()
        if message["type"] == kind and predicate(message["payload"]):
            return message["payload"]
    pytest.fail(f"未收到 {kind}")


def test_cold_start_reads_only_local_cache_and_survives_offline(console, tmp_path, monkeypatch):
    started, release = Event(), Event()

    def offline():
        started.set()
        release.wait(5)
        raise ConnectionError("offline")

    monkeypatch.setattr(login, "LoginViaAnonymousAccount", offline)
    cached = {"piano_calm": [{"title": "已缓存", "url": "/api/netease/stream/7"}]}
    path = tmp_path / "netease_cache.json"
    path.write_text(json.dumps(cached), encoding="utf-8")
    try:
        before = time.monotonic()
        with console(warmed=False) as (client, _):
            assert client.get("/api/state").json()["current_track"]["title"] == "已缓存"
            assert time.monotonic() - before < 1
            assert started.wait(1)
            assert client.get("/api/netease/status").json()["syncing"]
            release.set()
            wait_for_sync(client)
            assert client.get("/api/netease/status").json()["mode"] == "offline"
            assert client.get("/api/netease/stream/7").status_code == 503
            assert json.loads(path.read_bytes()) == cached
    finally:
        release.set()


def test_quality_fallback_preserves_search_order_and_excludes_trials_and_dead(console, provider):
    provider.queries["候选"] = [song(i, "歌手", str(i)) for i in (51, 52, 53, 54)]
    for rate in (320000, 128000):
        provider.quality[51, rate] = "dead"
        provider.quality[52, rate] = "trial"
    provider.quality[53, 320000] = "trial"
    with console() as (client, music):
        provider.audio_calls.clear()
        hits = client.portal.call(music.search, "候选")
        assert [t.title for t in hits] == ["歌手 - 53", "歌手 - 54"]
        assert not any(t.preview for t in hits)
        assert [(ids, br) for ids, br, _ in provider.audio_calls] == [
            ([51, 52, 53, 54], 320000), ([51, 52, 53], 128000)]
        provider.queries["候选"] = provider.queries["候选"][:2]
        trial, = client.portal.call(music.search, "候选")
        assert trial.preview and trial.url.endswith("/52")
        assert client.get("/api/netease/stream/51").status_code == 404
        assert client.get("/api/netease/stream/0").status_code == 422


class AudioBytes(httpx.AsyncByteStream):
    def __init__(self):
        self.closed = False

    async def __aiter__(self):
        yield b"ID"
        yield b"3"

    async def aclose(self):
        self.closed = True


def test_same_origin_stream_range_head_redirect_and_fresh_signature(console, provider):
    upstream, bodies = [], []

    def cdn(request):
        upstream.append(request)
        assert "browser=private" not in request.headers.get("cookie", "") and "authorization" not in request.headers
        if request.url.host == "m1.music.126.net":
            return httpx.Response(302, headers={"Location": "https://m2.music.126.net/song"})
        if request.headers.get("Range") == "bytes=900-":
            return httpx.Response(416, headers={"Content-Range": "bytes */800"})
        body = AudioBytes()
        bodies.append(body)
        return httpx.Response(206, stream=body, headers={"Content-Type": "audio/mpeg", "Content-Length": "3",
            "Content-Range": "bytes 0-2/800", "Accept-Ranges": "bytes", "Set-Cookie": "cdn=private"})

    with console(transport=httpx.MockTransport(cdn)) as (client, music):
        key = music.catalog["piano_calm"][0].url
        signatures = []
        for method in ("GET", "HEAD"):
            result = client.request(method, key, headers={"Range": "bytes=0-2", "Authorization": "private",
                                                         "Cookie": "browser=private"})
            assert result.status_code == 206 and not result.history
            assert result.content == (b"ID3" if method == "GET" else b"")
            assert [result.headers[h] for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")
                    ] == ["audio/mpeg", "3", "bytes 0-2/800", "bytes"]
            assert "location" not in result.headers and "set-cookie" not in result.headers
            assert all(r.method == method and r.headers["Range"] == "bytes=0-2" for r in upstream[-2:])
            signatures.append(upstream[-2].url.params["signature"])
            assert bodies[-1].closed
        assert signatures[0] != signatures[1]
        bad = client.get(key, headers={"Range": "bytes=900-"})
        assert bad.status_code == 416 and bad.headers["Content-Range"] == "bytes */800"


def test_cdn_failure_does_not_return_error_page_as_audio(console):
    with console(transport=httpx.MockTransport(lambda request: httpx.Response(200, text="invalid audio"))) as (client, _):
        assert client.get("/api/netease/stream/1").status_code == 502


def test_cdn_403_resolves_a_new_lower_quality_stream(console, provider):
    def cdn(request):
        if provider.audio_calls[-1][1] == 320000:
            return httpx.Response(403)
        return httpx.Response(200, content=b"ID3-audio", headers={"content-type": "application/octet-stream"})

    with console(transport=httpx.MockTransport(cdn)) as (client, _):
        result = client.get("/api/netease/stream/1")
        assert result.status_code == 200 and result.headers["content-type"] == "audio/mpeg"
        assert result.content == b"ID3-audio"
        assert [c[1] for c in provider.audio_calls[-2:]] == [320000, 128000]


def test_recommendations_drop_unrelated_promoted_songs_and_group_trials(console, provider):
    provider.queries["窗外雨声 白噪音"].insert(0, song(888, "流行歌手", "工作流"))
    provider.queries["押尾光太郎 黄昏"] = [song(80, "其他歌手", "黄昏"), song(81, "押尾コータロー", "黄昏")]
    provider.queries["Bill Evans Waltz for Debby"] = [song(82, "Bill Evans", "Waltz for Debby")]
    for br in (320000, 128000):
        provider.quality[81, br] = "trial"
    with console() as (_, music):
        assert [t.url for t in music.catalog["rain"]] == ["/api/netease/stream/3"]
        assert [t.url for t in music.catalog["acoustic_jazz"]] == ["/api/netease/stream/82"]


def test_qr_lifecycle_restore_cookie_priority_and_logout(console, provider, tmp_path):
    session_file = tmp_path / "netease_session.json"
    with console() as (client, _):
        assert client.get("/api/netease/status").json()["mode"] == "anonymous"
        data = client.post("/api/netease/login/qr/start").json()
        qr_url = urlsplit(data["url"])
        assert (qr_url.scheme, qr_url.netloc, qr_url.path) == ("https", "music.163.com", "/login")
        assert parse_qs(qr_url.query)["codekey"] == [data["unikey"]]
        assert ElementTree.fromstring(base64.b64decode(data["qr_data_url"].split(",")[1])).tag.endswith("svg")
        poll = "/api/netease/login/qr/poll"
        assert client.get(poll, params={"unikey": "foreign-key"}).json()["code"] == 800 and not provider.polled
        for code in (801, 802, 803, 803):
            result = client.get(poll, params={"unikey": data["unikey"]}).json()
            assert result["code"] == code and session_file.exists() == (code == 803)
        assert result["nickname"] == "扫码听众" and result["vip"] and result["mode"] == "vip_or_user"
        assert len(provider.polled) == 3 and "qr-cookie" not in json.dumps(result)
        saved = json.loads(session_file.read_bytes())["session"]
        assert pyncm.LoadSessionFromString(saved).cookies.get("MUSIC_U") == "qr-cookie"
        wait_for_sync(client)
        assert any(cookie == "qr-cookie" and br == 320000 for _, br, cookie in provider.audio_calls)
    with console() as (client, _):
        assert client.get("/api/netease/status").json()["nickname"] == "扫码听众"
    with console(Settings(NETEASE_MUSIC_U="env-cookie")) as (client, _):
        assert client.get("/api/netease/status").json()["nickname"] == "环境账户"
        assert client.post("/api/netease/logout").json()["mode"] == "anonymous"
        assert not session_file.exists()
        wait_for_sync(client)
        assert client.get("/api/netease/status").json()["nickname"] is None
        assert provider.audio_calls[-1][-1] is None


def test_local_first_ambient_playlist_override_and_async_rescan(console, provider, tmp_path):
    for group, file in (("piano_calm", "本地钢琴.mp3"), ("ambient", "rain.ogg")):
        folder = tmp_path / "audio" / group
        folder.mkdir()
        (folder / file).touch()
    settings = Settings(netease_playlists={"folk_acoustic": 1234})
    with console(settings) as (client, _):
        data = client.get("/api/library").json()
        profiles = {p["id"]: p["tracks"] for p in data["profiles"]}
        assert [t["title"] for t in profiles["piano_calm"]] == ["本地钢琴", "久石让 - Summer"]
        assert profiles["folk_acoustic"][0]["title"] == "自选 - 歌单 1234"
        rain = next(a["tracks"] for a in data["ambient"] if a["id"] == "rain")
        assert [t["url"] for t in rain] == ["/audio/ambient/rain.ogg", "/api/netease/stream/3"]
        assert "signature" not in (tmp_path / "netease_cache.json").read_text(encoding="utf-8")
        provider.queries["久石让 Summer"] = [song(9, "久石让", "新版 Summer")]
        before = client.get("/api/state").json()["library_revision"]
        with client.websocket_connect("/ws") as ws:
            assert client.post("/api/library/rescan").status_code == 200
            wait_for_sync(client)
            until(ws, "STATE_SNAPSHOT", lambda p: p["library_revision"] >= before + 2)
        assert client.get("/api/library").json()["profiles"][0]["tracks"][1]["url"].endswith("/9")


@pytest.mark.parametrize(("text", "query"), [
    ("以后看书给我放陶喆", "陶喆"), ("看书时放王菲的歌", "王菲"), ("每次看书听毛不易", "毛不易"),
    ("以后看书听 Dream Pop", "Dream Pop"),
])
def test_open_local_routes(text, query):
    decision = local_route(text)
    assert (decision.intent, decision.context_activity, decision.custom_query) == ("LONG_TERM_PREF", "STUDY", query)


@pytest.mark.parametrize(("text", "query"), [
    ("现在放首陶喆的普通朋友", "陶喆的普通朋友"), ("来首陈奕迅的十年", "陈奕迅的十年"),
    ("来首《安静》", "安静"), ("来首安静", "安静"), ("放首听见下雨的声音", "听见下雨的声音"),
    ("点播 Hotel California", "Hotel California"), ("play Work", "Work"),
])
def test_open_song_uses_whole_search_term(text, query):
    decision = local_route(text)
    assert decision.intent == "ONE_SHOT_PLAY" and decision.track == query


def test_open_remote_route_accepts_custom_query_without_fixed_profile():
    def remote(request):
        data = json.loads(request.content)
        assert "custom_query" in data["messages"][0]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({
            "intent": "LONG_TERM_PREF", "custom_query": "王菲", "context_activity": "STUDY"})}}]})
    router = LlmRouter(Settings(LLM_API_KEY="fake"), httpx.MockTransport(remote))
    decision = asyncio.run(router.route("读书时我偏爱她唱的歌"))
    assert decision.custom_query == "王菲" and decision.profile == "upbeat_pop"


def test_demo_artist_pool_plays_rock_and_follows_dark_modulation(console, provider):
    provider.queries["邓紫棋"] = [song(90, "G.E.M.鄧紫棋", "光年之外")]
    provider.queries["赵雷 成都"] = [song(91, "趙雷", "成都")]
    with console() as (client, _), client.websocket_connect("/ws") as ws:
        send(ws, "USER_UTTERANCE_TEXT", text="看书听纯音乐太困了，以后看书给我放邓紫棋")
        bright = until(ws, "STATE_SNAPSHOT", lambda p: p["current_profile"] == "rock_band")
        assert bright["playing"] and bright["current_track"]["url"].endswith("/90")
        send(ws, "MOCK_INJECT", light_level="DARK")
        dark = until(ws, "STATE_SNAPSHOT", lambda p: p["light_level"] == "DARK")
        assert dark["current_profile"] == "folk_acoustic" and dark["current_track"]["url"].endswith("/91")
        send(ws, "MOCK_INJECT", light_level="BRIGHT")
        restored = until(ws, "STATE_SNAPSHOT", lambda p: p["light_level"] == "BRIGHT")
        assert restored["current_track"] == bright["current_track"]


def test_open_artist_scene_loop_restart_and_factory_reset(console, provider):
    with console() as (client, _), client.websocket_connect("/ws") as ws:
        send(ws, "USER_UTTERANCE_TEXT", text="以后看书给我放陶喆")
        fade = until(ws, "AUDIO_COMMAND", lambda p: p["command"] == "CROSSFADE_TO")
        assert fade["track"]["url"] == "/api/netease/stream/10" and fade["duration_s"] == 1.5
        trained = until(ws, "STATE_SNAPSHOT", lambda p: p["playing"] and p["current_profile"] == "rnb_soul")
        edge, = [e for e in trained["synapses"] if e.get("custom_query") == "陶喆"]
        assert len(edge["custom_tracks"]) == 5 and not trained["working_memory"]["active"]
        send(ws, "MOCK_INJECT", activity="GAMING")
        gaming = until(ws, "STATE_SNAPSHOT", lambda p: p["activity"] == "GAMING")
        assert gaming["current_profile"] == "epic_battle" and gaming["oled_state"]["title"] == "TheFatRat - Unity"
        send(ws, "MOCK_INJECT", activity="STUDY")
        returned = until(ws, "STATE_SNAPSHOT", lambda p: p["activity"] == "STUDY")
        assert returned["playing"] and returned["oled_state"]["title"] == "陶喆 - 普通朋友"
        send(ws, "TRACK_EVENT", event="TRACK_FINISHED", playback_revision=returned["playback_revision"])
        until(ws, "STATE_SNAPSHOT", lambda p: p["oled_state"]["title"] == "陶喆 - 爱很简单")
        assert provider.searches.count("陶喆") == 1
    with console() as (client, _), client.websocket_connect("/ws") as ws:
        fresh = ws.receive_json()["payload"]
        assert fresh["oled_state"]["title"] == "陶喆 - 普通朋友"
        send(ws, "RESET_PRIORS")
        reset = until(ws, "STATE_SNAPSHOT", lambda p: p["current_profile"] == "piano_calm")
        assert reset["oled_state"]["title"] == "久石让 - Summer"
        assert not any(e.get("custom_query") or e.get("custom_tracks") for e in reset["synapses"])


def test_one_shot_search_local_priority_and_expiration(console, tmp_path, provider):
    folder = tmp_path / "audio/upbeat_pop"
    folder.mkdir()
    (folder / "陈奕迅 - 十年.mp3").touch()
    with console() as (client, _), client.websocket_connect("/ws") as ws:
        before = ws.receive_json()["payload"]["synapses"]
        send(ws, "USER_UTTERANCE_TEXT", text="来首加州旅馆")
        state = until(ws, "STATE_SNAPSHOT", lambda p: p["working_memory"]["active"])
        assert state["current_track"]["url"] == "/api/netease/stream/20"
        assert state["oled_state"]["title"] == "Eagles - Hotel California" and before == state["synapses"]
        send(ws, "TRACK_EVENT", event="TRACK_FINISHED", playback_revision=state["playback_revision"])
        until(ws, "STATE_SNAPSHOT", lambda p: not p["working_memory"]["active"])
        searches = list(provider.searches)
        send(ws, "USER_UTTERANCE_TEXT", text="放首陈奕迅的十年")
        state = until(ws, "STATE_SNAPSHOT", lambda p: p["working_memory"]["active"])
        assert state["current_track"]["url"].startswith("/audio/") and provider.searches == searches


def test_two_scene_pools_share_profile_without_leaking_and_resync_with_entitlements(console, provider):
    provider.queries["方大同"] = [song(60, "方大同", "爱爱爱")]
    with console() as (client, _), client.websocket_connect("/ws") as ws:
        send(ws, "USER_UTTERANCE_TEXT", text="以后看书给我放陶喆")
        until(ws, "STATE_SNAPSHOT", lambda p: p["oled_state"]["title"] == "陶喆 - 普通朋友")
        send(ws, "USER_UTTERANCE_TEXT", text="以后打游戏听方大同")
        trained = until(ws, "STATE_SNAPSHOT", lambda p: any(e.get("custom_query") == "方大同" for e in p["synapses"]))
        assert {e["to"] for e in trained["synapses"] if e.get("custom_query")} == {"rnb_soul"}
        assert trained["oled_state"]["title"] == "陶喆 - 普通朋友"
        send(ws, "MOCK_INJECT", activity="GAMING")
        until(ws, "STATE_SNAPSHOT", lambda p: p["oled_state"]["title"] == "方大同 - 爱爱爱")
        provider.queries["方大同"] = [song(61, "方大同", "三人游")]
        assert client.post("/api/netease/sync").status_code == 202
        wait_for_sync(client)
        state = client.get("/api/state").json()
        assert state["current_track"]["url"].endswith("/61") and state["playing"]
        send(ws, "MOCK_INJECT", activity="STUDY")
        until(ws, "STATE_SNAPSHOT", lambda p: p["oled_state"]["title"] == "陶喆 - 普通朋友")


def test_empty_custom_result_preserves_existing_preference(console):
    with console() as (client, _), client.websocket_connect("/ws") as ws:
        before = ws.receive_json()["payload"]["synapses"]
        send(ws, "USER_UTTERANCE_TEXT", text="以后看书放查无此人")
        state = until(ws, "STATE_SNAPSHOT", lambda p: p["oled_state"]["toast"] == "暂未找到可播曲目")
        assert state["synapses"] == before and state["current_profile"] == "piano_calm"


def test_playlist_id_from_env_file(tmp_path):
    env = tmp_path / ".env"
    env.write_text("NETEASE_PLAYLIST_RAIN=123\nNETEASE_PLAYLIST_PIANO_CALM=456\nNETEASE_PLAYLIST_CAMPFIRE=\n")
    settings = Settings.load(env)
    assert settings.netease_playlists["rain"] == 123 and settings.netease_playlists["piano_calm"] == 456


def test_reset_while_open_search_is_pending(console, provider, monkeypatch):
    started, release = Event(), Event()
    def blocked(query, limit):
        if query == "陶喆":
            started.set()
            release.wait(4)
        return provider.search(query, limit)
    monkeypatch.setattr(cloudsearch, "GetSearchResult", blocked)
    with console() as (client, _), client.websocket_connect("/ws") as ws:
        send(ws, "USER_UTTERANCE_TEXT", text="以后看书给我放陶喆")
        assert started.wait(2)
        try:
            send(ws, "RESET_PRIORS")
            until(ws, "BRAIN_LOG", lambda p: "出厂先验已恢复" in p["message"])
        finally:
            release.set()
        send(ws, "USER_UTTERANCE_TEXT", text="播放")
        state = until(ws, "STATE_SNAPSHOT", lambda p: p["playing"])
        assert state["current_profile"] == "piano_calm" and len(state["synapses"]) == 5
