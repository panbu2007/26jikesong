"""Settings are resolved relative to the checkout, including when launched from elsewhere."""
import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr

from .schemas import DriverMode, TransitionMode

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "backend" / "data"


class Settings(BaseModel):
    LLM_API_BASE: str = "https://api.openai.com/v1"
    LLM_API_KEY: SecretStr = SecretStr("")
    LLM_MODEL: str = "gpt-4o-mini"
    VLM_MODEL: str = "gpt-4o-mini"
    ASR_MODEL: str = "whisper-1"
    ESP32_SERIAL_PORT: str = "AUTO"
    ESP32_BAUDRATE: int = Field(default=115200, gt=0)
    OLED_DRIVER_MODE: DriverMode = "SPI_7PIN"
    CAMERA_INDEX: int = Field(default=0, ge=0)
    DEFAULT_TRANSITION_MODE: TransitionMode = TransitionMode.DEMO_MODE

    @classmethod
    def load(cls, env_path: Path = ROOT / ".env") -> "Settings":
        values = {**dotenv_values(env_path, encoding="utf-8-sig"), **os.environ}
        return cls.model_validate({k: values[k] for k in cls.model_fields if values.get(k) is not None})
