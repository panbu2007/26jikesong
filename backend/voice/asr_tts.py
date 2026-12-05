import asyncio
from collections import OrderedDict
from urllib.parse import urlencode

import edge_tts
import httpx
from fastapi import UploadFile

from ..config import Settings
from ..schemas import AudioCommandPayload, Chime, UtterancePayload


class VoiceFeedback:
    def __init__(self):
        self.cache: OrderedDict[str, bytes] = OrderedDict()
        self.pending: dict[str, asyncio.Task] = {}

    @staticmethod
    def confirmation(text: str = "", chime: Chime = "confirm") -> AudioCommandPayload:
        short = "" if chime == "reject" else text.strip()[:15]
        return AudioCommandPayload(command="PLAY_TTS_OR_CHIME", chime=chime, tts_text=short or None,
                                   tts_url="/api/voice/tts?" + urlencode({"text": short}) if short else None)

    async def synthesize(self, text: str) -> bytes | None:
        if text in self.cache:
            self.cache.move_to_end(text)
            return self.cache[text]
        if text not in self.pending:
            self.pending[text] = asyncio.create_task(self._render(text))
        return await asyncio.shield(self.pending[text])

    async def _render(self, text: str) -> bytes | None:
        try:
            async with asyncio.timeout(4):
                speech = edge_tts.Communicate(text, "zh-CN-XiaoxiaoNeural")
                audio = b"".join([part["data"] async for part in speech.stream() if part["type"] == "audio"])
            if audio:
                self.cache[text] = audio
                if len(self.cache) > 64:
                    self.cache.popitem(last=False)
                return audio
        except Exception:
            # Edge can be unreachable even when the local FastAPI service is healthy.
            return None
        finally:
            self.pending.pop(text, None)
        return None

    async def close(self) -> None:
        jobs = list(self.pending.values())
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)


async def transcribe(settings: Settings, file: UploadFile,
                     transport: httpx.AsyncBaseTransport | None = None) -> str:
    async with asyncio.timeout(6), httpx.AsyncClient(timeout=6, transport=transport) as client:
        response = await client.post(settings.LLM_API_BASE.rstrip("/") + "/audio/transcriptions",
            headers={"Authorization": "Bearer " + settings.LLM_API_KEY.get_secret_value()},
            data={"model": settings.ASR_MODEL},
            files={"file": (file.filename or "speech.webm", file.file, file.content_type or "audio/webm")})
        response.raise_for_status()
        return UtterancePayload(text=response.json()["text"]).text.strip()
