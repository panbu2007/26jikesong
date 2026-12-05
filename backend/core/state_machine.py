import asyncio
from collections.abc import Callable
from datetime import datetime
from time import monotonic

import httpx

from .. import schemas as s
from ..brain.llm_router import Intent, LlmRouter, RouteDecision
from ..config import Settings
from ..hardware.serial_bridge import SerialBridge
from ..library_scanner import LibraryScanner
from ..memory.hippocampus import Hippocampus, LightScope
from ..perception.controller import Accompaniment, VisionController
from ..perception.gesture_reflex import GestureReflex
from ..perception.scene_gate import DWELL_SECONDS, SceneGate
from ..voice.asr_tts import VoiceFeedback
from .focus_timer import FocusTimer

CUES: dict[s.OledCue, tuple[s.Mood, s.Animation]] = {
    "IDLE_BREATH": ("DEFAULT", "none"), "WAKE_GAZE": ("CURIOUS", "none"),
    "THINKING": ("TIRED", "none"), "TUNE_HAPPY": ("HAPPY", "laugh"),
    "AMBIENT_RAIN": ("DEFAULT", "none"), "SYNAPSE_WINK": ("HAPPY", "wink"),
    "SHUSH_LOCK": ("FROZEN", "none"), "FOCUS_TIMER": ("DEFAULT", "none"),
    "BOUNDARY_CONFUSED": ("CURIOUS", "confused"),
}


class StateMachine:
    """Single event-loop owner for hardware, simulator and browser state."""
    def __init__(self, settings: Settings, library: LibraryScanner, memory: Hippocampus,
                 emit: Callable[[s.ServerMessage], None], transport: httpx.AsyncBaseTransport | None = None):
        self.library, self.memory, self.emit = library, memory, emit
        self.gate, self.timer = SceneGate(), FocusTimer()
        self.router = LlmRouter(settings, transport)
        self.voice = VoiceFeedback()
        self.route_lock = asyncio.Lock()
        self.mock_telemetry = SerialBridge.offline_telemetry()
        profile = memory.target(s.Activity.STUDY, self.mock_telemetry.light_level)
        working = memory.state.working_memory
        _, track = library.match_track(working.override_track if working.active else None, profile)
        track = track or library.next_track(profile)
        self.state = s.SystemStateSnapshot(
            **memory.state.model_dump(by_alias=True), activity=s.Activity.STUDY,
            dwell_seconds=DWELL_SECONDS[memory.state.mode], light_level=self.mock_telemetry.light_level,
            esp32=self.mock_telemetry, oled_driver_mode=settings.OLED_DRIVER_MODE,
            current_profile=profile, current_track=track, cloud_asr_available=self.router.remote_enabled,
            oled_state=s.OledStatePayload(title=library.title(profile, track)))
        self.oled_revision = 0
        self.anim_until = self.tap_until = self.listened = 0.0
        self.started_at: float | None = None
        self.play_requested = False
        self.paused_privately = False
        self.vision = VisionController(self, settings, transport)
        self.track_edge: tuple[s.Activity, LightScope, s.SoundTarget] | None = None
        self.temporary_playback = working.active
        self.history_key = None
        self.last_volume_turn = self.last_volume_reward = float("-inf")
        self.volume_baseline = self.raw_volume = self.mock_telemetry.vol
        self.bind_track_edge()
        if profile == "SILENCE":
            self.cue("SHUSH_LOCK")

    def snapshot(self) -> None:
        self.emit(s.SnapshotMessage(payload=self.state))

    def log(self, brain: s.Brain, message: str) -> None:
        self.emit(s.BrainLog(payload=s.BrainLogPayload(
            brain=brain, timestamp=datetime.now().astimezone().isoformat(timespec="milliseconds"),
            message=message)))

    def audio(self, command, **fields) -> None:
        self.emit(s.AudioCommand(payload=s.AudioCommandPayload(command=command, **fields)))

    def cue(self, name: s.OledCue, toast: str = "") -> None:
        oled = self.state.oled_state
        locked = self.paused_privately or self.state.current_profile == "SILENCE" or name == "SHUSH_LOCK"
        changed = locked != oled.privacy_lock
        if locked and name != "SYNAPSE_WINK":
            name = "SHUSH_LOCK"
        oled.oled_cue = name
        oled.mood, oled.one_shot_anim = CUES[name]
        oled.privacy_lock = locked
        if changed:
            self.vision.refresh()
        oled.rain_overlay = self.state.rain_enabled or name == "AMBIENT_RAIN"
        oled.toast = toast
        self.oled_revision += 1
        self.state.oled_revision = self.oled_revision
        self.anim_until = monotonic() + 1.0

    def sync_memory(self) -> None:
        memory = self.memory.state
        self.state.mode = memory.mode
        self.state.dwell_seconds = DWELL_SECONDS[memory.mode]
        self.state.synapses = memory.synapses
        self.state.working_memory = memory.working_memory
        self.state.reflexes = memory.reflexes
        self.state.study_quiet_ducking = memory.study_quiet_ducking

    def save_prefs(self) -> None:
        self.state.oled_state.save_prefs = self.memory.prefs_summary(self.state.esp32.vol)
        self.oled_revision += 1
        self.state.oled_revision = self.oled_revision

    def bind_track_edge(self) -> None:
        state = self.state
        edge = self.memory.preferred_edge(state.activity, state.light_level)
        state.preferred_profile = edge.to if edge else "SILENCE"
        self.track_edge = None
        if not self.temporary_playback and edge and edge.to == state.current_profile:
            self.track_edge = (edge.from_activity, edge.light, edge.to)

    def remember_playback(self) -> None:
        state = self.state
        key = (state.playback_revision, state.activity, state.light_level)
        if state.playing and key != self.history_key:
            state.playback_history.append(s.PlaybackRecord(timestamp=datetime.now().astimezone().isoformat(),
                activity=state.activity, light_level=state.light_level, profile=state.current_profile,
                track=state.current_track))
            del state.playback_history[:-20]
            self.history_key = key

    def select(self, target: s.SoundTarget, track: s.Track | None, *, queue: bool = False) -> None:
        state = self.state
        if queue:
            state.next_track_profile, state.next_track = target, track
            self.audio("QUEUE_NEXT", profile=target, track=track)
            return
        state.current_profile, state.current_track = target, track
        state.next_track_profile = state.next_track = None
        state.oled_state.title = self.library.title(target, track)
        state.playback_revision += 1
        self.temporary_playback = state.working_memory.active
        self.bind_track_edge()
        self.last_volume_turn = float("-inf")
        state.playing = self.play_requested and target != "SILENCE"
        self.started_at = monotonic() if state.playing else None
        self.listened = 0.0
        if target == "SILENCE":
            state.oled_state.spectrum = [0] * 6
            self.cue("SHUSH_LOCK")
            self.audio("PAUSE_MUTE", profile=target, duration_s=0.25)
        else:
            self.cue("TUNE_HAPPY")
            self.audio("CROSSFADE_TO", profile=target, track=track)
            self.remember_playback()

    def choose_context(self, *, force: bool = False, immediate: bool = False, queue_only: bool = False) -> None:
        state = self.state
        edge = self.memory.preferred_edge(state.activity, state.light_level)
        state.preferred_profile = edge.to if edge else "SILENCE"
        target = self.memory.target(state.activity, state.light_level)
        if target == state.current_profile and not force and not queue_only:
            state.next_track_profile = state.next_track = None
            self.bind_track_edge()
            self.remember_playback()
        else:
            after = state.current_track if queue_only and target == state.current_profile else None
            self.select(target, self.library.next_track(target, after),
                        queue=queue_only or (not immediate and state.mode == s.TransitionMode.PROD_MODE
                                             and state.playing and target != "SILENCE"))

    def candidate(self, activity: s.Activity | None, *, from_camera: bool = False) -> None:
        self.gate.observe(activity if activity != self.state.activity else None, from_camera=from_camera)
        self.state.candidate_activity = self.gate.candidate
        self.state.candidate_progress = self.gate.progress(self.state.mode)

    def confirm(self, activity: s.Activity, *, from_camera: bool = False) -> None:
        self.gate.observe(None)
        self.state.candidate_activity, self.state.candidate_progress = None, 0
        self.state.activity = activity
        self.choose_context(queue_only=from_camera and self.state.mode == s.TransitionMode.PROD_MODE)
        self.log("FAST_BRAIN", f"活动稳态已确认 · {activity.value}")

    def play(self, enabled: bool) -> None:
        state = self.state
        self.play_requested = enabled
        self.paused_privately = not enabled
        state.playing = enabled and state.current_profile != "SILENCE"
        if state.playing and self.started_at is None:
            self.started_at = monotonic()
        elif not state.playing:
            self.listened = self.elapsed()
            self.started_at = None
            state.oled_state.spectrum = [0] * 6
        self.cue("TUNE_HAPPY" if state.playing else "SHUSH_LOCK")
        self.audio("RESUME" if state.playing else "PAUSE_MUTE",
                   profile=state.current_profile, track=state.current_track)
        self.remember_playback()

    def elapsed(self) -> float:
        return self.listened + (monotonic() - self.started_at if self.started_at is not None else 0)

    def gaze(self, enabled: bool, *, show_cue: bool = True) -> None:
        enabled = enabled and not self.state.oled_state.privacy_lock
        if self.state.gaze_active == enabled:
            return
        self.state.gaze_active = enabled
        self.audio("SET_DUCKING", gain=0.2 if enabled else 1, duration_s=0.25)
        if show_cue:
            self.cue("WAKE_GAZE" if enabled else "IDLE_BREATH")

    def reinforce(self, delta: float) -> bool:
        if self.track_edge and self.state.playing and not self.state.working_memory.active:
            edge = self.memory.reinforce(self.track_edge, delta)
            if edge:
                self.sync_memory()
                self.save_prefs()
                self.log("SLOW_BRAIN", f"{edge.to} · 反馈 {delta:+.2f} → {edge.weight:.2f}")
                return True
        return False

    def next(self, feedback: float = 0) -> None:
        state = self.state
        working = state.working_memory
        if working.active:
            remaining = working.expires_after_tracks - 1
            if remaining > 0 and working.override_profile:
                track = self.library.next_track(working.override_profile, state.current_track)
                self.memory.set_working(working.model_copy(update={
                    "override_track": track.title if track else None, "expires_after_tracks": remaining}))
                self.sync_memory()
                self.select(working.override_profile, track)
                return
            self.memory.set_working(s.WorkingMemoryState())
            self.sync_memory()
            self.log("SLOW_BRAIN", "临时点播结束 · 恢复当前情景偏好")
        elif feedback:
            self.reinforce(feedback)
        target = self.memory.target(state.activity, state.light_level)
        track = (state.next_track if state.next_track_profile == target
                 else self.library.next_track(target, state.current_track))
        self.select(target, track)

    def encoder_feedback(self, before: int, after: int) -> None:
        now = monotonic()
        if now - self.last_volume_turn > 2 or after <= before:
            self.volume_baseline = min(before, after)
        self.last_volume_turn = now
        if after - self.volume_baseline > 10 and now - self.last_volume_reward >= 5:
            self.volume_baseline = after
            if self.reinforce(0.03):
                self.last_volume_reward = now

    def tap(self, action: s.TapAction) -> None:
        if action == "single_tap":
            self.play(not self.state.playing)
        elif action == "double_tap":
            self.next(-0.12 if self.elapsed() < 15 else 0)
            self.log("FAST_BRAIN", "触摸双击 · 下一首")

    def telemetry(self, data: s.Esp32Telemetry, port: str | None) -> None:
        state = self.state
        old_light, old_vol = state.light_level, state.esp32.vol
        # The firmware reports an absolute encoder position on every heartbeat.
        # Apply subsequent physical deltas to the most recent voice-set volume.
        raw = data.vol
        if port and port == state.serial_port:
            data = data.model_copy(update={"vol": min(100, max(0, old_vol + raw - self.raw_volume))})
        self.raw_volume = raw
        state.esp32 = data
        state.light_level, state.oled_state.vol = data.light_level, data.vol
        if port is not None and not state.serial_connected:
            self.log("FAST_BRAIN", f"ESP32 心跳验证成功 · {port}")
        state.serial_connected, state.serial_port = port is not None, port
        if data.event == "TOUCH_TAP":
            self.tap(data.tap_action)
        elif data.event == "ENCODER_TURN":
            self.encoder_feedback(old_vol, data.vol)
        elif data.event == "ENCODER_PRESS":
            state.encoder_press_revision += 1
            self.cue("WAKE_GAZE")
        elif data.event == "ATTENTION_SPIKE":
            self.cue("WAKE_GAZE" if data.presence else "IDLE_BREATH")
            self.vision.request_scene("ESP32 注意力")
        if old_light != data.light_level:
            self.choose_context()

    def on_serial(self, data: s.Esp32Telemetry, port: str) -> None:
        self.telemetry(data, port)
        self.snapshot()

    def disconnected(self) -> None:
        self.telemetry(self.mock_telemetry.model_copy(update={"event": "HEARTBEAT", "tap_action": "none"}), None)
        self.log("FAST_BRAIN", "串口心跳断开 · 已恢复离线仿真")
        self.snapshot()

    def inject(self, data: s.MockPayload) -> None:
        state = self.state
        if any(v is not None for v in (data.dist_cm, data.lux, data.light_level, data.vol, data.tap_action)):
            packet = state.esp32.model_copy(update={"event": "HEARTBEAT", "tap_action": "none"})
            if data.dist_cm is not None:
                packet.dist_cm, packet.presence = data.dist_cm, data.dist_cm < 65
                packet.event = "ATTENTION_SPIKE"
            if data.lux is not None or data.light_level is not None:
                packet.lux = data.lux if data.lux is not None else (120 if data.light_level == "DARK" else 420)
                packet.light_level = s.LightLevel.DARK if packet.lux < 220 else s.LightLevel.BRIGHT
            if data.vol is not None:
                packet.vol, packet.event = data.vol, "ENCODER_TURN"
            if data.tap_action is not None:
                packet.tap_action, packet.event = data.tap_action, "TOUCH_TAP"
                self.tap_until = monotonic() + 0.9
            self.mock_telemetry = packet
            self.telemetry(packet, state.serial_port)
        if data.activity is not None:
            self.confirm(data.activity)
        if data.candidate_activity is not None:
            self.candidate(data.candidate_activity)
        if data.gaze_active is not None and not state.camera_active:
            self.gaze(data.gaze_active)
        if data.gesture == "record":
            item = GestureReflex.record_mock()
            self.memory.store_reflex(item)
            self.sync_memory()
            self.cue("SYNAPSE_WINK")
        elif data.gesture == "trigger":
            if GestureReflex.matches_mock(state.reflexes, state.gaze_active):
                self.play(False)
            else:
                self.log("FAST_BRAIN", "手势未触发 · 需先录制且开启正脸注视")
        if data.oled_cue:
            if data.oled_cue == "SHUSH_LOCK":
                self.paused_privately = True
            self.cue(data.oled_cue)
        if data.mood:
            state.oled_state.mood = data.mood
        detail = " · ".join(f"{k}={v}" for k, v in data.model_dump(exclude_none=True, mode="json").items())
        self.log("FAST_BRAIN", "虚拟注入 · " + detail)

    def one_shot(self, profile: s.SoundTarget, track: s.Track | None, reason: str, count: int = 1) -> None:
        self.memory.set_working(s.WorkingMemoryState(active=True, override_profile=profile,
            override_track=track.title if track else None, reason=reason, expires_after_tracks=count))
        self.sync_memory()
        self.play_requested = True
        self.paused_privately = False
        self.select(profile, track)

    def focus(self, decision: RouteDecision) -> None:
        state = self.state
        if decision.action == "CANCEL":
            self.timer.stop()
            state.focus_remaining_s = state.oled_state.focus_progress = None
            self.cue("IDLE_BREATH", "专注计时已取消")
            return
        if decision.context_activity:
            if state.working_memory.active:
                self.memory.set_working(s.WorkingMemoryState())
                self.sync_memory()
            self.gate.observe(None)
            state.candidate_activity, state.candidate_progress = None, 0
            state.activity = decision.context_activity
            self.choose_context(force=self.temporary_playback, immediate=True)
        self.play(True)
        self.timer.start(decision.seconds)
        state.focus_remaining_s, state.oled_state.focus_progress = decision.seconds, 0
        self.cue("FOCUS_TIMER", "专注计时开始")

    def apply_route(self, decision: RouteDecision, context: s.Activity) -> None:
        state, intent = self.state, decision.intent
        scene = decision.context_activity or context
        if intent == Intent.LONG_TERM_PREF:
            applies = scene == state.activity
            was_temporary = state.working_memory.active
            self.memory.override(scene, decision.light, decision.profile, clear_working=applies)
            self.sync_memory()
            if applies and decision.profile == "SILENCE" and decision.light in ("ANY", state.light_level):
                self.select("SILENCE", None)
            elif applies:
                self.choose_context(force=was_temporary)
            self.save_prefs()
            cue = "SHUSH_LOCK" if applies and state.current_profile == "SILENCE" else "SYNAPSE_WINK"
            self.cue(cue, decision.reply_tts)
            self.log("SLOW_BRAIN", f"长期偏好 · {scene} × {decision.light} → {decision.profile}")
        elif intent == Intent.ONE_SHOT_PLAY:
            preferred = decision.profile or state.current_profile
            if preferred == "SILENCE":
                preferred = "upbeat_pop"
            profile, match = self.library.match_track(decision.track, preferred)
            reason = "临时点播" + (f" · {decision.track}" if decision.track else "")
            if decision.track and match is None:
                reason += "（曲库未收录，播放相近声场）"
            self.one_shot(profile, match or self.library.next_track(profile), reason, decision.track_count)
        elif intent == Intent.TUNE_DIMENSION:
            target = self.library.tune(state.current_profile, decision.dimension)
            if target != state.current_profile or not state.playing:
                self.one_shot(target, self.library.next_track(target), decision.reply_tts,
                              max(1, state.working_memory.expires_after_tracks))
            self.cue("TUNE_HAPPY", decision.reply_tts)
        elif intent == Intent.AMBIENT_CONTROL:
            state.ambient_layer = decision.ambient_layer if decision.enabled else None
            state.rain_enabled = state.ambient_layer == "rain"
            ambient_cue = {"rain": "AMBIENT_RAIN", "campfire": "TUNE_HAPPY", None: "IDLE_BREATH"}
            self.cue(ambient_cue[state.ambient_layer], decision.reply_tts)
            self.audio("SET_AMBIENT", enabled=bool(state.ambient_layer), ambient_layer=state.ambient_layer)
        elif intent == Intent.HISTORY_RECALL:
            matches = [r for r in reversed(state.playback_history) if decision.context_activity is None
                       or r.activity == decision.context_activity]
            if matches:
                # “刚才” prefers the previous performance when this scene is still playing.
                current = state.playing and self.history_key and self.history_key[0] == state.playback_revision
                record = matches[1] if current and matches[0] is state.playback_history[-1] and len(matches) > 1 else matches[0]
                self.one_shot(record.profile, record.track, "情景回溯 · " + record.activity.value)
                self.cue("SYNAPSE_WINK", decision.reply_tts)
            else:
                decision.reply_tts = "还没有那段播放记录"
                self.cue("IDLE_BREATH", decision.reply_tts)
        elif intent == Intent.FOCUS_TIMER:
            self.focus(decision)
        elif intent == Intent.QUIET_DUCKING_MODE:
            self.memory.save(self.memory.state.model_copy(update={"study_quiet_ducking": decision.enabled}))
            self.sync_memory()
            self.cue("TUNE_HAPPY", decision.reply_tts)
        elif intent == Intent.PLAYBACK_CONTROL:
            if decision.action == "NEXT":
                self.next(-0.12 if self.elapsed() < 15 else 0)
            elif decision.action in ("VOLUME_UP", "VOLUME_DOWN"):
                volume = max(0, min(100, state.esp32.vol + (10 if decision.action == "VOLUME_UP" else -10)))
                state.esp32 = state.esp32.model_copy(update={"vol": volume})
                state.oled_state.vol = volume
                if not state.serial_connected:
                    self.mock_telemetry = self.mock_telemetry.model_copy(update={"vol": volume})
                self.cue("TUNE_HAPPY", decision.reply_tts)
            else:
                self.play(decision.action == "RESUME")
        else:
            self.cue("BOUNDARY_CONFUSED", "专注桌面声场陪伴")

    async def utterance(self, text: str, context: s.Activity | None = None) -> RouteDecision:
        return await self.route_utterance(text, context or self.state.activity, self.vision.capture())

    async def route_utterance(self, text: str, context: s.Activity, pairing: Accompaniment | None) -> RouteDecision:
        async with self.route_lock:
            if self.router.remote_enabled:
                self.cue("THINKING")
                self.log("SLOW_BRAIN", f"正在解析语音意图 · {text}")
                self.snapshot()
            decision = await self.router.route(text, lambda: self.log("SLOW_BRAIN", "远程路由未就绪 · 已切换本地规则"))
            learned = None
            if decision.intent == Intent.PLAYBACK_CONTROL and decision.action in ("PAUSE", "NEXT"):
                learned = self.vision.learn(pairing, "PAUSE_MUTE" if decision.action == "PAUSE" else "NEXT_TRACK", text)
            self.apply_route(decision, context)
            if learned:
                self.cue("SYNAPSE_WINK", learned.label)
                if pairing.gesture.crop is not None:
                    self.vision.name_gesture(learned.id, pairing.gesture.crop)
            self.log("SLOW_BRAIN", f"{decision.intent.value} · {text}")
            chime = "reject" if decision.intent == Intent.OUT_OF_SCOPE else "confirm"
            self.emit(s.AudioCommand(payload=self.voice.confirmation(decision.reply_tts, chime)))
            self.snapshot()
            return decision

    async def handle(self, message: s.ClientMessage) -> None:
        data = message.payload
        if isinstance(message, s.MockInject):
            self.inject(data)
        elif isinstance(message, s.CameraControl):
            self.vision.configure(data.enabled)
        elif isinstance(message, s.SceneCapture):
            self.vision.request_scene("手动")
        elif isinstance(message, s.ModeSwitch):
            self.memory.save(self.memory.state.model_copy(update={"mode": data.mode}))
            self.sync_memory()
            self.log("FAST_BRAIN", f"切换驻留档位 · {data.mode.value}")
        elif isinstance(message, s.ResetPriors):
            self.vision.clear_training()
            self.memory.reset()
            self.sync_memory()
            self.choose_context(force=self.temporary_playback)
            self.save_prefs()
            self.cue("SYNAPSE_WINK", "已重置先验")
            self.log("SLOW_BRAIN", "出厂先验已恢复 · 工作记忆与手势表已清空")
        elif isinstance(message, s.SpectrumFrame):
            self.state.oled_state.spectrum = data.spectrum
        elif isinstance(message, s.TrackEvent):
            # Two listening tabs can finish the same file. Credit that playback only once.
            if data.playback_revision is not None and data.playback_revision != self.state.playback_revision:
                self.snapshot()
                return
            if data.event == "TRACK_FINISHED" and not self.state.playing:
                self.snapshot()
                return
            feedback = 0.05 if data.event == "TRACK_FINISHED" else (-0.12 if data.elapsed_s < 15 else 0)
            self.next(feedback)
            self.log("FAST_BRAIN", f"播放器事件 · {data.event}")
        elif isinstance(message, s.UserUtterance):
            await self.utterance(data.text.strip())
            return
        self.snapshot()

    def tick(self) -> None:
        state, dirty = self.state, False
        self.vision.tick()
        if self.gate.candidate is not None:
            state.candidate_progress = self.gate.progress(state.mode)
            if state.candidate_progress >= 1:
                self.confirm(self.gate.candidate, from_camera=self.gate.from_camera)
            dirty = True
        remaining = self.timer.remaining()
        if remaining != state.focus_remaining_s:
            state.focus_remaining_s = remaining
            state.oled_state.focus_progress = self.timer.progress(remaining)
            if remaining == 0:
                self.timer.stop()
                reminder = "时间到，起身放松一下吧"
                self.audio("SET_DUCKING", gain=0.2, duration_s=0.25)
                self.emit(s.AudioCommand(payload=self.voice.confirmation(reminder, "focus_done")))
                self.cue("TUNE_HAPPY", reminder)
                self.anim_until = monotonic() + 4
                self.log("SLOW_BRAIN", "专注计时完成 · 风铃提醒")
            dirty = True
        if self.anim_until and monotonic() >= self.anim_until:
            state.oled_state.one_shot_anim, state.oled_state.toast = "none", ""
            if state.oled_state.privacy_lock:
                state.oled_state.oled_cue, state.oled_state.mood = "SHUSH_LOCK", "FROZEN"
            elif self.timer.deadline is not None:
                state.oled_state.oled_cue, state.oled_state.mood = "FOCUS_TIMER", "DEFAULT"
            elif state.gaze_active:
                state.oled_state.oled_cue, state.oled_state.mood = "WAKE_GAZE", "CURIOUS"
            elif state.oled_state.oled_cue == "WAKE_GAZE":
                state.oled_state.oled_cue, state.oled_state.mood = "IDLE_BREATH", "DEFAULT"
            self.anim_until, dirty = 0, True
        if self.tap_until and monotonic() >= self.tap_until:
            state.esp32.tap_action = "none"
            self.tap_until, dirty = 0, True
        if dirty:
            self.snapshot()
