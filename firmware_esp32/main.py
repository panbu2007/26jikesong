"""USB REPL stream at 115200, newline-delimited JSON. Ctrl+C returns to Thonny."""
import json
import os
import select
import sys
import time
import uasyncio as asyncio

from oled_composer import OledComposer, create_display
from sensors import Sensors


async def sample(sensors, oled):
    last = time.ticks_add(time.ticks_ms(), -100)
    while True:
        now = time.ticks_ms()
        if time.ticks_diff(now, last) >= 100:
            changed = sensors.sample_environment()
            oled.set_dark(sensors.light_level == "DARK")
            if changed:
                print(json.dumps(sensors.packet("ATTENTION_SPIKE")))
            print(json.dumps(sensors.packet()))
            last = now
        for packet in sensors.events(now):
            oled.state["vol"] = sensors.vol
            print(json.dumps(packet))
        await asyncio.sleep_ms(5)


async def receive(oled):
    stream = getattr(sys.stdin, "buffer", sys.stdin)
    poll = select.poll()
    poll.register(stream, select.POLLIN)
    buf = bytearray()
    overflow = False
    last_prefs = None
    while True:
        # Poll per byte so a partial host line never stalls the sensor task.
        for _ in range(768):
            if not poll.poll(0):
                break
            ch = stream.read(1)
            if not ch:
                break
            if ch in (b"\n", "\n"):
                if buf and not overflow:
                    try:
                        data = json.loads(bytes(buf).decode("utf-8"))
                        if isinstance(data, dict) and "oled_cue" in data:
                            oled.apply(data)
                            prefs = data.get("save_prefs")
                            if isinstance(prefs, dict) and prefs != last_prefs:
                                with open("prefs.tmp", "w") as out:
                                    json.dump(prefs, out)
                                os.rename("prefs.tmp", "prefs.json")
                                last_prefs = prefs
                    except (ValueError, TypeError, OSError):
                        pass
                buf = bytearray()
                overflow = False
            elif len(buf) < 4096:
                buf.extend(ch.encode("utf-8") if isinstance(ch, str) else ch)
            else:
                overflow = True
        await asyncio.sleep_ms(3)


async def render(oled):
    while True:
        oled.update()
        await asyncio.sleep_ms(12)


async def main():
    oled = OledComposer(create_display())
    await asyncio.gather(sample(Sensors(), oled), receive(oled), render(oled))


if __name__ == "__main__":
    asyncio.run(main())
