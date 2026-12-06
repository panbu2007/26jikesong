"""Event-loop side of the camera: local reflexes, MJPEG and sparse remote jobs."""
import asyncio
from dataclasses import dataclass
from time import perf_counter
from typing import TYPE_CHECKING

import httpx

from .. import schemas as s
from ..brain.llm_router import Intent, RouteDecision
from ..config import Settings
from .fast_vision import FastVision, VisionSample
from .gesture_reflex import MATCH_THRESHOLD, GestureReflex, HeldGesture
from .scene_gate import MIN_SCENE_CONFIDENCE, GestureName, RemoteVision, SceneMotion, SceneResult

if TYPE_CHECKING:
    from ..core.state_machine import StateMachine


@dataclass
class Accompaniment:
    revision: int
    gesture: HeldGesture


class VisionController:
    def __init__(self, machine: "StateMachine", settings: Settings, transport: httpx.AsyncBaseTransport | None):
        self.machine, self.state = machine, machine.state
        source = settings.camera_source()
        self.camera = FastVision(source, self.frame, self.failed)
        self.state.camera_name = source if isinstance(source, str) else None
        self.reflex = GestureReflex()
        self.remote = RemoteVision(settings, transport)
        self.motion = SceneMotion()
        self.latest: VisionSample | None = None
        self.preview: bytes | None = None
        self.preview_seq = 0
        self.changed = asyncio.Event()
        self.last_snapshot = float("-inf")
        self.scene_job: asyncio.Task | None = None
        self.names: set[asyncio.Task] = set()
        self.training_revision = 0
        self.pending_scene = False
        self.state.vlm_status = "idle" if self.remote.enabled else "no_key"

    @property
    def live(self):
        return self.state.camera_active

    def notify_stream(self):
        self.changed.set()
        self.changed = asyncio.Event()

    async def mjpeg(self, generation: int):
        seq = -1
        while self.live and generation == self.camera.generation:
            changed = self.changed
            if self.preview and seq != self.preview_seq:
                seq = self.preview_seq
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " +
                       str(len(self.preview)).encode() + b"\r\n\r\n" + self.preview + b"\r\n")
            else:
                await changed.wait()

    def reset_scene(self):
        if self.scene_job:
            self.scene_job.cancel()
            self.scene_job = None
        if self.machine.gate.from_camera:
            self.machine.candidate(None)
        self.pending_scene = False

    def clear_training(self):
        self.training_revision += 1
        self.reflex.clear()
        self.state.hand_stability = self.state.reflex_match_score = 0
        for task in self.names:
            task.cancel()

    def configure(self, enabled: bool):
        if self.state.camera_requested != enabled:
            self.state.camera_requested = enabled
            self.refresh()

    def refresh(self):
        self.camera.enable(self.state.camera_requested)
        self.latest = self.preview = None
        self.state.camera_active = False
        self.state.camera_status = "opening" if self.camera.enabled else "off"
        self.reset_scene()
        self.clear_training()
        self.motion = SceneMotion()
        self.state.vlm_status = "idle" if self.remote.enabled else "no_key"
        self.state.yaw_ratio = self.state.pitch_ratio = None
        if self.state.gaze_active:
            self.machine.gaze(False, show_cue=False)
        self.notify_stream()

    def failed(self, generation: int, reason: str):
        if self.camera.generation != generation:
            return
        self.configure(False)
        self.state.camera_available = False
        self.state.camera_status = "unavailable"
        self.machine.log("FAST_BRAIN", f"摄像头不可用 · 可继续仿真或重试（{reason}）")
        self.machine.snapshot()

    def frame(self, generation: int, sample: VisionSample):
        if generation != self.camera.generation or not self.camera.enabled:
            return
        state = self.state
        first = self.latest is None
        consecutive = first or sample.seq == self.latest.seq + 1
        self.latest = sample
        state.camera_active = state.camera_available = True
        state.camera_status = "live"
        state.yaw_ratio, state.pitch_ratio = sample.yaw, sample.pitch
        gaze_changed = state.gaze_active != sample.gaze_active
        if gaze_changed:
            self.machine.gaze(sample.gaze_active)
        crop = sample.gesture_crop() if self.remote.enabled and sample.pose is not None else None
        hit = self.reflex.observe(sample.pose, gaze=sample.frontal and sample.gaze_active, now=sample.time,
                                  refs=state.reflexes, crop=crop, consecutive=consecutive)
        state.hand_stability, state.reflex_match_score = self.reflex.stability, self.reflex.score
        if hit:
            self.machine.trigger_reflex(hit)
        if sample.preview:
            self.preview, self.preview_seq = sample.preview, sample.seq
            self.notify_stream()
        motion = self.motion.update(sample.frame, sample.face, sample.hand)
        if motion == "moving":
            self.reset_scene()
            state.vlm_status = "idle" if self.remote.enabled else "no_key"
        elif motion == "settled" and self.reflex.score <= MATCH_THRESHOLD:
            # A known gesture settling in a new position is handled by the local reflex.
            self.request_scene("姿态稳定")
        if first or hit or gaze_changed or sample.time - self.last_snapshot >= 0.12:
            self.last_snapshot = sample.time
            self.machine.snapshot()

    def request_scene(self, source: str):
        sample = self.latest
        if not self.live or sample is None or not self.remote.enabled:
            return
        gate = self.machine.gate
        if self.motion.moving or self.scene_job or not gate.reserve(self.state.mode):
            # A burst coalesces into the next stable frame. Manual clicks respect cooldown too.
            if source != "手动":
                self.pending_scene = True
            if not self.scene_job:
                self.state.vlm_status = "waiting" if self.motion.moving else "cooldown"
            return
        self.pending_scene = False
        self.state.vlm_status = "analyzing"
        self.scene_job = asyncio.create_task(
            self._classify(sample.frame, self.camera.generation, source, local_person=self._has_local_person(sample)))

    def _has_local_person(self, sample: VisionSample | None) -> bool:
        if self.state.serial_connected and self.state.esp32.presence is True:
            return True
        if sample is None:
            return False
        if sample.hand is not None:
            return True
        if sample.face is None:
            return False
        face_x = sample.face[:, 0]
        return float(face_x.max() - face_x.min()) / max(1, sample.frame.shape[1]) >= 0.08

    def _observe_scene(self, result: SceneResult, source: str, *, present: bool) -> None:
        activity = result.activity
        message = f"{source}抽帧 · {activity} {result.confidence:.0%}"
        if result.confidence < MIN_SCENE_CONFIDENCE:
            self.state.vlm_status = "low_confidence"
        elif activity == "NONE" or (activity == s.Activity.EMPTY and present):
            if activity == s.Activity.EMPTY:
                message += " · 本地检测到有人，已拦截 EMPTY，按 NONE 处理"
            if self.state.activity == s.Activity.EMPTY:
                target = self.machine.last_active_activity
                self.machine.candidate(target, from_camera=True)
                self.state.vlm_status = "ready"
                message += f" · 有人回到主位置，等待驻留恢复 {target}"
            else:
                if self.machine.gate.from_camera:
                    self.machine.candidate(None)
                self.state.vlm_status = "holding"
                message += f" · 有人在位，维持 {self.state.activity}"
        else:
            self.machine.candidate(activity, from_camera=True)
            self.state.vlm_status = "ready"
        self.machine.log("SLOW_BRAIN", message)

    async def _classify(self, frame, generation, source, *, local_person: bool = False):
        try:
            result = await self.remote.infer(frame)
            if not self.live or self.camera.generation != generation or self.scene_job is not asyncio.current_task():
                return
            if isinstance(result, SceneResult):
                self._observe_scene(result, source, present=local_person or self._has_local_person(self.latest))
            else:
                self.state.vlm_status = "unavailable"
            self.machine.snapshot()
        finally:
            if self.scene_job is asyncio.current_task():
                self.scene_job = None

    def tick(self):
        if self.pending_scene and not self.scene_job and not self.motion.moving and self.machine.gate.ready(self.state.mode):
            self.request_scene("门控事件")
        elif self.state.vlm_status == "cooldown" and self.machine.gate.ready(self.state.mode):
            self.state.vlm_status = "idle"
            self.machine.snapshot()

    def capture(self) -> Accompaniment | None:
        held = self.reflex.capture(perf_counter()) if self.live else None
        return Accompaniment(self.training_revision, held) if held else None

    def learn(self, pairing: Accompaniment, decision: RouteDecision, text: str,
              tracks: list[s.Track], summary: str) -> s.GestureReflexItem | None:
        if not self.live or pairing.revision != self.training_revision:
            return None
        action: s.ReflexAction = "REPLAY_COMMAND"
        if decision.intent == Intent.PLAYBACK_CONTROL:
            if decision.action == "PAUSE":
                action = "PAUSE_MUTE"
            elif decision.action == "NEXT":
                action = "NEXT_TRACK"
        item = pairing.gesture.bind(action, text).model_copy(update={
            "bound_decision": decision.model_dump(mode="json"), "bound_tracks": list(tracks), "command_summary": summary,
        })
        previous = [r.id for r in self.state.reflexes if pairing.gesture.same_pose(r)]
        self.machine.memory.store_reflex(item, replace_id=previous)
        self.machine.sync_memory()
        self.machine.save_prefs()
        self.reflex.last_bound_run = max(self.reflex.last_bound_run, pairing.gesture.run)
        self.reflex.last_fire = perf_counter()
        status = "已覆盖手势绑定" if previous else "伴随手势习得成功"
        self.machine.log("FAST_BRAIN", f"{status} · {item.label} → {summary}")
        return item

    def name_gesture(self, item_id: str, crop: bytes):
        if not self.remote.enabled or not self.live:
            return
        generation = self.camera.generation

        async def name():
            result = await self.remote.infer(crop, naming=True)
            if self.live and self.camera.generation == generation and isinstance(result, GestureName):
                item = next((r for r in self.state.reflexes if r.id == item_id), None)
                if item:
                    self.machine.memory.store_reflex(item.model_copy(update={"label": result.label.strip()}))
                    self.machine.sync_memory()
                    self.machine.snapshot()

        task = asyncio.create_task(name())
        self.names.add(task)
        task.add_done_callback(self.names.discard)

    async def close(self):
        jobs = list(self.names)
        if self.scene_job:
            jobs.append(self.scene_job)
        self.configure(False)
        await self.camera.close()
        await asyncio.gather(*jobs, return_exceptions=True)
