"""Frame order and dwell times for the SSD1309 and the desktop GIF previews.

Each 128×64 MONO_VLSB frame occupies 1024 bytes. The low bit of each
byte is the uppermost pixel of its eight-row page.
"""
WIDTH = 128
HEIGHT = 64
FRAME_BYTES = WIDTH * HEIGHT // 8

# Each clip is timed around its four drawings.
# Per-frame exposure in milliseconds, also written to the native-size GIFs.
_CLIPS = (
    ("idle", "平静", (210, 110, 100, 100, 140, 80, 80, 90, 190, 100, 90, 90, 160, 100, 90, 90)),
    ("smile", "笑", (130, 70, 60, 60, 90, 70, 60, 60, 90, 60, 60, 60, 90, 50, 50, 50)),
    ("angry", "生气", (140, 60, 50, 50, 80, 70, 60, 60, 110, 70, 60, 60, 120, 50, 50, 50)),
    ("cry", "哭", (140, 70, 70, 70, 100, 70, 70, 70, 100, 70, 60, 60, 120, 60, 50, 50)),
    ("pout", "委屈", (170, 100, 80, 80, 110, 90, 80, 80, 130, 80, 80, 80, 120, 70, 60, 60)),
    ("surprise", "惊讶", (150, 60, 50, 50, 90, 70, 60, 60, 100, 60, 60, 60, 110, 50, 50, 50)),
    ("love", "喜欢", (170, 90, 70, 70, 130, 80, 70, 70, 120, 80, 70, 70, 100, 60, 60, 60)),
    ("dizzy", "晕", (80, 70, 60, 60, 80, 70, 60, 60, 80, 70, 60, 60, 90, 70, 60, 60)),
    ("wink", "眨眼", (150, 70, 60, 60, 100, 80, 70, 70, 140, 80, 70, 70, 110, 60, 50, 50)),
    ("shy", "害羞", (180, 100, 80, 80, 130, 90, 80, 80, 120, 90, 80, 80, 140, 70, 70, 70)),
    ("ok", "好", (180, 90, 80, 70, 130, 90, 70, 70, 110, 70, 70, 70, 100, 60, 60, 60)),
    ("salute", "敬礼", (210, 90, 80, 70, 120, 80, 70, 70, 120, 80, 70, 70, 100, 60, 50, 50)),
    ("shush", "嘘", (210, 100, 90, 80, 170, 100, 80, 80, 120, 90, 80, 80, 110, 70, 60, 60)),
    ("standby", "待机", (
        300, 160, 150, 150, 140, 130,
        170, 130, 120, 110, 100, 100,
        260, 110, 100, 100, 120, 140,
        200, 150, 150, 160, 170, 180,
    )),
)

FRAME_TIMES = {name: times for name, label, times in _CLIPS}
# Preserve the five-field interface used by the demo and existing callers.
EXPRESSIONS = tuple((name, label, len(times), times[0], True) for name, label, times in _CLIPS)


def key_order(name):
    # Open-eyed rest on startup, immediately recognizable accent for a reaction cue.
    return (0, 1, 2, 3) if name in ("idle", "standby") else (2, 3, 0, 1)


def tour_hold_ms(name):
    return max(2800, sum(FRAME_TIMES[name]))


def frame_count():
    return sum(item[2] for item in EXPRESSIONS)


def start_of(name):
    start = 0
    for item in EXPRESSIONS:
        if item[0] == name:
            return start
        start += item[2]
    return None
