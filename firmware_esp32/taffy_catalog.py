"""Frame index shared by the generator and the ESP32 player.

Each frame is 128x64, 1 bit, MONO_VLSB, 1024 bytes.
Bit 0 of a byte is the top pixel of that 8-row page.
Frames are packed back-to-back in taffy_frames.bin, in this order.
"""

WIDTH = 128
HEIGHT = 64
FRAME_BYTES = WIDTH * HEIGHT // 8

# name, label, frame_count, milliseconds_per_frame, loop
EXPRESSIONS = (
    ("idle", "平静", 4, 160, True),
    ("smile", "笑", 4, 140, True),
    ("angry", "生气", 4, 110, True),
    ("cry", "哭", 8, 120, True),
    ("pout", "委屈", 4, 160, True),
    ("surprise", "惊讶", 4, 130, True),
    ("love", "喜欢", 4, 150, True),
    ("dizzy", "晕", 4, 120, True),
    ("wink", "眨眼", 4, 150, True),
    ("shy", "害羞", 4, 160, True),
    ("ok", "好", 4, 140, True),
    ("salute", "敬礼", 4, 150, True),
    ("shush", "嘘", 4, 160, True),
)


def frame_count():
    total = 0
    for item in EXPRESSIONS:
        total += item[2]
    return total


def start_of(name):
    start = 0
    for item in EXPRESSIONS:
        if item[0] == name:
            return start
        start += item[2]
    return None
