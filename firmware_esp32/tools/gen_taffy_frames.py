"""Draw 128x64 expression frames for the OLED.

The screen is short, so the face fills it. Hair is only a shallow fringe.
Eyes, brows, mouth, tears, and the anger mark carry the expression.
Pixels are original, not a trace of an official emote sheet.

Run from anywhere:
    python3 firmware_esp32/tools/gen_taffy_frames.py
"""
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import taffy_catalog as catalog  # noqa: E402

W, H = catalog.WIDTH, catalog.HEIGHT
CX, CY = 64, 33
OUT = ROOT / "taffy_frames.bin"
PREVIEW = ROOT / "preview"

HEART = (
    ".##.##.",
    "#######",
    "#######",
    ".#####.",
    "..###..",
    "...#...",
)
DROP = (
    "..#..",
    ".###.",
    "#####",
    "#####",
    ".###.",
    "..#..",
)


def rad(deg):
    return deg * math.pi / 180.0


class Pix:
    def __init__(self):
        self.buf = bytearray(W * H)
        self.ox = 0
        self.oy = 0

    def origin(self, ox, oy):
        self.ox = ox
        self.oy = oy

    def pset(self, x, y, color):
        x = int(x) + self.ox
        y = int(y) + self.oy
        if 0 <= x < W and 0 <= y < H:
            self.buf[y * W + x] = 1 if color else 0

    def hline(self, x0, x1, y, color):
        if x0 > x1:
            x0, x1 = x1, x0
        for x in range(int(x0), int(x1) + 1):
            self.pset(x, y, color)

    def fill_rect(self, x, y, w, h, color):
        for yy in range(int(y), int(y + h)):
            self.hline(x, x + w - 1, yy, color)

    def ellipse(self, cx, cy, rx, ry, color):
        rx, ry = int(rx), int(ry)
        if rx < 0 or ry < 0:
            return
        if rx == 0 or ry == 0:
            self.pset(cx, cy, color)
            return
        for y in range(cy - ry, cy + ry + 1):
            dy = (y - cy) / ry
            inside = 1 - dy * dy
            if inside < 0:
                continue
            dx = int(rx * math.sqrt(inside))
            self.hline(cx - dx, cx + dx, y, color)

    def line(self, x0, y0, x1, y1, color=1, thick=1):
        x0, y0, x1, y1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx - dy
        while True:
            for t in range(thick):
                self.pset(x0, y0 + t - thick // 2, color)
                self.pset(x0 + t - thick // 2, y0, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    def arc(self, cx, cy, rx, ry, a0, a1, color=0, thick=2):
        steps = max(8, int((rx + ry) * abs(a1 - a0)))
        pts = []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], color, thick)

    def polygon(self, pts, color):
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0, y1 = int(math.floor(min(ys))), int(math.ceil(max(ys)))
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if y1 == y2 or not (min(y1, y2) <= y < max(y1, y2)):
                    continue
                xs.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.hline(int(round(xs[i])), int(round(xs[i + 1])), y, color)

    def stamp(self, art, x, y, color):
        for iy, row in enumerate(art):
            for ix, ch in enumerate(row):
                if ch == "#":
                    self.pset(x + ix, y + iy, color)

    def to_vlsb(self):
        raw = bytearray(W * H // 8)
        for y in range(H):
            row = y * W
            page = (y // 8) * W
            bit = 1 << (y % 8)
            for x in range(W):
                if self.buf[row + x]:
                    raw[page + x] |= bit
        return raw

    def image(self):
        im = Image.new("1", (W, H), 0)
        im.putdata([255 if p else 0 for p in self.buf])
        return im.convert("L")


class Pose:
    def __init__(self):
        self.ox = 0
        self.oy = 0
        self.eye = "open"
        self.gaze = 0
        self.brow = "soft"
        self.mouth = "soft"
        self.blush = False
        self.tear = 0
        self.anger = 0
        self.hearts = 0
        self.sweat = 0
        self.phase = 0


def build_pose(name, i, count):
    p = Pose()
    p.phase = i
    if name == "idle":
        eyes = ("open",) * 8 + ("half", "blink", "blink", "half")
        bob = (0, 0, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0)
        p.eye, p.oy = eyes[i], bob[i]
        p.brow, p.mouth = "soft", "soft"
    elif name == "smile":
        p.eye, p.brow, p.mouth = "happy", "none", "grin"
        p.oy = (0, -1, -2, -2, -1, 0, 1, 0)[i]
        p.blush = True
        p.hearts = 1 if 2 <= i <= 5 else 0
    elif name == "angry":
        p.eye, p.brow = "angry", "angry"
        p.mouth = "frown"
        p.oy = 1 if i % 2 else 0
        p.ox = (-2, -1, 2, 1, -2, 1, 2, 0)[i]
        p.anger = 0 if i == 0 else (1 if i < 3 else 2)
    elif name == "cry":
        p.eye, p.brow = "sad", "sad"
        p.mouth = "wail" if i % 2 == 0 else "frown"
        p.oy = i % 2
        p.tear = 6 + (i * 3) % 14
        p.hearts = 0
    elif name == "pout":
        p.eye, p.brow, p.mouth = "open", "sad", "pout"
        p.gaze = -1
        p.blush = True
        p.tear = 5
        p.sweat = 2 + (i % 5)
        p.ox = -1
    elif name == "surprise":
        popped = i >= 2
        p.eye = "surprise" if popped else "open"
        p.mouth = "o" if popped else "soft"
        p.brow = "up" if popped else "soft"
        p.oy = -2 if i in (2, 3) else (-1 if popped else 0)
    elif name == "love":
        p.eye, p.brow, p.mouth = "heart", "none", "grin"
        p.blush = True
        p.hearts = 2
        p.oy = (0, -1, 0, 1, 0, -1, 0, 1)[i]
    elif name == "dizzy":
        p.eye, p.brow, p.mouth = "spiral", "none", "wavy"
        p.ox = (0, 2, 3, 2, 0, -2, -3, -2)[i]
        p.oy = 1 if i % 2 else 0
    elif name == "wink":
        cycle = ("open", "half", "wink", "wink", "wink", "wink", "wink", "half", "open", "open")
        p.eye = cycle[i]
        p.mouth = "grin" if p.eye == "wink" else "soft"
        p.brow = "soft"
        p.blush = p.eye == "wink"
    elif name == "shy":
        p.eye, p.brow, p.mouth = "shy", "soft", "soft"
        p.gaze = 3
        p.blush = True
        p.sweat = 1 + i % 3
        p.ox = 1
    else:
        raise KeyError(name)
    if name != "wink":
        assert count == {
            "idle": 12, "smile": 8, "angry": 8, "cry": 10, "pout": 8,
            "surprise": 8, "love": 8, "dizzy": 8, "shy": 8,
        }[name]
    else:
        assert count == 10
    return p


def draw_face(cv):
    pts = []
    for step in range(36):
        a = rad(step * 10)
        s = math.sin(a)
        rx = 30 - (3 * s if s > 0 else 0)
        ry = 26
        pts.append((CX + rx * math.cos(a), CY - 1 + ry * s))
    cv.polygon(pts, 1)
    # A short fringe sits above the brows. The rest of the hair is left out
    # so the eyes and mouth can use the 64-pixel height.
    cv.line(CX - 14, 9, CX - 8, 12, 0, 2)
    cv.line(CX - 8, 12, CX - 2, 9, 0, 2)
    cv.line(CX - 2, 9, CX + 2, 12, 0, 2)
    cv.line(CX + 2, 12, CX + 8, 9, 0, 2)
    cv.line(CX + 8, 9, CX + 14, 12, 0, 2)


def draw_brow(cv, kind):
    y = 17
    if kind == "none":
        return
    if kind == "angry":
        cv.line(CX - 26, y - 3, CX - 8, y + 4, 0, 3)
        cv.line(CX + 8, y + 4, CX + 26, y - 3, 0, 3)
    elif kind == "sad":
        cv.line(CX - 26, y + 4, CX - 8, y - 2, 0, 3)
        cv.line(CX + 8, y - 2, CX + 26, y + 4, 0, 3)
    elif kind == "up":
        cv.line(CX - 24, y + 1, CX - 8, y - 4, 0, 2)
        cv.line(CX + 8, y - 4, CX + 24, y + 1, 0, 2)
    else:
        cv.arc(CX - 14, y + 4, 10, 4, rad(210), rad(330), 0, 2)
        cv.arc(CX + 14, y + 4, 10, 4, rad(210), rad(330), 0, 2)


def catchlight(cv, cx, cy, gaze):
    cv.fill_rect(cx - 5 + gaze, cy - 6, 4, 4, 1)
    cv.pset(cx + 3 + gaze, cy + 2, 1)
    cv.pset(cx + 4 + gaze, cy + 2, 1)
    cv.pset(cx + 3 + gaze, cy + 3, 1)


def blit_heart(cv, cx, cy, scale, color):
    for iy in range(-scale, scale + 1):
        for ix in range(-scale, scale + 1):
            x = ix / float(scale)
            y = -(iy / float(scale)) + 0.25
            a = x * x + y * y - 1
            if a * a * a - x * x * y * y * y <= 0:
                cv.pset(cx + ix, cy + iy, color)


def draw_eye(cv, cx, kind, gaze, phase, side=1):
    cy = 31
    if kind == "blink":
        cv.line(cx - 9, cy, cx + 9, cy, 0, 3)
        return
    if kind == "happy":
        cv.arc(cx, cy + 1, 10, 6, rad(205), rad(335), 0, 3)
        return
    if kind == "sad":
        cv.arc(cx, cy - 1, 10, 5, rad(20), rad(160), 0, 3)
        return
    if kind == "heart":
        blit_heart(cv, cx, cy + 1, 9, 0)
        return
    if kind == "spiral":
        cv.ellipse(cx, cy, 10, 10, 0)
        steps = 28
        for n in range(steps):
            t = n / float(steps - 1)
            angle = phase * 0.9 + t * 2.5 * math.pi
            radius = 1.2 + t * 7.6
            x = int(round(cx + radius * math.cos(angle)))
            y = int(round(cy + radius * math.sin(angle)))
            cv.pset(x, y, 1)
            cv.pset(x + 1, y, 1)
        return
    if kind == "surprise":
        cv.ellipse(cx, cy, 11, 12, 0)
        cv.fill_rect(cx - 6 + gaze, cy - 7, 5, 5, 1)
        cv.fill_rect(cx + 3, cy + 3, 2, 2, 1)
        return
    if kind == "angry":
        if side < 0:
            cv.line(cx - 10, cy - 3, cx + 9, cy + 3, 0, 4)
            cv.line(cx - 8, cy - 7, cx + 6, cy - 1, 0, 3)
        else:
            cv.line(cx - 9, cy + 3, cx + 10, cy - 3, 0, 4)
            cv.line(cx - 6, cy - 1, cx + 8, cy - 7, 0, 3)
        return
    cv.ellipse(cx, cy, 9, 11, 0)
    if kind == "half":
        cv.ellipse(cx, cy - 4, 12, 9, 1)
        cv.line(cx - 8, cy - 1, cx + 8, cy - 1, 0, 2)
    elif kind == "shy":
        cv.ellipse(cx, cy - 5, 12, 9, 1)
        cv.arc(cx, cy + 1, 9, 5, rad(205), rad(335), 0, 2)
    catchlight(cv, cx, cy + (3 if kind in ("shy", "half") else 0), gaze)


def draw_eyes(cv, pose):
    if pose.eye == "wink":
        draw_eye(cv, CX - 14, "happy", pose.gaze, pose.phase, -1)
        draw_eye(cv, CX + 14, "open", pose.gaze, pose.phase, 1)
        return
    for cx, side in ((CX - 14, -1), (CX + 14, 1)):
        draw_eye(cv, cx, pose.eye, pose.gaze, pose.phase, side)


def draw_mouth(cv, kind, phase):
    y = 50
    if kind == "grin":
        cv.arc(CX, y - 2, 12, 7, rad(24), rad(156), 0, 3)
    elif kind == "frown":
        cv.arc(CX, y + 4, 10, 5, rad(206), rad(334), 0, 3)
    elif kind == "pout":
        cv.arc(CX, y + 2, 5, 3, rad(214), rad(326), 0, 3)
    elif kind == "o":
        cv.ellipse(CX, y - 1, 5, 6, 0)
        cv.ellipse(CX, y - 1, 2, 3, 1)
    elif kind == "wail":
        cv.ellipse(CX, y, 6, 5, 0)
    elif kind == "wavy":
        prev = None
        for x in range(-9, 10):
            yy = y + int(round(math.sin((x + phase * 3) * 0.7) * 2))
            if prev:
                cv.line(prev[0], prev[1], CX + x, yy, 0, 2)
            prev = (CX + x, yy)
    else:
        cv.arc(CX, y - 1, 8, 4, rad(30), rad(150), 0, 2)


def draw_blush(cv):
    for side in (-1, 1):
        bx = CX + side * 22
        cv.fill_rect(bx - 4, 44, 9, 2, 0)
        cv.fill_rect(bx - 2, 47, 6, 2, 0)


def draw_cheek_tears(cv, length):
    if length <= 0:
        return
    for side, delay in ((-1, 0), (1, 5)):
        n = max(0, length - delay)
        if n <= 0:
            continue
        x = CX + side * 20
        cv.line(x, 40, x + side, 40 + n, 0, 2)
        cv.ellipse(x + side, 41 + n, 2, 2, 0)


def draw_fx(cv, pose):
    if pose.anger:
        x, y = 104, 14
        s = 3 + pose.anger * 2
        cv.line(x, y - s, x, y + s, 1, 2)
        cv.line(x - s, y, x + s, y, 1, 2)
        cv.line(x - s + 1, y - s + 1, x - 2, y - 2, 1, 1)
        cv.line(x + 2, y - 2, x + s - 1, y - s + 1, 1, 1)
        if pose.anger > 1:
            cv.line(x - s, y + 2, x - 2, y + s, 1, 1)
            cv.line(x + 2, y + s, x + s, y + 2, 1, 1)
    if pose.hearts:
        spots = ((8, 18), (108, 30)) if pose.hearts > 1 else ((100, 22),)
        shift = (pose.phase % 4) - 1
        for i, (x, y) in enumerate(spots):
            cv.stamp(HEART, x, y + shift * (1 if i == 0 else -1), 1)
    if pose.sweat:
        cv.stamp(DROP, 10, 12 + pose.sweat, 1)
    if pose.tear > 8:
        fall = (pose.phase * 5) % 28
        cv.stamp(DROP, 8, 30 + fall, 1)
        cv.stamp(DROP, 114, 18 + (fall + 12) % 26, 1)


def render(name, i, count):
    pose = build_pose(name, i, count)
    cv = Pix()
    cv.origin(pose.ox, pose.oy)
    draw_face(cv)
    draw_brow(cv, pose.brow)
    draw_eyes(cv, pose)
    draw_mouth(cv, pose.mouth, pose.phase)
    if pose.blush:
        draw_blush(cv)
    draw_cheek_tears(cv, pose.tear)
    cv.origin(0, 0)
    draw_fx(cv, pose)
    lit = sum(cv.buf)
    if not 700 < lit < 4200:
        raise RuntimeError("%s frame %d has %d lit pixels" % (name, i, lit))
    raw = cv.to_vlsb()
    check = 0
    for y in range(H):
        page = (y // 8) * W
        bit = 1 << (y % 8)
        row = y * W
        for x in range(W):
            on = 1 if raw[page + x] & bit else 0
            if on != cv.buf[row + x]:
                check += 1
    if check:
        raise RuntimeError("vlsb mismatch %d" % check)
    return cv, raw


def load_font(size):
    for path in (
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
    ):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def save_previews(frames):
    PREVIEW.mkdir(parents=True, exist_ok=True)
    scale = 4
    font = load_font(22)
    cols = 2
    cell_w, cell_h = W * scale, H * scale
    label_h, pad = 32, 10
    rows = (len(catalog.EXPRESSIONS) + 1) // cols
    sheet = Image.new("RGB", (cols * (cell_w + pad) + pad, rows * (cell_h + label_h + pad) + pad), (17, 17, 17))
    draw = ImageDraw.Draw(sheet)
    gifs = []
    for index, (name, label, count, interval, _loop) in enumerate(catalog.EXPRESSIONS):
        images = [frames[name][n].image() for n in range(count)]
        key = images[min(2, count - 1)]
        r, c = divmod(index, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + label_h + pad)
        sheet.paste(key.resize((cell_w, cell_h), Image.Resampling.NEAREST), (x, y))
        draw.text((x, y + cell_h + 4), "%s  %s" % (label, name), fill=(245, 245, 245), font=font)
        big = [im.resize((cell_w, cell_h), Image.Resampling.NEAREST) for im in images]
        gif_name = "%s.gif" % name
        big[0].save(PREVIEW / gif_name, save_all=True, append_images=big[1:], duration=interval, loop=0, disposal=2)
        gifs.append((gif_name, label, name))
    sheet.save(PREVIEW / "poses.png")
    cards = "\n".join(
        '<figure><img src="%s" alt="%s"><figcaption>%s · %s</figcaption></figure>' % (src, label, label, name)
        for src, label, name in gifs
    )
    html = """<!DOCTYPE html>
<meta charset="utf-8">
<title>塔菲 OLED 表情</title>
<style>
  body { margin: 0; background: #111; color: #f2f2f2; font-family: "PingFang SC", sans-serif; }
  h1 { font-size: 20px; font-weight: 600; padding: 20px 24px 0; }
  p { color: #aaa; padding: 0 24px 8px; }
  .grid { display: flex; flex-wrap: wrap; gap: 18px; padding: 8px 24px 32px; }
  figure { margin: 0; }
  img { width: 384px; height: 192px; background: #000; image-rendering: pixelated; border-radius: 8px; }
  figcaption { padding-top: 6px; font-size: 14px; }
</style>
<h1>塔菲 · 128×64 表情</h1>
<p>黑底白像素，和 OLED 上的点一致。每张图都在循环。</p>
<div class="grid">
%s
</div>
""" % cards
    (PREVIEW / "index.html").write_text(html, encoding="utf-8")


def main():
    blob = bytearray()
    frames = {}
    for name, _label, count, _interval, _loop in catalog.EXPRESSIONS:
        frames[name] = []
        for i in range(count):
            cv, raw = render(name, i, count)
            frames[name].append(cv)
            blob.extend(raw)
    expected = catalog.frame_count() * catalog.FRAME_BYTES
    if len(blob) != expected:
        raise RuntimeError("size %d != %d" % (len(blob), expected))
    OUT.write_bytes(blob)
    save_previews(frames)
    print("wrote %s (%d frames, %d bytes)" % (OUT.name, catalog.frame_count(), len(blob)))
    print("preview %s" % (PREVIEW / "index.html"))


if __name__ == "__main__":
    main()
