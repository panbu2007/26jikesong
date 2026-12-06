import json
import shutil
from copy import deepcopy
from typing import get_args

import pytest

from backend import schemas as s
from backend.brain.llm_router import RouteDecision, local_route
from backend.config import DATA_DIR, ROOT, Settings
from backend.library_scanner import LibraryScanner
from backend.memory.hippocampus import Hippocampus
from backend.netease.catalog import RECOMMENDATIONS, relevant_songs
from backend.netease.client import NeteaseClient


GENRES = [
    ("piano_calm", "古典 · 钢琴", 0.22, False),
    ("acoustic_jazz", "爵士 · 器乐", 0.32, False),
    ("lofi_beats", "Lo-Fi · 轻节拍", 0.48, False),
    ("folk_acoustic", "民谣 · 原声", 0.40, True),
    ("rnb_soul", "R&B · 律动", 0.58, True),
    ("upbeat_pop", "流行", 0.72, True),
    ("hiphop_rap", "说唱 · Hip-Hop", 0.80, True),
    ("rock_band", "摇滚", 0.86, True),
    ("epic_battle", "电子", 0.94, False),
]


def test_manifest_scanner_and_recommendations_share_all_nine_genres(tmp_path):
    root = ROOT / "audio_library"
    ids = [genre[0] for genre in GENRES]
    assert list(get_args(s.ProfileId)) == ids
    shutil.copyfile(root / "manifest.json", tmp_path / "manifest.json")
    manifest = json.loads((tmp_path / "manifest.json").read_bytes())
    assert [(p["id"], p["name"], p["energy"], p["vocal"]) for p in manifest["profiles"]] == GENRES
    assert all("artist" not in p for p in manifest["profiles"])
    for genre in ids:
        assert (root / genre / ".gitkeep").is_file()
        (tmp_path / genre).mkdir()
        (tmp_path / genre / "demo.wav").touch()
    library = LibraryScanner(tmp_path).library
    assert [p.id for p in library.profiles] == ids
    assert [[t.url for t in p.tracks] for p in library.profiles] == [[f"/audio/{g}/demo.wav"] for g in ids]
    assert [a.id for a in library.ambient] == ["rain", "campfire"]
    assert list(RECOMMENDATIONS) == [*ids, "rain", "campfire"]
    assert all(len(RECOMMENDATIONS[g]) == 4 for g in ids)
    assert len({q for queries in RECOMMENDATIONS.values() for q in queries}) == 38


@pytest.mark.parametrize(("text", "genre"), [
    ("switch to classical piano", "piano_calm"), ("play some jazz", "acoustic_jazz"),
    ("put on Lo Fi", "lofi_beats"), ("play folk", "folk_acoustic"), ("listen to soul", "rnb_soul"),
    ("play pop", "upbeat_pop"), ("play hip hop", "hiphop_rap"), ("play rock", "rock_band"),
    ("play EDM", "epic_battle"), ("放點說唱", "hiphop_rap"), ("來首民謠", "folk_acoustic"),
    ("play rock music", "rock_band"), ("换成电子音乐", "epic_battle"),
])
def test_genre_requests_play_the_profile_without_a_song_search(text, genre):
    route = local_route(text)
    assert (route.intent, route.profile, route.track) == ("ONE_SHOT_PLAY", genre, None)


def test_genre_and_artist_preferences_keep_distinct_search_semantics():
    demo = local_route("看书听纯音乐太困了，以后看书给我放邓紫棋")
    assert (demo.intent, demo.context_activity, demo.profile, demo.custom_query) == (
        "LONG_TERM_PREF", "STUDY", "rock_band", "邓紫棋")
    for text in ("以后写代码给我放 R&B", "from now on play R & B while I code"):
        route = local_route(text)
        assert (route.intent, route.context_activity, route.profile, route.custom_query) == (
            "LONG_TERM_PREF", "CODING", "rnb_soul", None)
    for query, genre in [("邓紫棋", "rock_band"), ("陶喆", "rnb_soul")]:
        route = RouteDecision.model_validate({"intent": "LONG_TERM_PREF", "custom_query": query})
        assert (route.profile, route.custom_query) == (genre, query)


@pytest.mark.parametrize(("query", "artist", "title", "genre"), [
    ("林俊杰 江南", "林俊傑", "江南", "upbeat_pop"), ("陶喆 普通朋友", "David Tao", "普通朋友", "rnb_soul"),
    ("孙燕姿 遇见", "孫燕姿", "遇见", "upbeat_pop"), ("李荣浩 模特", "李榮浩", "模特", "rnb_soul"),
    ("陈粒 奇妙能力歌", "陳粒", "奇妙能力歌", "folk_acoustic"), ("赵雷 成都", "趙雷", "成都", "folk_acoustic"),
    ("五月天 倔强", "Mayday", "倔强", "rock_band"), ("GAI周延 华夏", "GAI", "华夏", "hiphop_rap"),
    ("邓紫棋 光年之外", "G.E.M. 鄧紫棋", "光年之外", "rock_band"),
    ("Daniel Caesar Best Part", "Daniel Caesar", "Best Part", "rnb_soul"),
])
def test_recommended_search_ranks_the_named_artist_and_title(query, artist, title, genre):
    original = {"ar": [{"name": artist}], "name": title}
    other_song = {"ar": [{"name": artist}], "name": "另一首歌"}
    cover = {"ar": [{"name": title}], "name": title}
    promoted = {"ar": [{"name": "Daniel"}], "name": title}
    assert relevant_songs(query, [cover, promoted, other_song, original], genre) == [original, other_song]


def test_restart_migrates_synapses_working_memory_and_local_urls_losslessly(tmp_path):
    factory = DATA_DIR / "innate_priors.json"
    path = tmp_path / "hippocampus_state.json"
    old = json.loads(factory.read_bytes())
    old.update(mode="PROD_MODE", study_quiet_ducking=True)
    track = {"title": "gem_acoustic", "url": "/audio/gem_pop_rock/live/gem_acoustic.flac"}
    remote = {"title": "现场试听", "url": "/api/netease/stream/42", "preview": True}
    old["synapses"] += [
        {"from": "STUDY", "light": "ANY", "to": "gem_pop_rock", "weight": 0.91,
         "origin": "explicit_override", "updated_at": "18:00:01", "custom_query": "邓紫棋",
         "custom_tracks": [track, remote]},
        {"from": "STUDY", "light": "DARK", "to": "gem_acoustic", "weight": 0.82,
         "origin": "light_modulated", "updated_at": "18:00:02"},
    ]
    old["working_memory"] = {"active": True, "override_profile": "gem_acoustic", "override_track": "原声",
                             "reason": "指定录音", "expires_after_tracks": 2,
                             "resolved_track": {"title": "原声", "url": "/audio/gem_acoustic/live.wav"}}
    old["reflexes"] = [{"id": "r1", "label": "手势", "pose_vector": [0.25], "action": "NEXT_TRACK",
                        "learned_from_utterance": "下一首"}]
    path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    expected = deepcopy(old)
    rock, folk = expected["synapses"][-2:]
    rock["to"], folk["to"] = "rock_band", "folk_acoustic"
    rock["custom_tracks"][0]["url"] = "/audio/rock_band/live/gem_acoustic.flac"
    expected["working_memory"]["override_profile"] = "folk_acoustic"
    expected["working_memory"]["resolved_track"]["url"] = "/audio/folk_acoustic/live.wav"

    memory = Hippocampus(factory, path, s.TransitionMode.DEMO_MODE)
    assert memory.state == s.MemoryState.model_validate(expected)
    assert memory.preferred_edge(s.Activity.STUDY, s.LightLevel.BRIGHT).to == "rock_band"
    assert memory.preferred_edge(s.Activity.STUDY, s.LightLevel.DARK).to == "folk_acoustic"
    assert s.MemoryState.model_validate_json(path.read_bytes()) == memory.state
    assert Hippocampus(factory, path, s.TransitionMode.DEMO_MODE).state == memory.state


def test_legacy_offline_catalog_and_playlist_overrides(tmp_path):
    cache = tmp_path / "netease_cache.json"
    item = {"title": "已缓存", "url": "/api/netease/stream/1"}
    newer = {"title": "新版", "url": "/api/netease/stream/2"}
    cache.write_text(json.dumps({"rock_band": [newer], "gem_pop_rock": [item, {**newer, "preview": True}],
                                 "gem_acoustic": [], "rain": []}), encoding="utf-8")
    env = tmp_path / ".env"
    env.write_text("NETEASE_PLAYLIST_GEM_POP_ROCK=12\nNETEASE_PLAYLIST_GEM_ACOUSTIC=14\n"
                   "NETEASE_PLAYLIST_ROCK_BAND=16\n", encoding="utf-8")
    settings = Settings.load(env)
    assert settings.netease_playlists["rock_band"] == 16 and settings.netease_playlists["folk_acoustic"] == 14
    music = NeteaseClient(settings, tmp_path)
    assert [t.model_dump() for t in music.catalog["rock_band"]] == [newer, item]
    assert json.loads(cache.read_bytes()) == {"rock_band": [newer, item], "folk_acoustic": [], "rain": []}
