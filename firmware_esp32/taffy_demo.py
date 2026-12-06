"""Cycle Taffy expressions on the 128x64 OLED. Open in Thonny and press F5.

Upload next to this file: taffy_face.py, taffy_catalog.py, taffy_frames.bin,
plus the existing display modules (oled_composer.py, pin_config.py, vendor/).

Shell commands, one per line: 笑 生气 哭 委屈 惊讶 喜欢 晕 眨眼 害羞 平静 好 敬礼 嘘 待机
English names work too. Send 循环 to resume the automatic tour.
"""
import select
import sys
import time

from oled_composer import create_display
from taffy_catalog import EXPRESSIONS, tour_hold_ms
from taffy_face import TaffyFace

ALIASES = {}
for _expr, _label, _count, _interval, _loop in EXPRESSIONS:
    ALIASES[_expr] = _expr
    ALIASES[_label] = _expr
ALIASES.update({
    "开心": "smile",
    "高兴": "smile",
    "怒": "angry",
    "发火": "angry",
    "大哭": "cry",
    "伤心": "cry",
    "哭哭": "cry",
    "吃惊": "surprise",
    "心": "love",
    "爱心": "love",
    "晕乎": "dizzy",
    "圈圈": "dizzy",
    "默认": "standby",
    "好的": "ok",
    "OK": "ok",
    "ok": "ok",
    "收到": "salute",
    "敬礼": "salute",
    "安静": "shush",
    "静音": "shush",
    "👌": "ok",
    "🫡": "salute",
    "🤫": "shush",
    "donk": "shush",
})


def resolve(text):
    key = text.strip()
    if not key:
        return None
    if key in ALIASES:
        return ALIASES[key]
    low = key.lower()
    return ALIASES.get(low)


def main():
    display = create_display()
    face = TaffyFace()
    order = [item[0] for item in EXPRESSIONS]
    dwell = {name: tour_hold_ms(name) for name in order}
    index = order.index(face.name)
    manual = False
    started = time.ticks_ms()
    stream = getattr(sys.stdin, "buffer", sys.stdin)
    poll = select.poll()
    poll.register(stream, select.POLLIN)
    buf = bytearray()
    print("塔菲 128x64  |  Ctrl+C 结束")
    print("轮播:", " ".join(item[1] + "/" + item[0] for item in EXPRESSIONS))
    print("输入表情名锁定，输入 循环 恢复轮播")
    print("塔菲 ·", face.label)
    while True:
        while poll.poll(0):
            ch = stream.read(1)
            if not ch:
                break
            if isinstance(ch, str):
                ch = ch.encode("utf-8")
            if ch in (b"\n", b"\r"):
                if buf:
                    line = bytes(buf).decode("utf-8").strip()
                    buf = bytearray()
                    if line in ("循环", "auto", "loop"):
                        manual = False
                        started = time.ticks_ms()
                        print("自动轮播")
                    else:
                        name = resolve(line)
                        if name and face.set(name):
                            manual = True
                            print("塔菲 ·", face.label)
                        else:
                            print("未知表情:", line)
            elif len(buf) < 240:
                buf.extend(ch)
        now = time.ticks_ms()
        if not manual and time.ticks_diff(now, started) >= dwell[face.name]:
            index = (index + 1) % len(order)
            face.set(order[index])
            started = now
            print("塔菲 ·", face.label)
        face.blit(display.monoFB)
        display.present()
        time.sleep_ms(20)


if __name__ == "__main__":
    main()
