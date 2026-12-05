from typing import Protocol

from ..schemas import AudioCommandPayload


class Transcriber(Protocol):
    async def transcribe(self, pcm: bytes, sample_rate: int) -> str: ...


class VoiceFeedback:
    def confirmation(self) -> AudioCommandPayload:
        return AudioCommandPayload(command="PLAY_TTS_OR_CHIME")
