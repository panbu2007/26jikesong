"""Turn Taffy reference stickers into 128x64 monochrome frames.

The color PNGs stay out of the repo. This script downloads the public
fan emotes, drops the red caption, and keeps the hair and the face as
1-bit blocks the OLED can blit. Run from anywhere:

    python3 firmware_esp32/tools/gen_taffy_frames.py
"""
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import taffy_catalog as catalog  # noqa: E402

W, H = catalog.WIDTH, catalog.HEIGHT
OUT = ROOT / "taffy_frames.bin"
PREVIEW = ROOT / "preview"
CACHE = Path("/tmp/taffy_ref")
SRC = "https://raw.githubusercontent.com/Small-tailqwq/2stabApe-emoji-for-waline/master/"

# Expression name -> sticker filename stem. Captions are stripped at convert time.
SOURCES = {
    "idle": "白白喵",
    "smile": "哈哈哈",
    "angry": "愤怒",
    "cry": "呜呜呜",
    "pout": "尴尬",
    "surprise": "震惊",
    "love": "星星眼",
    "dizzy": "晕了",
    "wink": "嘻嘻喵",
    "shy": "好热",
}

# One-pixel bob. The head is centered with a spare pixel so this does not clip.
SHIFTS = {
    "idle": ((0, 0), (0, 1), (0, 0), (0, -1)),
    "smile": ((0, 0), (0, -1), (0, 0), (0, 1)),
    "angry": ((-1, 0), (1, 0), (-1, 0), (1, 1)),
    "cry": ((0, 0), (0, 1), (0, 2), (0, 1)),
    "pout": ((0, 0), (0, 1), (0, 0), (0, -1)),
    "surprise": ((0, -1), (0, 0), (0, -1), (0, 0)),
    "love": ((0, 0), (0, -1), (0, 0), (0, 1)),
    "dizzy": ((-1, 0), (1, 0), (1, 1), (-1, 0)),
    "wink": ((0, 0), (0, 0), (0, 1), (0, 0)),
    "shy": ((0, 0), (1, 0), (0, 1), (-1, 0)),
}


class Frame:
    def __init__(self, image):
        self._image = image

    def image(self):
        return self._image

    def to_vlsb(self):
        raw = bytearray(W * H // 8)
        pix = self._image.load()
        for y in range(H):
            page = (y // 8) * W
            bit = 1 << (y % 8)
            for x in range(W):
                if pix[x, y]:
                    raw[page + x] |= bit
        return raw


def loose_red(r, g, b):
    return r > 165 and r > g + 35 and g < 175


def strict_red(r, g, b):
    return r > 210 and g < 120 and (r - g) > 90 and b < 170


def is_gray(r, g, b):
    return abs(r - g) < 18 and abs(g - b) < 18 and 20 < max(r, g, b) < 170


def fetch(stem):
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / ("%s.png" % stem)
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    path = urllib.parse.quote("永雏塔菲/永雏塔菲_%s.png" % stem)
    req = urllib.request.Request(SRC + path, headers={"User-Agent": "taffy-oled"})
    dest.write_bytes(urllib.request.urlopen(req, timeout=40).read())
    return dest


def erase_gray_title(im):
    """晕了 uses gray ink. Red-caption removal never sees it."""
    im = im.copy()
    w, h = im.size
    px = im.load()
    seed = Image.new("L", (w, h), 0)
    sp = seed.load()
    for y in range(int(h * 0.42)):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a > 80 and is_gray(r, g, b):
                sp[x, y] = 255
    near = seed.filter(ImageFilter.MaxFilter(5))
    np = near.load()
    for y in range(int(h * 0.46)):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 80:
                continue
            if sp[x, y] or (np[x, y] and min(r, g, b) > 245):
                px[x, y] = (0, 0, 0, 0)
    return im


def head_top(im, red_fn, dark_min=6, red_max=18):
    w, h = im.size
    px = im.load()
    for y in range(h):
        opaque = red = dark = 0
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 80:
                continue
            opaque += 1
            if red_fn(r, g, b):
                red += 1
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if lum < 95 and not is_gray(r, g, b):
                dark += 1
        if opaque > 50 and red < red_max and dark >= dark_min:
            return max(0, y - 2)
    return int(h * 0.28)


def drop_specks(white):
    """Remove the caption stroke and other flecks that are not the head."""
    w, h = white.size
    p = white.load()
    seen = bytearray(w * h)
    comps = []
    for y in range(h):
        for x in range(w):
            i = y * w + x
            if seen[i] or p[x, y] == 0:
                continue
            stack = [(x, y)]
            seen[i] = 1
            comp = []
            while stack:
                cx, cy = stack.pop()
                comp.append((cx, cy))
                for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                    if nx < 0 or ny < 0 or nx >= w or ny >= h:
                        continue
                    j = ny * w + nx
                    if seen[j] or p[nx, ny] == 0:
                        continue
                    seen[j] = 1
                    stack.append((nx, ny))
            comps.append(comp)
    if not comps:
        return white
    main = max(comps, key=len)
    main_top = min(y for _x, y in main)
    for comp in comps:
        if comp is main:
            continue
        bottom = max(y for _x, y in comp)
        if len(comp) < 40 or bottom <= main_top + 6:
            for x, y in comp:
                p[x, y] = 0
    return white


def convert(path, gray_title=False):
    im = Image.open(path).convert("RGBA")
    if gray_title:
        im = erase_gray_title(im)
    w, h = im.size
    top = head_top(im, loose_red)
    # A loose red test never clears on some pink stickers, so the crop
    # falls through to the feet. Strict red finds the hairline instead.
    if top > int(h * 0.45):
        top = head_top(im, strict_red, dark_min=8, red_max=14)
    px = im.load()
    white = Image.new("L", (w, h), 0)
    lines = Image.new("L", (w, h), 0)
    wp, lp = white.load(), lines.load()
    bottom = min(h - 1, top + int((h - top) * 0.82))
    for y in range(top, bottom):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 80:
                continue
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            rel = (y - top) / max(1, bottom - top)
            mouth = rel > 0.42 and r > 170 and r > g + 30 and g < 150
            if mouth or lum < 98:
                lp[x, y] = 255
            else:
                wp[x, y] = 255
    lines = lines.filter(ImageFilter.MaxFilter(3))
    lp = lines.load()
    for y in range(h):
        for x in range(w):
            if lp[x, y]:
                wp[x, y] = 0
    white = drop_specks(white)
    bbox = white.getbbox()
    if not bbox:
        raise RuntimeError("empty portrait %s" % path)
    crop = white.crop(bbox)
    cw, ch = crop.size
    scale = min(122 / cw, 60 / ch)
    nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
    small = crop.resize((nw, nh), Image.Resampling.BOX)
    bw = small.point(lambda v: 255 if v >= 90 else 0).convert("L")
    canvas = Image.new("L", (W, H), 0)
    canvas.paste(bw, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def shift(base, ox, oy):
    out = Image.new("L", (W, H), 0)
    out.paste(base, (ox, oy))
    return out


CLIPS = {
    "smile": Path("/tmp/taffy_vid/clip_a.mov"),
    "cry": Path("/tmp/taffy_vid/clip_b.mov"),
}


def _lum(r, g, b):
    return 0.299 * r + 0.587 * g + 0.114 * b


EMOJI_URL = {
    "ok": "https://cdn.jsdelivr.net/gh/hfg-gmuend/openmoji@15.0.0/color/618x618/1F44C.png",
    "salute": "https://cdn.jsdelivr.net/gh/hfg-gmuend/openmoji@15.0.0/color/618x618/1FAE1.png",
}
# Donk's shut-up still. The yellow caption sits under the player and is cropped off.
DONK_URL = "https://gengtu.net/i/memes/a1/c0/fc/f7/a1c0fcf7b2ea46f07c5508fdf65a4ed9.jpg"
REF = Path("/tmp/taffy_refemoji")
_GESTURE_BASE = {}


def fetch_ref(url, name):
    REF.mkdir(parents=True, exist_ok=True)
    dest = REF / name
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    req = urllib.request.Request(url, headers={"User-Agent": "taffy-oled"})
    dest.write_bytes(urllib.request.urlopen(req, timeout=40).read())
    return dest


def _down_masks(white, lines, line_frac):
    """Keep a cell black when the ink covers it, so eyes and mouths stay sharp."""
    w, h = white.size
    wp, lp = white.load(), lines.load()
    xs, ys = [], []
    for y in range(h):
        for x in range(w):
            if wp[x, y] or lp[x, y]:
                xs.append(x)
                ys.append(y)
    if not xs:
        return Image.new("L", (W, H), 0)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cw, ch = x1 - x0 + 1, y1 - y0 + 1
    scale = min(122 / cw, 60 / ch)
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))
    bw = Image.new("L", (nw, nh), 0)
    bp = bw.load()
    for oy in range(nh):
        sy0 = y0 + int(oy / scale)
        sy1 = min(y1 + 1, y0 + max(1, int((oy + 1) / scale)))
        for ox in range(nw):
            sx0 = x0 + int(ox / scale)
            sx1 = min(x1 + 1, x0 + max(1, int((ox + 1) / scale)))
            area = wn = ln = 0
            for yy in range(sy0, sy1):
                for xx in range(sx0, sx1):
                    area += 1
                    if wp[xx, yy]:
                        wn += 1
                    if lp[xx, yy]:
                        ln += 1
            if area and ln * 100 >= area * line_frac:
                bp[ox, oy] = 0
            elif area and wn * 100 >= area * 40:
                bp[ox, oy] = 255
    canvas = Image.new("L", (W, H), 0)
    canvas.paste(bw, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def emoji_oled(path):
    """Yellow emoji fill becomes white. The black outline stays, so it still reads."""
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    px = im.load()
    white = Image.new("L", (w, h), 0)
    lines = Image.new("L", (w, h), 0)
    wp, lp = white.load(), lines.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 40:
                continue
            if g > r + 30 and g > b + 20 and g > 80:
                continue
            level = _lum(r, g, b)
            if level < 70:
                lp[x, y] = 255
            else:
                wp[x, y] = 255
    lines = lines.filter(ImageFilter.MaxFilter(3))
    return _down_masks(white, lines, 6)


def _drop_specks(image, min_white, min_black):
    w, h = image.size
    p = image.load()

    def components(val):
        seen = bytearray(w * h)
        found = []
        for y in range(h):
            for x in range(w):
                i = y * w + x
                if seen[i] or p[x, y] != val:
                    continue
                stack = [(x, y)]
                seen[i] = 1
                comp = []
                while stack:
                    cx, cy = stack.pop()
                    comp.append((cx, cy))
                    for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                        if nx < 0 or ny < 0 or nx >= w or ny >= h:
                            continue
                        j = ny * w + nx
                        if seen[j] or p[nx, ny] != val:
                            continue
                        seen[j] = 1
                        stack.append((nx, ny))
                found.append(comp)
        return found

    whites = components(255)
    if whites:
        main = max(whites, key=len)
        for comp in whites:
            if comp is not main and len(comp) < min_white:
                for x, y in comp:
                    p[x, y] = 0
    blacks = components(0)
    if blacks:
        outside = max(blacks, key=len)
        for comp in blacks:
            if comp is not outside and len(comp) < min_black:
                for x, y in comp:
                    p[x, y] = 255
    return image


def donk_oled(path):
    """Head crop of the Donk shut-up still. Dark features are thickened before the shrink."""
    src = Image.open(path).convert("RGB")
    w, h = src.size
    px = src.load()
    cap = h
    for y in range(h - 1, int(h * 0.4), -1):
        yellow = 0
        for x in range(0, w, 2):
            r, g, b = px[x, y]
            if r > 200 and g > 160 and b < 80:
                yellow += 1
        if yellow > (w / 2) * 0.12:
            cap = y
    body = src.crop((270, 0, 590, min(cap, 230)))
    # The head sits in the left-center of that window.
    im = body.crop((50, 0, 220, 200))
    w, h = im.size
    px = im.load()
    white = Image.new("L", (w, h), 0)
    holes = Image.new("L", (w, h), 0)
    wp, hp = white.load(), holes.load()

    def cool_bg(r, g, b):
        level = _lum(r, g, b)
        if b > r + 10 and b > g and level < 160:
            return True
        return max(r, g, b) < 35

    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if cool_bg(r, g, b):
                continue
            if _lum(r, g, b) >= 55:
                wp[x, y] = 255
            else:
                hp[x, y] = 255
    near = white.filter(ImageFilter.MaxFilter(9))
    np = near.load()
    for y in range(h):
        for x in range(w):
            if hp[x, y] and not np[x, y]:
                hp[x, y] = 0
    thick = holes.filter(ImageFilter.MaxFilter(7))
    tp = thick.load()
    lines = Image.new("L", (w, h), 0)
    lp = lines.load()
    for y in range(h):
        for x in range(w):
            if tp[x, y] and np[x, y]:
                wp[x, y] = 0
                lp[x, y] = 255
    return _drop_specks(_down_masks(white, lines, 6), 30, 6)


def gesture_base(name):
    if name not in _GESTURE_BASE:
        if name == "shush":
            _GESTURE_BASE[name] = donk_oled(fetch_ref(DONK_URL, "donk.jpg"))
        else:
            _GESTURE_BASE[name] = emoji_oled(fetch_ref(EMOJI_URL[name], name + ".png"))
    return _GESTURE_BASE[name]


def draw_ok(i):
    return shift(gesture_base("ok"), 0, (0, -1, 0, 1)[i])


def draw_salute(i):
    return shift(gesture_base("salute"), 0, (0, -1, 0, 1)[i])


def draw_shush(i):
    return shift(gesture_base("shush"), 0, (0, -1, 0, 1)[i])


def gesture_frames(name):
    draw = {"ok": draw_ok, "salute": draw_salute, "shush": draw_shush}[name]
    return [draw(i) for i in range(4)]


def _clean_frames(folder):
    files = sorted(Path(folder).glob("f*.png"))
    clean = []
    for path in files:
        im = Image.open(path).convert("RGB")
        w, h = im.size
        px = im.load()
        bright = 0
        for x in range(w):
            for y in (0, 1, h - 1, h - 2):
                r, g, b = px[x, y]
                if r > 220 and g > 220 and b > 220:
                    bright += 1
        if bright > 40:
            break
        clean.append(path)
    return clean


def extract_clip(name):
    src = CLIPS[name]
    if not src.exists():
        raise RuntimeError("missing recording %s" % src)
    out = Path("/tmp/taffy_vid") / ("gen_" + name)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("f*.png"):
        old.unlink()
    fps = "8" if name == "smile" else "6"
    subprocess.check_call(
        ["ffmpeg", "-y", "-i", str(src), "-vf", "fps=" + fps, str(out / "f%02d.png")],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    clean = _clean_frames(out)
    if len(clean) < 4:
        raise RuntimeError("%s recording has no clean frames" % name)
    return clean


def _sample(paths, count):
    if len(paths) <= count:
        return list(paths)
    picked = []
    for i in range(count):
        picked.append(paths[int(round(i * (len(paths) - 1) / (count - 1)))])
    return picked


def _figure(path, kind):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    px = im.load()
    white = Image.new("L", (w, h), 0)
    lines = Image.new("L", (w, h), 0)
    wp, lp = white.load(), lines.load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            level = _lum(r, g, b)
            chrome = abs(r - g) < 14 and abs(g - b) < 14 and max(r, g, b) < 55
            blue = b > 80 and b > r + 22 and b > g + 8
            if chrome or blue:
                continue
            if kind == "cry" and y > 128 and level < 90:
                continue
            tear = kind == "cry" and b > r + 5 and g > r and 110 < level < 190 and y < 120
            mouth = r > 150 and g < 115 and r > g + 35 and level < 150
            dark = level < (72 if kind == "cry" else 96)
            if tear or mouth or dark:
                lp[x, y] = 255
            elif level > (125 if kind == "cry" else 118) or r > g + (15 if kind == "cry" else 18):
                wp[x, y] = 255
    near = white.filter(ImageFilter.MaxFilter(3 if kind == "cry" else 5))
    np = near.load()
    for y in range(h):
        for x in range(w):
            if lp[x, y] and not np[x, y]:
                lp[x, y] = 0
            elif lp[x, y]:
                wp[x, y] = 0
    bbox = white.getbbox()
    if not bbox:
        raise RuntimeError("empty %s" % path)
    x0, y0, x1, y1 = bbox
    if kind == "cry":
        # Thicken the eyes, tears and mouth, then keep those strokes when shrinking.
        y_cut = y0 + int((y1 - y0) * 0.82)
        for y in range(h):
            for x in range(w):
                if x < x0 or x > x1 or y < y0 or y > y_cut:
                    wp[x, y] = 0
                    lp[x, y] = 0
        lines = lines.filter(ImageFilter.MaxFilter(3))
        lp = lines.load()
        near = white.filter(ImageFilter.MaxFilter(3))
        np = near.load()
        for y in range(h):
            for x in range(w):
                if lp[x, y] and not np[x, y]:
                    lp[x, y] = 0
        return _down_masks(white, lines, 8)
    crop = white.crop((x0, y0, x1 + 1, y1 + 1))
    cw, ch = crop.size
    scale = min(122 / cw, 60 / ch)
    nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
    if kind == "smile":
        src = crop.load()
        bw = Image.new("L", (nw, nh), 0)
        bp = bw.load()
        for oy in range(nh):
            sy0 = int(oy / scale)
            sy1 = min(ch, max(sy0 + 1, int((oy + 1) / scale)))
            for ox in range(nw):
                sx0 = int(ox / scale)
                sx1 = min(cw, max(sx0 + 1, int((ox + 1) / scale)))
                area = wn = ln = 0
                for yy in range(sy0, sy1):
                    for xx in range(sx0, sx1):
                        area += 1
                        if src[xx, yy]:
                            wn += 1
                        else:
                            # punched lines are 0 inside the crop; count dark cells
                            # that sit inside the original line mask via the inverse:
                            # a 0 pixel inside the bbox is a line if any neighbor was white
                            pass
                # re-read lines from the punched white image: 0 can be bg or line.
                # Smile uses the pre-punch masks instead. Fall through below.
                if area and (area - wn) * 100 >= area * 18 and wn * 100 < area * 92:
                    bp[ox, oy] = 0
                elif area and wn * 100 >= area * 42:
                    bp[ox, oy] = 255
        # The block above treats every black pixel as a line, including background.
        # Rebuild smile from the unpunched masks so the blue margin stays off.
        return _smile_scaled(path)
    small = crop.resize((nw, nh), Image.Resampling.BOX)
    bw = small.point(lambda v: 255 if v >= 160 else 0)
    canvas = Image.new("L", (W, H), 0)
    canvas.paste(bw, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def _smile_scaled(path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    px = im.load()
    white = Image.new("L", (w, h), 0)
    lines = Image.new("L", (w, h), 0)
    wp, lp = white.load(), lines.load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            level = _lum(r, g, b)
            chrome = abs(r - g) < 14 and abs(g - b) < 14 and max(r, g, b) < 55
            blue = b > 80 and b > r + 22 and b > g + 8
            if chrome or blue:
                continue
            if level < 100 or (r > 150 and g < 120 and r > g + 30):
                lp[x, y] = 255
            elif level >= 130:
                wp[x, y] = 255
    near = white.filter(ImageFilter.MaxFilter(3))
    np = near.load()
    xs, ys = [], []
    for y in range(h):
        for x in range(w):
            if lp[x, y] and not np[x, y]:
                lp[x, y] = 0
    # One extra pixel of ink. Thin eyes and teeth were disappearing at 64 px.
    lines = lines.filter(ImageFilter.MaxFilter(3))
    lp = lines.load()
    xs, ys = [], []
    for y in range(h):
        for x in range(w):
            if lp[x, y] and not np[x, y]:
                lp[x, y] = 0
            if wp[x, y] or lp[x, y]:
                xs.append(x)
                ys.append(y)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cw, ch = x1 - x0 + 1, y1 - y0 + 1
    scale = min(122 / cw, 60 / ch)
    nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
    bw = Image.new("L", (nw, nh), 0)
    bp = bw.load()
    for oy in range(nh):
        sy0 = y0 + int(oy / scale)
        sy1 = min(y1 + 1, y0 + max(1, int((oy + 1) / scale)))
        for ox in range(nw):
            sx0 = x0 + int(ox / scale)
            sx1 = min(x1 + 1, x0 + max(1, int((ox + 1) / scale)))
            area = wn = ln = 0
            for yy in range(sy0, sy1):
                for xx in range(sx0, sx1):
                    area += 1
                    if wp[xx, yy]:
                        wn += 1
                    if lp[xx, yy]:
                        ln += 1
            if area and ln * 100 >= area * 4:
                bp[ox, oy] = 0
            elif area and wn * 100 >= area * 40:
                bp[ox, oy] = 255
    canvas = Image.new("L", (W, H), 0)
    canvas.paste(bw, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def clip_frames(name):
    count = 4 if name == "smile" else 8
    paths = _sample(extract_clip(name), count)
    if name == "smile":
        return [_smile_scaled(path) for path in paths]
    return [_figure(path, "cry") for path in paths]


def _pack(name, image):
    frame = Frame(image)
    raw = frame.to_vlsb()
    pix = image.load()
    lit = 0
    for y in range(H):
        for x in range(W):
            if pix[x, y]:
                lit += 1
    if not 800 < lit < 7200:
        raise RuntimeError("%s has %d lit pixels" % (name, lit))
    check = 0
    for y in range(H):
        page = (y // 8) * W
        bit = 1 << (y % 8)
        for x in range(W):
            on = 1 if raw[page + x] & bit else 0
            if on != (1 if pix[x, y] else 0):
                check += 1
    if check:
        raise RuntimeError("vlsb mismatch %d" % check)
    return frame


def render_expression(name):
    if name in ("ok", "salute", "shush"):
        images = gesture_frames(name)
    elif name in CLIPS:
        images = clip_frames(name)
    else:
        path = fetch(SOURCES[name])
        base = convert(path, gray_title=(name == "dizzy"))
        images = [shift(base, ox, oy) for ox, oy in SHIFTS[name]]
    return [_pack(name, image) for image in images]


def load_font(size):
    for path in (
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
    ):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size, index=0)
            except OSError:
                continue
    return ImageFont.load_default()


def _fill(page, start, end, body):
    a = page.index(start) + len(start)
    b = page.index(end, a)
    return page[:a] + body + page[b:]


def save_previews(frames):
    PREVIEW.mkdir(parents=True, exist_ok=True)
    scale = 4
    font = load_font(22)
    cols = 2
    cell_w, cell_h = W * scale, H * scale
    label_h, pad = 32, 10
    rows = (len(catalog.EXPRESSIONS) + 1) // cols
    sheet = Image.new(
        "RGB",
        (cols * (cell_w + pad) + pad, rows * (cell_h + label_h + pad) + pad),
        (17, 17, 17),
    )
    draw = ImageDraw.Draw(sheet)
    gifs = []
    for index, (name, label, count, interval, _loop) in enumerate(catalog.EXPRESSIONS):
        images = [frames[name][n].image() for n in range(count)]
        key = images[0]
        r, c = divmod(index, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + label_h + pad)
        sheet.paste(key.resize((cell_w, cell_h), Image.Resampling.NEAREST), (x, y))
        draw.text((x, y + cell_h + 4), "%s  %s" % (label, name), fill=(245, 245, 245), font=font)
        big = [im.resize((cell_w, cell_h), Image.Resampling.NEAREST) for im in images]
        gif_name = "%s.gif" % name
        big[0].save(
            PREVIEW / gif_name,
            save_all=True,
            append_images=big[1:],
            duration=interval,
            loop=0,
            disposal=2,
        )
        gifs.append((gif_name, label, name))
    sheet.save(PREVIEW / "poses.png")
    buttons = "\n".join(
        '<button type="button" data-i="%d">%s</button>' % (i, label)
        for i, (_src, label, _name) in enumerate(gifs)
    )
    data = ",\n".join(
        '  {name:"%s",label:"%s",file:"%s"}' % (name, label, src)
        for src, label, name in gifs
    )
    page_path = PREVIEW / "index.html"
    page = page_path.read_text(encoding="utf-8")
    page = _fill(page, "<!-- buttons -->", "<!-- /buttons -->", "\n" + buttons + "\n")
    page = _fill(page, "/* faces */", "/* /faces */", "\n" + data + "\n")
    page_path.write_text(page, encoding="utf-8")


def main():
    blob = bytearray()
    frames = {}
    for name, _label, count, _interval, _loop in catalog.EXPRESSIONS:
        frames[name] = render_expression(name)
        if len(frames[name]) != count:
            raise RuntimeError("%s frame count" % name)
        for frame in frames[name]:
            blob.extend(frame.to_vlsb())
    expected = catalog.frame_count() * catalog.FRAME_BYTES
    if len(blob) != expected:
        raise RuntimeError("size %d != %d" % (len(blob), expected))
    OUT.write_bytes(blob)
    save_previews(frames)
    print("wrote %s (%d frames, %d bytes)" % (OUT.name, catalog.frame_count(), len(blob)))
    print("preview %s" % (PREVIEW / "index.html"))


if __name__ == "__main__":
    main()
