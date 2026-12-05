"""Quick standalone preview script for all 5 hand gestures on ESP32-S3."""
import time
from oled_composer import OledComposer, create_display

DEMO_LIST = (
    ("wave", "你好，欢迎入座"),
    ("salute", "收到，已确认"),
    ("ok", "已记住新偏好"),
    ("shush", "嘘，已静音"),
    ("thumbs_up", "太棒了！"),
)


def run_preview():
    oled = OledComposer(create_display())
    while True:
        for gesture, label in DEMO_LIST:
            oled.state["title"] = label
            oled.state["spectrum"] = [25, 60, 85, 70, 40, 20] if gesture != "shush" else [0] * 6
            oled.play_gesture(gesture, 2000)
            t0 = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), t0) < 2500:
                oled.update()
                time.sleep_ms(12)


if __name__ == "__main__":
    run_preview()
