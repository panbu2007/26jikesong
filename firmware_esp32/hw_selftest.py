"""Open this file in Thonny and press F5 after uploading the modules and vendor directory."""
import math
import time

import pin_config as cfg
from oled_composer import OledComposer, create_display
from sensors import Sensors


def main():
    oled = OledComposer(create_display())
    sensors = Sensors()
    steps = (("DEFAULT", "DEFAULT", "none"), ("HAPPY", "HAPPY", "none"),
             ("CURIOUS", "CURIOUS", "none"), ("wink()", "DEFAULT", "wink"),
             ("anim_confused()", "CURIOUS", "confused"), ("雨滴 + 六段频谱", "HAPPY", "none"))
    print("SSD1309 128x64 |", cfg.OLED_DRIVER_MODE, "| Ctrl+C stops")
    if cfg.OLED_DRIVER_MODE == cfg.SPI_7PIN:
        print("SCK=%d MOSI=%d RES=%d DC=%d CS=%d" % (cfg.SCK, cfg.MOSI, cfg.RES, cfg.DC, cfg.CS))
    else:
        print("SCL=%d SDA=%d" % (cfg.SCL, cfg.SDA))
    start = time.ticks_ms()
    last_step, sample, printed = -1, time.ticks_add(start, -100), time.ticks_add(start, -500)
    while True:
        now = time.ticks_ms()
        elapsed = time.ticks_diff(now, start)
        step = (elapsed // 2200) % len(steps)
        if step != last_step:
            label, mood, anim = steps[step]
            oled.apply({"mood": mood, "one_shot_anim": anim, "rain_overlay": step == 5,
                        "title": "邓紫棋 - 光年之外" if step == 5 else label})
            print("OLED >", label)
            last_step = step
        if time.ticks_diff(now, sample) >= 100:
            sensors.sample_environment()
            oled.set_dark(sensors.light_level == "DARK")
            sample = now
        for packet in sensors.events(now):
            print("EVENT", packet["event"], packet["tap_action"], "count", sensors.count)
        oled.state["vol"] = sensors.vol
        oled.state["spectrum"] = [int(50 + 48 * math.sin(elapsed / 175 + i)) for i in range(6)] if step == 5 else [0] * 6
        oled.update()
        if time.ticks_diff(now, printed) >= 500:
            print("dist_cm", sensors.dist_cm, "ADC", sensors.raw_adc, "lux", sensors.lux,
                  sensors.light_level, "encoder", sensors.count, "vol", sensors.vol,
                  "SW", sensors.switch.stable, "touch", sensors.touch.stable)
            printed = now
        time.sleep_ms(6)


if __name__ == "__main__":
    main()
