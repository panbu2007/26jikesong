"""Pack the editable native PNGs into the ESP32 blob and matching GIF previews.

Run as-is to keep hand edits. Pass --redraw to recreate the PNGs from the
pose sheets and the native standby sprite first. Both work offline.
"""

import argparse
import json
import sys
from bisect import bisect_right
from html import escape
from itertools import accumulate
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageSequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import taffy_catalog as catalog

ART = ROOT / "art" / "taffy"
PREVIEW = ROOT / "preview"
SIZE = (catalog.WIDTH, catalog.HEIGHT)
GESTURES = ("ok", "salute", "shush")
LABELS = {item[0]: item[1] for item in catalog.EXPRESSIONS}


def read_frames(name, count):
    folder = ART / "frames" / name
    paths = [folder / f"{i:02}.png" for i in range(count)]
    if sorted(folder.glob("*.png")) != paths:
        raise ValueError(f"{folder} needs frames 00.png through {count - 1:02}.png")
    images = []
    for path in paths:
        with Image.open(path) as source:
            if source.size != SIZE:
                raise ValueError(f"{path} must be 128×64")
            rgba = source.convert("RGBA")
            rgb = Image.new("RGB", SIZE)
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            mono = rgb.convert("1", dither=Image.Dither.NONE)
            if ImageChops.difference(rgb, mono.convert("RGB")).getbbox():
                raise ValueError(f"{path} contains colors outside the one-bit palette")
            if mono.getextrema() != (0, 255):
                raise ValueError(f"{path} contains no visible portrait")
            images.append(mono)
    return images


def pack_vlsb(im):
    pixels = im.load()
    raw = bytearray(catalog.FRAME_BYTES)
    for y in range(catalog.HEIGHT):
        page = (y // 8) * catalog.WIDTH
        bit = 1 << (y % 8)
        for x in range(catalog.WIDTH):
            if pixels[x, y]:
                raw[page + x] |= bit
    return raw


def preview_font(size):
    fonts = (
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    )
    for path in fonts:
        if Path(path).is_file():
            return ImageFont.truetype(path, size), True
    return ImageFont.load_default(), False


def label(name, cjk):
    return f"{LABELS[name]}  {name}" if cjk else name


def contact_sheet(path, cells, cols):
    scale = 3
    w, h = (n * scale for n in SIZE)
    pad, caption = 12, 30
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new("RGB", (pad + cols * (w + pad), pad + rows * (h + caption + pad)), "#21232b")
    draw = ImageDraw.Draw(sheet)
    font, cjk = preview_font(17)
    for i, (name, im, suffix) in enumerate(cells):
        x = pad + i % cols * (w + pad)
        y = pad + i // cols * (h + caption + pad)
        sheet.paste(im.resize((w, h), Image.Resampling.NEAREST), (x, y))
        draw.text((x, y + h + 3), label(name, cjk) + suffix, font=font, fill="#f2eff3")
    sheet.save(path)


def concept_comparison(path, frames):
    font, cjk = preview_font(19)
    pad, w, top = 12, 256, 218
    sheet = Image.new("RGB", (3 * (w + pad) + pad, top + 128 + 48), "#21232b")
    draw = ImageDraw.Draw(sheet)
    for i, name in enumerate(GESTURES):
        x = pad + i * (w + pad)
        with Image.open(ART / "concepts" / (name + ".png")) as src:
            im = src.convert("RGBA")
            im.thumbnail((w - 4, top - 8), Image.Resampling.LANCZOS)
            sheet.paste(im, (x + (w - im.width) // 2, top - im.height - 4), im)
        pixels = frames[name][0].resize((w, 128), Image.Resampling.NEAREST)
        sheet.paste(pixels, (x, top))
        draw.text((x, top + 134), label(name, cjk), fill="#f2eff3", font=font)
    sheet.save(path)


def timed_clip(path, scale):
    frames, durations = [], []
    with Image.open(path) as source:
        for frame in ImageSequence.Iterator(source):
            if frame.size != SIZE:
                raise ValueError(f"Expected a native 128×64 clip at {path}")
            frames.append(
                frame.convert("L").resize((SIZE[0] * scale, SIZE[1] * scale), Image.Resampling.NEAREST)
            )
            durations.append(frame.info["duration"])
    return frames, list(accumulate(durations))


def moving_grid(path, titles, rows, scale, length_ms):
    """Compare versions against the same clock while retaining each clip's own timing."""
    font, _ = preview_font(18)
    w, h = SIZE[0] * scale, SIZE[1] * scale
    gap, heading = 8, 38
    gutter = 36 if any(label for label, clips in rows) else gap
    board = Image.new("L", (gutter + len(titles) * (w + gap), heading + len(rows) * (h + gap)), 29)
    pen = ImageDraw.Draw(board)
    for col, title in enumerate(titles):
        x = gutter + col * (w + gap) + w // 2
        pen.text((x, heading // 2), title, font=font, fill=245, anchor="mm")
    views = []
    for row, (label, clips) in enumerate(rows):
        y = heading + row * (h + gap)
        if label:
            pen.text((gutter // 2, y + h // 2), label, font=font, fill=235, anchor="mm")
        for col, clip in enumerate(clips):
            views.append(((gutter + col * (w + gap), y), *timed_clip(clip, scale)))
    screens = []
    for now in range(0, length_ms, 40):
        screen = board.copy()
        for xy, frames, ends in views:
            frame_number = bisect_right(ends, now % ends[-1])
            screen.paste(frames[frame_number], xy)
        screens.append(screen)
    screens[0].save(
        path, save_all=True, append_images=screens[1:], duration=40, disposal=1, loop=0, optimize=True
    )


def motion_previews(stage):
    _, cjk = preview_font(18)
    old = ART / "comparison"
    rows = []
    for name in ("smile", "cry", "dizzy"):
        file = name + ".gif"
        rows.append(
            (
                LABELS[name] if cjk else name,
                (old / "grok-099d6ac" / file, old / "previous" / file, stage / file),
            )
        )
    titles = ("Grok 原版", "上一版", "这次") if cjk else ("Grok", "Previous", "Current")
    moving_grid(stage / "motion-comparison.gif", titles, rows, scale=2, length_ms=4800)
    titles = ("好  ·  OK", "敬礼", "嘘  ·  donk") if cjk else ("OK", "Salute", "Shush")
    clips = [stage / (name + ".gif") for name in GESTURES]
    moving_grid(stage / "gesture-motion.gif", titles, [("", clips)], scale=3, length_ms=4800)


def update_gallery(path):
    html = (PREVIEW / "index.html").read_text(encoding="utf-8")
    buttons = []
    items = []
    for i, (name, title, _, _, _) in enumerate(catalog.EXPRESSIONS):
        buttons.append(f'<button type="button" data-i="{i}">{escape(title)}</button>')
        info = {"name": name, "label": title, "file": name + ".gif", "holdMs": catalog.tour_hold_ms(name)}
        items.append("  " + json.dumps(info, ensure_ascii=False))
    for begin, end, content in (
        ("<!-- buttons -->", "<!-- /buttons -->", "\n".join(buttons)),
        ("/* faces */", "/* /faces */", ",\n".join(items)),
    ):
        start = html.index(begin) + len(begin)
        stop = html.index(end, start)
        html = html[:start] + "\n" + content + "\n" + html[stop:]
    path.write_text(html, encoding="utf-8")


def animation_gif(path, images, times):
    images[0].save(
        path, save_all=True, append_images=images[1:], duration=list(times), loop=0, disposal=1, optimize=False
    )


def save_previews(stage, frames):
    for name, images in frames.items():
        animation_gif(stage / (name + ".gif"), images, catalog.FRAME_TIMES[name])
    large = [im.resize((SIZE[0] * 4, SIZE[1] * 4), Image.Resampling.NEAREST) for im in frames["standby"]]
    animation_gif(stage / "standby-4x.gif", large, catalog.FRAME_TIMES["standby"])
    poses = [(name, images[0], "") for name, images in frames.items()]
    contact_sheet(stage / "poses.png", poses, 4)
    contact_sheet(stage / "old-new-qa.png", [cell for cell in poses if cell[0] not in (*GESTURES, "standby")], 4)
    motion = []
    for name in ("smile", "cry", "idle", "wink"):
        order = catalog.key_order(name)
        for pose in range(4):
            i = 4 * order.index(pose)
            motion.append((name, frames[name][i], f"   {i:02}"))
    contact_sheet(stage / "existing-motion.png", motion, 4)
    concept_comparison(stage / "gesture-designs.png", frames)
    motion_previews(stage)
    update_gallery(stage / "index.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--redraw", action="store_true", help="replace the editable PNGs from the artwork")
    args = parser.parse_args()
    if args.redraw:
        from animate_taffy_cels import redraw

        redraw()

    frames = {name: read_frames(name, count) for name, _, count, _, _ in catalog.EXPRESSIONS}
    blob = b"".join(pack_vlsb(im) for images in frames.values() for im in images)
    if len(blob) != catalog.frame_count() * catalog.FRAME_BYTES:
        raise ValueError("Frame catalog and packed blob disagree")
    PREVIEW.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT) as temp:
        stage = Path(temp)
        save_previews(stage, frames)
        blob_path = stage / "taffy_frames.bin"
        blob_path.write_bytes(blob)
        for preview in stage.glob("*"):
            if preview != blob_path:
                preview.replace(PREVIEW / preview.name)
        blob_path.replace(ROOT / blob_path.name)
    print(f"{len(frames)} expressions, {catalog.frame_count()} frames, {len(blob)} bytes")


if __name__ == "__main__":
    main()
