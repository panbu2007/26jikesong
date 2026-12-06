"""Quick standalone preview script for Taffy gesture expressions on ESP32-S3."""
import time
from oled_composer import OledComposer, create_display

DEMO_LIST = (
    ("standby", "待机呼吸"),
    ("salute", "收到，已确认"),
    ("ok", "已记住新偏好"),
    ("shush", "嘘，已静音"),
    ("love", "喜欢当前声场"),
)


def run_preview():
    oled = OledComposer(create_display())
    while True:
        for expr, label in DEMO_LIST:
            oled.apply({"taffy": expr, "title": label})
            t0 = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), t0) < 2800:
                oled.update()
                time.sleep_ms(12)


if __name__ == "__main__":
    run_preview()
