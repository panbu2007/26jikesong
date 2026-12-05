"""Timestamped, local-only hand geometry. The ring stores landmarks, never images."""
from collections import deque
from dataclasses import dataclass
from uuid import uuid4

import numpy as np

from ..schemas import GestureReflexItem, ReflexAction
from .scene_gate import jpeg_bytes

HOLD_FRAMES = 10
WINDOW_SECONDS = 2.0
MAX_FRAME_GAP = 0.12
MATCH_THRESHOLD = 0.92
COOLDOWN = 2.5
EPS = 1e-7


def cosine(left, right) -> float:
    a, b = np.asarray(left), np.asarray(right)
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.clip(np.dot(a, b) / denom, -1, 1)) if denom > EPS else 0.0


def finger_extension(hand: np.ndarray) -> np.ndarray:
    # Straight fingers have chord / total phalanx length near one.
    fingers = hand[5:21].reshape(4, 4, 3)
    chords = np.linalg.norm(fingers[:, -1] - fingers[:, 0], axis=1)
    lengths = np.linalg.norm(np.diff(fingers, axis=1), axis=2).sum(axis=1)
    return chords / np.maximum(lengths, EPS)


@dataclass(frozen=True)
class Pose:
    vector: np.ndarray
    fingers: np.ndarray
    lip_offset: np.ndarray


def hand_signature(hand: np.ndarray | None, face: np.ndarray | None) -> Pose | None:
    if hand is None or face is None or hand.shape != (21, 3):
        return None
    palm = np.linalg.norm(hand[0] - hand[9])
    eyes = np.linalg.norm(face[33] - face[263])
    if min(palm, eyes) < EPS:
        return None
    offset = (hand[8] - (face[13] + face[14]) * 0.5) / eyes
    vector = np.concatenate((((hand - hand[0]) / palm).ravel(), offset))
    if not np.isfinite(vector).all():
        return None
    return Pose(vector / np.linalg.norm(vector), finger_extension(hand), offset)


@dataclass(frozen=True)
class HeldGesture:
    vector: np.ndarray
    fingers: np.ndarray
    distances: tuple[float, float]
    crop: bytes | None

    def same_pose(self, item: GestureReflexItem) -> bool:
        if len(item.pose_vector) != 66 or item.finger_shape is None or item.lip_distance_range is None:
            return False
        return (cosine(self.vector, item.pose_vector) > 0.985
                and np.max(np.abs(self.fingers - item.finger_shape)) < 0.12
                and abs(self.distances[0] - item.lip_distance_range[0]) < 0.18)

    def bind(self, action: ReflexAction, text: str) -> GestureReflexItem:
        shush = self.distances[1] < 0.65 and self.fingers[0] > 0.80 and np.mean(self.fingers[1:]) < 0.82
        return GestureReflexItem(id=uuid4().hex, label="食指贴唇·嘘" if shush else "定格手势控制",
                                 pose_vector=self.vector.tolist(), finger_shape=tuple(self.fingers),
                                 lip_distance_range=self.distances, action=action, learned_from_utterance=text)


@dataclass(frozen=True)
class Observation:
    time: float
    pose: Pose | None
    run: int


def compatible(pose: Pose, item: GestureReflexItem) -> bool:
    # Older real templates can recover finger extension from their first 63 coordinates.
    shape = item.finger_shape
    if shape is None:
        shape = finger_extension(np.asarray(item.pose_vector[:63]).reshape(21, 3))
    if np.max(np.abs(pose.fingers - shape)) > 0.16:
        return False
    if item.lip_distance_range is None:
        return True
    low, high = item.lip_distance_range
    return low - 0.20 <= np.linalg.norm(pose.lip_offset) <= high + 0.20


class GestureReflex:
    MOCK_ID = "mock_shush"

    def __init__(self):
        self.frames: deque[Observation] = deque(maxlen=60)
        self.last_fire = float("-inf")
        self.clear()

    def clear(self) -> None:
        self.frames.clear()
        self.anchor: Pose | None = None
        self.run = self.held = self.hits = 0
        self.winner: str | None = None
        self.score = 0.0
        self.crop: np.ndarray | None = None
        self.crop_time = float("-inf")

    @property
    def stability(self) -> float:
        return min(1.0, self.held / HOLD_FRAMES)

    def observe(self, pose: Pose | None, *, gaze: bool, now: float, refs: list[GestureReflexItem],
                crop: np.ndarray | None = None, consecutive: bool = True) -> GestureReflexItem | None:
        pose = pose if gaze else None
        if self.frames:
            consecutive = consecutive and 0 < now - self.frames[-1].time <= MAX_FRAME_GAP
        while self.frames and self.frames[0].time < now - WINDOW_SECONDS:
            self.frames.popleft()
        if now - self.crop_time > WINDOW_SECONDS:
            self.crop = None
        anchor = self.anchor
        stable = (consecutive and pose is not None and anchor is not None
                  and np.mean((pose.vector - anchor.vector) ** 2) < 0.00022
                  and np.max(np.abs(pose.fingers - anchor.fingers)) < 0.12
                  and np.linalg.norm(pose.lip_offset - anchor.lip_offset) < 0.22)
        if not stable:
            self.run += 1
            self.held = 0
            self.anchor = pose
        self.held += int(pose is not None)
        self.frames.append(Observation(now, pose, self.run))
        if self.held >= HOLD_FRAMES:
            self.crop, self.crop_time = crop, now

        self.score = 0.0
        winner = None
        if pose is not None and now - self.last_fire >= COOLDOWN:
            for item in refs:
                if len(item.pose_vector) != 66:
                    continue
                score = cosine(pose.vector, item.pose_vector)
                if score > self.score and compatible(pose, item):
                    self.score, winner = score, item
        if winner is None or self.score <= MATCH_THRESHOLD:
            self.winner, self.hits = None, 0
            return None
        self.hits = self.hits + 1 if consecutive and self.winner == winner.id else 1
        self.winner = winner.id
        if self.hits < HOLD_FRAMES:
            return None
        self.last_fire, self.hits = now, 0
        return winner

    def capture(self, now: float) -> HeldGesture | None:
        # A command can arrive just after the hand drops. Find the most recent complete hold.
        poses: list[Pose] = []
        run = end = None
        for sample in reversed(self.frames):
            if now - sample.time > WINDOW_SECONDS:
                break
            if sample.run != run:
                if len(poses) >= HOLD_FRAMES:
                    break
                poses = []
                run, end = sample.run, sample.time
            if sample.pose is not None:
                poses.append(sample.pose)
        if len(poses) < HOLD_FRAMES:
            return None
        mean = np.mean([p.vector for p in poses], axis=0)
        distances = [float(np.linalg.norm(p.lip_offset)) for p in poses]
        crop = jpeg_bytes(self.crop) if end == self.crop_time and self.crop is not None else None
        return HeldGesture(mean / np.linalg.norm(mean), np.mean([p.fingers for p in poses], axis=0),
                           (min(distances), max(distances)), crop)

    @classmethod
    def record_mock(cls) -> GestureReflexItem:
        return GestureReflexItem(id=cls.MOCK_ID, label="食指贴唇 · 仿真", pose_vector=[],
                                 requires_gaze=True, action="PAUSE_MUTE",
                                 learned_from_utterance="模拟录制：先别放了")

    @classmethod
    def matches_mock(cls, reflexes: list[GestureReflexItem], gaze_active: bool) -> bool:
        return gaze_active and any(r.id == cls.MOCK_ID for r in reflexes)
