from collections.abc import Callable
from datetime import datetime
from time import monotonic

from .. import schemas as s
from ..brain.llm_router import Intent, LlmRouter
from ..config import Settings
from ..hardware.serial_bridge import SerialBridge
from ..library_scanner import LibraryScanner
from ..memory.hippocampus import Hippocampus
from ..perception.fast_vision import FastVision, VisionSample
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
                 emit: Callable[[s.ServerMessage], None]):
        self.library, self.memory, self.emit = library, memory, emit
        self.gate, self.timer = SceneGate(), FocusTimer()
        self.vision, self.router = FastVision(settings.CAMERA_INDEX), LlmRouter()
        self.mock_telemetry = SerialBridge.offline_telemetry()
        profile = memory.target(s.Activity.STUDY, self.mock_telemetry.light_level)
        track = library.next_track(profile)
        self.state = s.SystemStateSnapshot(
            **memory.state.model_dump(by_alias=True), activity=s.Activity.STUDY,
            dwell_seconds=DWELL_SECONDS[memory.state.mode], light_level=self.mock_telemetry.light_level,
            esp32=self.mock_telemetry, oled_driver_mode=settings.OLED_DRIVER_MODE,
            current_profile=profile, current_track=track,
            oled_state=s.OledStatePayload(title=library.title(profile, track)))
        self.oled_revision = 0
        self.anim_until = self.tap_until = self.listened = 0.0
        self.started_at: float | None = None
        self.track_context = (self.state.activity, self.state.light_level)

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
        oled.oled_cue = name
        oled.mood, oled.one_shot_anim = CUES[name]
        oled.privacy_lock = name == "SHUSH_LOCK"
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

    def select(self, target: s.SoundTarget, *, queue: bool = False, advance: bool = False) -> None:
        state = self.state
        track = self.library.next_track(target, state.current_track if advance else None)
        if queue and target != "SILENCE":
            state.next_track_profile, state.next_track = target, track
            self.audio("QUEUE_NEXT", profile=target, track=track)
            return
        state.current_profile, state.current_track = target, track
        state.next_track_profile = state.next_track = None
        state.oled_state.title = self.library.title(target, track)
        state.playback_revision += 1
        self.track_context = (state.activity, state.light_level)
        self.started_at = monotonic() if state.playing else None
        self.listened = 0.0
        if target == "SILENCE":
            self.play(False)
        else:
            self.cue("TUNE_HAPPY")
            self.audio("CROSSFADE_TO", profile=target, track=track)

    def choose_context(self) -> None:
        state = self.state
        target = self.memory.target(state.activity, state.light_level)
        if target == state.current_profile:
            state.next_track_profile = state.next_track = None
        else:
            self.select(target, queue=state.mode == s.TransitionMode.PROD_MODE and state.playing)

    def confirm(self, activity: s.Activity) -> None:
        self.gate.observe(None)
        self.state.candidate_activity, self.state.candidate_progress = None, 0
        self.state.activity = activity
        self.choose_context()
        self.log("FAST_BRAIN", f"活动稳态已确认 · {activity.value}")

    def play(self, enabled: bool) -> None:
        state = self.state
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

    def elapsed(self) -> float:
        return self.listened + (monotonic() - self.started_at if self.started_at is not None else 0)

    def gaze(self, enabled: bool) -> None:
        self.vision.observe(VisionSample(enabled))
        self.state.gaze_active = self.vision.latest.gaze_active
        self.audio("SET_DUCKING", gain=0.2 if enabled else 1, duration_s=0.25)
        self.cue("WAKE_GAZE" if enabled else "IDLE_BREATH")

    def next(self, feedback: float = 0) -> None:
        state = self.state
        if feedback and state.playing:
            memory = self.memory.state.model_copy(deep=True)
            activity, light = self.track_context
            matched = [edge for edge in memory.synapses if edge.from_activity == activity
                       and edge.to == state.current_profile and edge.light in ("ANY", light)]
            if matched:
                edge = max(matched, key=lambda e: (e.weight, e.light == light))
                edge.weight = round(min(0.98, max(0.05, edge.weight + feedback)), 2)
                edge.updated_at = datetime.now().strftime("%H:%M:%S")
                self.memory.save(memory)
                self.sync_memory()
                self.log("SLOW_BRAIN", f"{edge.to} · 反馈 {feedback:+.2f} → {edge.weight:.2f}")
        self.select(state.next_track_profile or state.current_profile, advance=True)

    def tap(self, action: s.TapAction) -> None:
        if action == "single_tap":
            self.play(not self.state.playing)
        elif action == "double_tap":
            self.next(-0.12 if self.elapsed() < 15 else 0)
            self.log("FAST_BRAIN", "触摸双击 · 下一首")

    def telemetry(self, data: s.Esp32Telemetry, port: str | None) -> None:
        state = self.state
        old_light = state.light_level
        state.esp32 = data
        state.light_level, state.oled_state.vol = data.light_level, data.vol
        if port is not None and not state.serial_connected:
            self.log("FAST_BRAIN", f"ESP32 心跳验证成功 · {port}")
        state.serial_connected, state.serial_port = port is not None, port
        if data.event == "TOUCH_TAP":
            self.tap(data.tap_action)
        elif data.event == "ENCODER_PRESS":
            self.gaze(True)
        elif data.event == "ATTENTION_SPIKE":
            self.cue("WAKE_GAZE" if data.presence else "IDLE_BREATH")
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
            self.gate.observe(data.candidate_activity if data.candidate_activity != state.activity else None)
            state.candidate_activity = self.gate.candidate
            state.candidate_progress = self.gate.progress(state.mode)
        if data.gaze_active is not None:
            self.gaze(data.gaze_active)
        if data.gesture == "record":
            memory = self.memory.state.model_copy(deep=True)
            item = GestureReflex.record_mock()
            memory.reflexes = [r for r in memory.reflexes if r.id != item.id] + [item]
            self.memory.save(memory)
            self.sync_memory()
            self.cue("SYNAPSE_WINK")
        elif data.gesture == "trigger":
            if GestureReflex.matches_mock(state.reflexes, state.gaze_active):
                self.play(False)
            else:
                self.log("FAST_BRAIN", "手势未触发 · 需先录制且开启正脸注视")
        if data.oled_cue:
            self.cue(data.oled_cue)
        if data.mood:
            state.oled_state.mood = data.mood
        detail = " · ".join(f"{k}={v}" for k, v in data.model_dump(exclude_none=True, mode="json").items())
        self.log("FAST_BRAIN", "虚拟注入 · " + detail)

    def utterance(self, text: str) -> None:
        intent = self.router.route(text)
        self.log("SLOW_BRAIN", f"本地文本路由 · {text}")
        if intent in (Intent.PAUSE, Intent.RESUME):
            self.play(intent == Intent.RESUME)
        elif intent == Intent.NEXT:
            self.next()
        elif intent in (Intent.RAIN_ON, Intent.RAIN_OFF):
            self.state.rain_enabled = intent == Intent.RAIN_ON
            self.cue("AMBIENT_RAIN" if self.state.rain_enabled else "IDLE_BREATH")
            self.audio("SET_AMBIENT", enabled=self.state.rain_enabled)
        else:
            self.cue("BOUNDARY_CONFUSED", "指令待接入")
            self.log("SLOW_BRAIN", "当前可用指令 · 播放、暂停、下一首、叠加或关闭雨声")

    def handle(self, message: s.ClientMessage) -> None:
        data = message.payload
        if isinstance(message, s.MockInject):
            self.inject(data)
        elif isinstance(message, s.ModeSwitch):
            self.memory.save(self.memory.state.model_copy(update={"mode": data.mode}))
            self.sync_memory()
            self.log("FAST_BRAIN", f"切换驻留档位 · {data.mode.value}")
        elif isinstance(message, s.ResetPriors):
            self.memory.reset()
            self.sync_memory()
            self.choose_context()
            self.cue("SYNAPSE_WINK", "已重置先验")
            self.log("SLOW_BRAIN", "出厂先验已恢复 · 工作记忆与手势表已清空")
        elif isinstance(message, s.SpectrumFrame):
            self.state.oled_state.spectrum = data.spectrum
        elif isinstance(message, s.TrackEvent):
            # Two listening tabs can finish the same file. Credit that playback only once.
            if data.playback_revision is not None and data.playback_revision != self.state.playback_revision:
                self.snapshot()
                return
            feedback = 0.05 if data.event == "TRACK_FINISHED" else (-0.12 if data.elapsed_s < 15 else 0)
            self.next(feedback)
            self.log("FAST_BRAIN", f"播放器事件 · {data.event}")
        elif isinstance(message, s.UserUtterance):
            self.utterance(data.text.strip())
        self.snapshot()

    def tick(self) -> None:
        state, dirty = self.state, False
        if self.gate.candidate is not None:
            state.candidate_progress = self.gate.progress(state.mode)
            if state.candidate_progress >= 1:
                self.confirm(self.gate.candidate)
            dirty = True
        remaining = self.timer.remaining()
        if remaining != state.focus_remaining_s:
            state.focus_remaining_s = remaining
            state.oled_state.focus_progress = None if remaining is None else 1 - remaining / self.timer.duration
            if remaining == 0:
                self.emit(s.AudioCommand(payload=VoiceFeedback().confirmation()))
                self.timer.stop()
            dirty = True
        if self.anim_until and monotonic() >= self.anim_until:
            state.oled_state.one_shot_anim, state.oled_state.toast = "none", ""
            self.anim_until, dirty = 0, True
        if self.tap_until and monotonic() >= self.tap_until:
            state.esp32.tap_action = "none"
            self.tap_until, dirty = 0, True
        if dirty:
            self.snapshot()
