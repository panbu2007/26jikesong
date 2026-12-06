import asyncio
import shutil

import pytest
from pydantic import ValidationError

from backend import schemas as s
from backend.config import DATA_DIR, ROOT, Settings
from backend.core.state_machine import StateMachine
from backend.library_scanner import LibraryScanner
from backend.memory.hippocampus import Hippocampus


TITLE = "乐手 - 同名曲"
REMOTE = s.Track(title=TITLE, url="/api/netease/stream/101", preview=True)
CUSTOM = s.Track(title=TITLE, url="/api/netease/stream/202")


@pytest.fixture
def rig(tmp_path):
    root = tmp_path / "audio"
    root.mkdir()
    shutil.copyfile(ROOT / "audio_library/manifest.json", root / "manifest.json")
    for folder in ("a", "b"):
        directory = root / "rock_band" / folder
        directory.mkdir(parents=True)
        (directory / f"{TITLE}.wav").touch()
    scanner = LibraryScanner(root, {"rock_band": [REMOTE]})
    memory = Hippocampus(DATA_DIR / "innate_priors.json", tmp_path / "memory.json", s.TransitionMode.PROD_MODE)
    memory.override(s.Activity.RELAX, "ANY", "rock_band", clear_working=False,
                    custom_query="检索歌单", tracks=[CUSTOM])
    messages = []
    return StateMachine(Settings(), scanner, memory, messages.append), messages


def dispatch(machine, kind, **payload):
    message = s.client_adapter.validate_python({"type": kind, "payload": payload})
    asyncio.run(machine.handle(message))


@pytest.mark.parametrize("selection", ["second_local", "netease", "custom_pool"])
def test_exact_one_shot_rescan_restore_and_expiration(rig, selection):
    machine, messages = rig
    state = machine.state
    original = state.current_profile
    synapses = [edge.model_copy(deep=True) for edge in state.synapses]
    profile = next(p for p in machine.library.library.profiles if p.id == "rock_band")
    track = {"second_local": profile.tracks[1], "netease": REMOTE, "custom_pool": CUSTOM}[selection]
    assert track.title == profile.tracks[0].title and track.url != profile.tracks[0].url

    dispatch(machine, "PLAY_TRACK", profile=profile.id, track_url=track.url)
    assert machine.play_requested and state.playing and state.next_track_profile is None
    assert state.current_profile == profile.id and state.current_track == track
    working = state.working_memory
    assert working.active and working.expires_after_tracks == 1 and working.resolved_track == track
    assert state.synapses == synapses
    commands = [m.payload for m in messages if isinstance(m, s.AudioCommand)]
    assert [(cmd.command, cmd.profile, cmd.track) for cmd in commands] == [("CROSSFADE_TO", profile.id, track)]
    assert any(isinstance(m, s.BrainLog) and "曲库直点" in m.payload.message for m in messages)

    machine.play(False)
    machine.refresh_library()
    assert state.current_track == track
    persisted = Hippocampus(machine.memory.factory, machine.memory.path, state.mode)
    restarted = StateMachine(Settings(), machine.library, persisted, messages.append)
    assert restarted.state.current_track == track

    machine.play(True)
    revision = state.playback_revision
    dispatch(machine, "TRACK_EVENT", event="TRACK_FINISHED", playback_revision=revision)
    assert state.playing and state.working_memory == s.WorkingMemoryState()
    assert state.current_profile == original and state.synapses == synapses
    dispatch(machine, "TRACK_EVENT", event="TRACK_FINISHED", playback_revision=revision)
    assert state.playback_revision == revision + 1 and machine.memory.state.synapses == synapses


def test_reselecting_the_current_one_shot_reuses_its_playback(rig):
    machine, messages = rig
    selection = {"profile": "rock_band", "track_url": REMOTE.url}
    dispatch(machine, "PLAY_TRACK", **selection)
    revision = machine.state.playback_revision
    dispatch(machine, "PLAY_TRACK", **selection)
    dispatch(machine, "SET_PLAYING", playing=False)
    dispatch(machine, "PLAY_TRACK", **selection)
    assert machine.state.playing and machine.state.playback_revision == revision
    assert [m.payload.command for m in messages if isinstance(m, s.AudioCommand)] == [
        "CROSSFADE_TO", "PAUSE_MUTE", "RESUME"]


def test_expiration_resolves_long_term_pool_after_a_same_profile_queue(rig):
    machine, _ = rig
    dispatch(machine, "PLAY_TRACK", profile="rock_band", track_url=REMOTE.url)
    machine.confirm(s.Activity.RELAX, from_camera=True)
    assert machine.state.next_track == REMOTE
    dispatch(machine, "TRACK_EVENT", event="TRACK_FINISHED", playback_revision=machine.state.playback_revision)
    assert not machine.state.working_memory.active and machine.state.current_track == CUSTOM


def test_shared_url_keeps_the_selected_profiles_metadata(rig):
    machine, _ = rig
    full_track = s.Track(title="乐手 - 完整版", url=REMOTE.url)
    machine.memory.override(s.Activity.CODING, "ANY", "lofi_beats", clear_working=False,
                            custom_query="乐手", tracks=[full_track])
    for profile, expected in (("lofi_beats", full_track), ("rock_band", REMOTE)):
        dispatch(machine, "PLAY_TRACK", profile=profile, track_url=REMOTE.url)
        assert machine.state.current_track == machine.state.working_memory.resolved_track == expected


@pytest.mark.parametrize("url", ["https://example.invalid/song", "/audio/unlisted.wav", "/api/netease/stream/999"])
def test_unknown_url_leaves_current_one_shot_and_memory_intact(rig, url):
    machine, messages = rig
    dispatch(machine, "PLAY_TRACK", profile="rock_band", track_url=REMOTE.url)
    state = machine.state.model_copy(deep=True)
    saved = machine.memory.path.read_bytes()
    messages.clear()
    dispatch(machine, "PLAY_TRACK", profile="upbeat_pop", track_url=url)
    assert machine.state == state and machine.memory.path.read_bytes() == saved
    assert any(isinstance(m, s.BrainLog) and "未收录" in m.payload.message for m in messages)
    assert not any(isinstance(m, s.AudioCommand) for m in messages)


@pytest.mark.parametrize("genre", ["lofi_beats", "rnb_soul", "hiphop_rap"])
def test_default_track_and_offline_synth(rig, genre):
    machine, _ = rig
    dispatch(machine, "PLAY_TRACK", profile="rock_band")
    assert machine.state.current_track == machine.library.next_track("rock_band")
    dispatch(machine, "PLAY_TRACK", profile=genre, track_url=None)
    assert machine.state.playing and machine.state.current_profile == genre
    assert machine.state.current_track is None and machine.state.working_memory.expires_after_tracks == 1


@pytest.mark.parametrize("payload", [{"profile": "SILENCE"}, {"profile": "rain"},
                                     {"profile": "piano_calm", "track_url": "x" * 513}])
def test_direct_play_payload_validation(payload):
    with pytest.raises(ValidationError):
        s.client_adapter.validate_python({"type": "PLAY_TRACK", "payload": payload})
