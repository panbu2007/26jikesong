import asyncio
import base64
from time import monotonic

import cv2
import httpx
import numpy as np
from pydantic import Field

from ..config import Settings
from ..schemas import Activity, Contract, Fraction, TransitionMode

DWELL_SECONDS = {TransitionMode.DEMO_MODE: 3.5, TransitionMode.PROD_MODE: 35.0}
COOLDOWN_SECONDS = {TransitionMode.DEMO_MODE: 4.0, TransitionMode.PROD_MODE: 15.0}


class SceneResult(Contract):
    activity: Activity
    confidence: Fraction = Field(strict=True)


class GestureName(Contract):
    label: str = Field(min_length=1, max_length=16, pattern=r"[\u3400-\u9fff]")


def jpeg_bytes(frame: np.ndarray) -> bytes:
    height, width = frame.shape[:2]
    scale = min(1.0, 512 / max(height, width))
    if scale < 1:
        frame = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))),
                           interpolation=cv2.INTER_AREA)
    ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
    if not ok:
        raise ValueError("JPEG 编码失败")
    return jpg.tobytes()


class RemoteVision:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None):
        self.settings, self.transport = settings, transport

    @property
    def enabled(self):
        return bool(self.settings.LLM_API_KEY.get_secret_value().strip())

    async def infer(self, frame: np.ndarray | bytes, *, naming: bool = False) -> SceneResult | GestureName | None:
        if not self.enabled:
            return None
        prompt = ('给画面中的手势起简短中文名。只输出 JSON {"label":"手势名"}。' if naming else
                  '识别桌面活动：看书 STUDY、握手柄 GAMING、敲键盘 CODING、靠椅休息 RELAX、无人 EMPTY。'
                  '只输出一个 JSON 对象，含 activity 枚举及 0 到 1 的数值 confidence。')
        try:
            jpg = frame if isinstance(frame, bytes) else await asyncio.to_thread(jpeg_bytes, frame)
            uri = "data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii")
            async with asyncio.timeout(8), httpx.AsyncClient(timeout=8, transport=self.transport) as client:
                res = await client.post(self.settings.LLM_API_BASE.rstrip("/") + "/chat/completions",
                    headers={"Authorization": "Bearer " + self.settings.LLM_API_KEY.get_secret_value()},
                    json={"model": self.settings.VLM_MODEL, "temperature": 0,
                          "response_format": {"type": "json_object"}, "messages": [{"role": "user", "content": [
                              {"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": uri}}]}]})
                res.raise_for_status()
                content = res.json()["choices"][0]["message"]["content"]
                return (GestureName if naming else SceneResult).model_validate_json(content)
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError, KeyError, IndexError, TypeError, cv2.error):
            return None


class SceneMotion:
    """A changed baseline opens one transition; quiet consecutive frames close it."""
    def __init__(self):
        self.baseline = self.quiet_anchor = None
        self.moving, self.quiet = False, 0

    def update(self, frame: np.ndarray, face: np.ndarray | None, hand: np.ndarray | None) -> str | None:
        thumb = cv2.cvtColor(cv2.resize(frame, (32, 24), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        height, width = frame.shape[:2]
        nose = face[1, :2] / (width, height) if face is not None else np.array([-1., -1.])
        wrist = hand[0, :2] / (width, height) if hand is not None else None
        current = (thumb, nose, wrist)
        if self.baseline is None:
            self.baseline = current
            return None
        reference = self.quiet_anchor if self.moving else self.baseline
        diff = cv2.absdiff(thumb, reference[0]).mean()
        shift = np.linalg.norm(nose - reference[1])
        if wrist is not None and reference[2] is not None:
            shift = max(shift, np.linalg.norm(wrist - reference[2]))
        if not self.moving and (diff > 16 or shift > 0.13):
            self.moving, self.quiet = True, 0
            self.quiet_anchor = current
            return "moving"
        if self.moving:
            if diff >= 4 or shift >= 0.035:
                self.quiet_anchor, self.quiet = current, 0
                return None
            self.quiet += 1
            if self.quiet >= 7:
                self.baseline, self.moving = current, False
                return "settled"
        return None


class SceneGate:
    def __init__(self):
        self.candidate: Activity | None = None
        self.since = 0.0
        self.last_request = float("-inf")
        self.from_camera = False

    def ready(self, mode: TransitionMode) -> bool:
        return monotonic() - self.last_request >= COOLDOWN_SECONDS[mode]

    def reserve(self, mode: TransitionMode) -> bool:
        if not self.ready(mode):
            return False
        self.last_request = monotonic()
        return True

    def observe(self, candidate: Activity | None, *, from_camera: bool = False) -> None:
        self.from_camera = candidate is not None and from_camera
        if self.candidate != candidate:
            self.candidate, self.since = candidate, monotonic()

    def progress(self, mode: TransitionMode) -> float:
        if self.candidate is None:
            return 0.0
        return min(1.0, (monotonic() - self.since) / DWELL_SECONDS[mode])
