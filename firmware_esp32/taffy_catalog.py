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
    ("idle", "平静", 12, 120, True),
    ("smile", "笑", 8, 100, True),
    ("angry", "生气", 8, 80, True),
    ("cry", "哭", 10, 100, True),
    ("pout", "委屈", 8, 130, True),
    ("surprise", "惊讶", 8, 90, True),
    ("love", "喜欢", 8, 110, True),
    ("dizzy", "晕", 8, 90, True),
    ("wink", "眨眼", 10, 90, True),
    ("shy", "害羞", 8, 120, True),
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
