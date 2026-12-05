from enum import StrEnum


class Intent(StrEnum):
    PAUSE = "pause"
    RESUME = "resume"
    NEXT = "next"
    RAIN_ON = "rain_on"
    RAIN_OFF = "rain_off"
    UNKNOWN = "unknown"


class LlmRouter:
    """Deterministic local text adapter for this checkpoint. Cloud routing plugs in here."""
    def route(self, text: str) -> Intent:
        for intent, phrases in (
            (Intent.RAIN_OFF, ("关掉雨声", "关闭雨声", "停止雨声")),
            (Intent.RAIN_ON, ("雨声", "下雨")),
            (Intent.NEXT, ("下一首", "切歌")),
            (Intent.PAUSE, ("暂停", "静音", "别放了")),
            (Intent.RESUME, ("播放", "继续", "恢复")),
        ):
            if any(phrase in text for phrase in phrases):
                return intent
        return Intent.UNKNOWN
