"""Open this file in Thonny and press F5 after uploading the modules and vendor directory."""
import time

import pin_config as cfg
from oled_composer import OledComposer, create_display
from sensors import Sensors


def main():
    oled = OledComposer(create_display())
    sensors = Sensors()
    steps = (
        ("待机 standby", "standby"),
        ("笑 smile", "smile"),
        ("惊讶 surprise", "surprise"),
        ("眨眼 wink", "wink"),
        ("好 ok", "ok"),
        ("敬礼 salute", "salute"),
        ("嘘 shush", "shush"),
    )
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
        step = (elapsed // 2800) % len(steps)
        if step != last_step:
            label, expr = steps[step]
            oled.apply({"taffy": expr, "title": label})
            print("OLED >", label)
            last_step = step
        if time.ticks_diff(now, sample) >= 100:
            sensors.sample_environment()
            oled.set_dark(sensors.light_level == "DARK")
            sample = now
        for packet in sensors.events(now):
            print("EVENT", packet["event"], packet["tap_action"], "count", sensors.count)
        oled.state["vol"] = sensors.vol
        oled.update()
        if time.ticks_diff(now, printed) >= 500:
            print("dist_cm", sensors.dist_cm, "ADC", sensors.raw_adc, "lux", sensors.lux,
                  sensors.light_level, "encoder", sensors.count, "vol", sensors.vol,
                  "SW", sensors.switch.stable, "touch", sensors.touch.stable)
            printed = now
        time.sleep_ms(6)


if __name__ == "__main__":
    main()
