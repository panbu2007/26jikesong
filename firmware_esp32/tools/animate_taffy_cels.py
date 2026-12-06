"""Build the OLED frames from the expression drawings and the native standby sprite."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from PIL import Image, ImageDraw

FIRMWARE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FIRMWARE))
import taffy_catalog as catalog

ART = FIRMWARE / "art" / "taffy"
KEYPOSES = ART / "keyposes"
GESTURES = ("ok", "salute", "shush")
WIDTH, HEIGHT, SCALE = catalog.WIDTH, catalog.HEIGHT, 5
HIGH_SIZE = (WIDTH * SCALE, HEIGHT * SCALE)
cv2.setNumThreads(1)
Y, X = np.mgrid[: HIGH_SIZE[1], : HIGH_SIZE[0]].astype(np.float32)
GRID = np.dstack((X, Y))
# Stabilize the cropped hem as the shoulders move above it.
HEM_WEIGHT = np.clip((62 * SCALE - Y) / (7 * SCALE), 0, 1)
# Timing within A→B, B→C, C→D, D→A. The strike moves quickly, the recoil is softer.
BREAKDOWNS = ((0.16, 0.40, 0.72), (0.24, 0.62, 0.86), (0.19, 0.48, 0.78), (0.25, 0.57, 0.83))


def gutter(counts):
    """Find the middle of the uninked strip, even on asymmetrically laid out sheets."""
    length = len(counts)
    lo, hi = round(length * 0.35), round(length * 0.65)
    possible = np.flatnonzero(counts[lo:hi] <= max(1, counts.max() * 0.002)) + lo
    if not possible.size:
        return int(counts[lo:hi].argmin()) + lo
    groups = np.split(possible, np.where(np.diff(possible) > 1)[0] + 1)
    group = min(groups, key=lambda run: abs((run[0] + run[-1]) / 2 - length / 2))
    return (int(group[0]) + int(group[-1]) + 1) // 2


def panels(sheet):
    cut = gutter((sheet > 100).sum(axis=1))
    for row in (sheet[:cut], sheet[cut:]):
        split = gutter((row > 100).sum(axis=0))
        for quadrant in (row[:, :split], row[:, split:]):
            ys, xs = np.where(quadrant > 100)
            yield quadrant[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]


def register(crop, layout):
    height, offset, baseline = layout
    full_h, full_w = crop.shape
    # The chest anchor is independent of how far a hand or lock of hair swings.
    coat = crop[round(full_h * 0.78) : round(full_h * 0.94)]
    chest = np.mean(np.quantile(np.where(coat > 110)[1], (0.12, 0.88)))
    anchor = 0.7 * chest + 0.3 * (full_w - 1) / 2
    # Trim the bottom of the cape to give the eyes and hands more real OLED pixels.
    crop = crop[: round(full_h * 0.91)]
    scale = height * SCALE / crop.shape[0]
    w, h = round(full_w * scale), height * SCALE
    x = round((WIDTH / 2 + offset) * SCALE - anchor * scale)
    y = baseline * SCALE - h
    if x < 0 or y < 0 or x + w > HIGH_SIZE[0] or y + h > HIGH_SIZE[1]:
        raise ValueError(f"Pose exceeds OLED drawing area at {(x, y, w, h)}")
    canvas = np.zeros((HIGH_SIZE[1], HIGH_SIZE[0]), np.uint8)
    canvas[y : y + h, x : x + w] = cv2.resize(crop, (w, h), interpolation=cv2.INTER_AREA)
    return canvas


def remap(image, coordinates):
    return cv2.remap(image, coordinates, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def gaussian_weights(points, controls):
    delta = points[..., None, :] - controls
    return np.exp(-np.sum(delta * delta, axis=-1) / (2 * 14**2))


def guide_flow(source, target):
    # Local motion with overlapping influence for lenses, eyes, mouth, clasp and hands.
    controls = np.asarray(source, np.float32)
    weights = gaussian_weights(controls, controls)
    weights.flat[:: len(controls) + 1] += 0.10
    offsets = np.linalg.solve(weights, target - controls)
    # Solve at the board grid, then interpolate the smooth displacement at ink resolution.
    small = GRID[SCALE // 2 :: SCALE, SCALE // 2 :: SCALE] / SCALE
    displacement = gaussian_weights(small, controls) @ offsets
    return cv2.resize(displacement * SCALE, HIGH_SIZE, interpolation=cv2.INTER_CUBIC)


def flow(source, target, landmarks, next_landmarks):
    initial = guide_flow(landmarks, next_landmarks)
    aligned = remap(target, GRID + initial)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    dis.setFinestScale(1)
    dis.setPatchSize(12)
    dis.setPatchStride(5)
    dis.setGradientDescentIterations(25)
    residual = dis.calc(source, aligned, None)
    refined = residual + remap(initial, GRID + residual)
    result = 0.65 * refined + 0.35 * initial
    result[:, :, 1] *= HEM_WEIGHT
    return result


def signed_distance(image):
    white = np.uint8(image > 126)
    inside = cv2.distanceTransform(white, cv2.DIST_L2, 5)
    outside = cv2.distanceTransform(1 - white, cv2.DIST_L2, 5)
    return np.clip(inside - outside, -3 * SCALE, 3 * SCALE)


def inverse_map(displacement, t):
    pos = GRID - displacement * t
    for _ in range(3):
        pos = 0.25 * pos + 0.75 * (GRID - t * remap(displacement, pos))
    return pos


def inbetween(da, db, forward, back, t):
    left = remap(da, inverse_map(forward, t))
    right = remap(db, inverse_map(back, 1 - t))
    # Where drawings occlude one another, keep one complete drawing on the exposure.
    # Only average matching contours. This keeps the eye visible as the arm passes it.
    primary, other = (left, right) if t < 0.5 else (right, left)
    agreement = np.clip(1 - np.abs(other - primary) / (1.6 * SCALE), 0, 1)
    distance = primary + min(t, 1 - t) * agreement * (other - primary)
    return np.uint8(np.clip(distance * 0.6 + 0.5, 0, 1) * 255)


def oled_size(image):
    return cv2.resize(image, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA).astype(np.float32)


def native_ink(image, name):
    coverage = oled_size(image)
    surround = cv2.GaussianBlur(coverage, (0, 0), 1.6)
    # A dark line in pale hair needs one dark pixel. A small catchlight in a dark
    # iris needs the opposite treatment. Do both locally before committing to one bit.
    medium = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    bold = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    thin_ink = oled_size(cv2.erode(image, medium))
    thick_ink = oled_size(cv2.erode(image, bold))
    # Fine coils need more white between two neighboring turns than the broad hair locks.
    strength = 0.40 if name == "dizzy" else 0.80
    darker = thin_ink * (1 - strength) + thick_ink * strength
    highlights = oled_size(cv2.dilate(image, medium))
    ink = coverage - (coverage - darker) * np.clip((surround - 60) / 115, 0, 1)
    ink += (highlights - coverage) * np.clip((170 - surround) / 115, 0, 1) * 0.75
    threshold = 119 + (surround - 125) * 0.20
    return Image.fromarray(np.uint8(ink >= threshold) * 255).convert("1", dither=Image.Dither.NONE)


def lift_component(drawing, regions, near, widths, heights, paper):
    """Lift a piece of original ink for which the board needs a pixel-grid drawing."""
    _, labels, stats, centers = regions
    w, h = stats[:, 2] / SCALE, stats[:, 3] / SCALE
    eligible = np.flatnonzero((w >= widths[0]) & (w <= widths[1]) & (h >= heights[0]) & (h <= heights[1]))
    offsets = centers[eligible] / SCALE - near
    idx = eligible[np.sum(offsets * offsets, axis=1).argmin()]
    center = centers[idx] / SCALE
    if np.linalg.norm(center - near) > 7:
        raise ValueError(f"Cannot locate ink near {near}")
    mask = cv2.dilate(np.uint8(labels == idx), np.ones((3, 3), np.uint8))
    drawing[mask != 0] = paper
    return center


def detail_layer(name, key, original, registration):
    drawing = original.copy()
    black = cv2.connectedComponentsWithStats(np.uint8(original < 125), 8)
    left, right = (np.asarray(registration[part][key]) for part in ("left_lens", "right_lens"))
    marks = {"slope": float((right[1] - left[1]) / (right[0] - left[0]))}
    heart = lift_component(drawing, black, (left + right) / 2 + [0, 8.5], (3.2, 7), (2.5, 6), 255)
    marks["heart"] = heart
    if name != "cry":  # The crying model sheet has a single heart without the separate dot.
        # Some sheets give the heart a second glint. Keep its original position.
        _, _, stats, centers = black
        distance = np.linalg.norm(centers / SCALE - (heart + [4, 0]), axis=1)
        idx = distance.argmin()
        if distance[idx] < 2.8 and 0.7 <= stats[idx, 2] / SCALE <= 2.9:
            marks["dot"] = lift_component(drawing, black, centers[idx] / SCALE, (0.6, 3), (0.6, 3), 255)
    if name == "smile":
        marks["grin"] = lift_component(drawing, black, registration["mouth"][key], (6, 15), (2.5, 8), 255)
    if name == "love" and key in (2, 3):
        white = cv2.connectedComponentsWithStats(np.uint8(original > 125), 8)
        for part in ("left_eye", "right_eye"):
            marks[part] = lift_component(drawing, white, registration[part][key], (4, 8), (4, 8), 0)
    if name in ("ok", "shush") and key in (2, 3):
        marks["ring" if name == "ok" else "lips"] = np.asarray(registration["fingertip"][key])
    return drawing, marks


def finish_pixels(image, name, marks, displacement=None, amount=0):
    frame = native_ink(image, name)
    draw = ImageDraw.Draw(frame)

    def position(point):
        if displacement is not None:
            sx, sy = np.rint(point * SCALE).astype(int)
            point = point + displacement[sy, sx] * (amount / SCALE)
        return tuple(np.floor(point).astype(int))

    for part, point in marks.items():
        if part == "slope":
            continue
        x, y = position(point)
        if part == "heart":
            for dx, dy in (
                (-1, -1),
                (1, -1),
                (-2, 0),
                (-1, 0),
                (0, 0),
                (1, 0),
                (2, 0),
                (-1, 1),
                (0, 1),
                (1, 1),
                (0, 2),
            ):
                draw.point((x + dx, y + dy), fill=0)
        elif part == "dot":
            draw.point((x, y), fill=0)
        elif part == "grin":
            # Keep three separate white teeth at every head angle and exposure.
            for dx in range(-5, 6):
                edge = abs(dx)
                top = y - 2 + round(dx * np.clip(marks["slope"], -0.3, 0.3))
                depth = min(4, 6 - edge) if edge < 5 else 1
                draw.line((x + dx, top, x + dx, top + depth), fill=0)
                if edge < 5 and dx not in (-2, 2):
                    draw.line((x + dx, top + 1, x + dx, top + depth - 1), fill=255)
        elif part in ("left_eye", "right_eye"):
            # The pinpoint tips make the star distinct from the usual round catchlight.
            draw.line((x - 2, y, x + 2, y), fill=255)
            draw.line((x, y - 2, x, y + 2), fill=255)
            draw.line((x - 1, y + 1, x + 1, y + 1), fill=255)
        elif part == "ring":
            # At this scale one missing white pixel joins the OK hole to the hair shadow.
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=255)
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=0)
        elif part == "lips":
            draw.line((x - 4, y + 1, x - 2, y + 1), fill=0)
            draw.line((x + 2, y + 1, x + 4, y + 1), fill=0)
    return frame


def returning_hand(keys, tracks, registration):
    """Lower through the drawn cheek-height hand with the head on its return arc."""
    names = [part for part in registration if part != "layout"]
    head = [names.index(part) for part in ("left_lens", "right_lens", "left_eye", "right_eye", "clasp")]
    original = tracks[head, 1]
    target = (tracks[head, 3] + tracks[head, 0]) / 2
    src = original - original.mean(axis=0)
    dst = target - target.mean(axis=0)
    # One uniform scale and rotation preserves the new drawing's finger shapes.
    norm = np.sum(src * src)
    cosine = np.sum(src * dst) / norm
    sine = np.sum(src[:, 0] * dst[:, 1] - src[:, 1] * dst[:, 0]) / norm
    rotation = np.array([[cosine, -sine], [sine, cosine]])
    shift = target.mean(axis=0) - rotation @ original.mean(axis=0)
    transform = np.column_stack((rotation, shift * SCALE))
    inverse = cv2.invertAffineTransform(transform)
    uv = GRID @ inverse[:, :2].T + inverse[:, 2]
    uv[:, :, 1] = Y + (uv[:, :, 1] - Y) * HEM_WEIGHT
    keys.append(remap(keys[1], np.float32(uv)))
    points = tracks[:, 1] @ rotation.T + shift
    for part, point in zip(names, points):
        registration[part].append(point.tolist())
    return np.concatenate((tracks, points[:, None, :]), axis=1)


def render(name, registration):
    with Image.open(KEYPOSES / (name + ".png")) as source:
        sheet = np.asarray(source.convert("L"))
    keys = [register(im, layout) for im, layout in zip(panels(sheet), registration["layout"])]
    tracks = np.asarray([coords for part, coords in registration.items() if part != "layout"], np.float32)
    if name in GESTURES:
        registration = {part: list(values) for part, values in registration.items()}
        tracks = returning_hand(keys, tracks, registration)
    layers = [detail_layer(name, i, im, registration) for i, im in enumerate(keys)]
    shapes = [signed_distance(im) for im, marks in layers]

    def breakdowns(i, j, moments):
        forward = flow(keys[i], keys[j], tracks[:, i], tracks[:, j])
        backward = flow(keys[j], keys[i], tracks[:, j], tracks[:, i])
        for t in moments:
            intermediate = inbetween(shapes[i], shapes[j], forward, backward, t)
            key, motion, progress = (i, forward, t) if t < 0.5 else (j, backward, 1 - t)
            yield finish_pixels(intermediate, name, layers[key][1], motion, progress)

    for i in catalog.key_order(name):
        yield finish_pixels(layers[i][0], name, layers[i][1])
        if i == 3 and name in GESTURES:
            yield from breakdowns(3, 4, (0.45,))
            yield finish_pixels(layers[4][0], name, layers[4][1])
            yield from breakdowns(4, 0, (0.55,))
        else:
            yield from breakdowns(i, (i + 1) % 4, BREAKDOWNS[i])


def breathing_frames():
    with Image.open(KEYPOSES / "standby.png") as source:
        if source.size != (WIDTH, HEIGHT) or source.mode != "1":
            raise ValueError("standby.png must be a 128×64 one-bit drawing")
        pixels = np.array(source)

    # Keep the face and collar rigid. Only the short gaps at the neck and hem flex.
    chin, collar_top, collar_bottom, hem = 49, 53, 57, 60
    anchors = (0, chin, collar_top, collar_bottom, hem, HEIGHT - 1)
    rows = np.arange(HEIGHT)
    # The shoulders rise just before the head and settle first on the exhale.
    for head, shoulders in ((0, 0), (0, -1), (-1, -1), (-1, 0), (0, 0), (0, 1), (1, 1), (1, 0)):
        moved = (head, chin + head, collar_top + shoulders, collar_bottom + shoulders, hem, HEIGHT - 1)
        source_rows = np.rint(np.interp(rows, moved, anchors)).astype(int)
        yield Image.fromarray(pixels[source_rows])


def redraw(names=None):
    registrations = json.loads((KEYPOSES / "registration.json").read_text(encoding="utf-8"))
    if names is None:
        names = catalog.FRAME_TIMES
    with TemporaryDirectory(dir=ART) as staging:
        stage = Path(staging)
        for name in names:
            images = list(breathing_frames() if name == "standby" else render(name, registrations[name]))
            if len(images) != len(catalog.FRAME_TIMES[name]):
                raise ValueError(f"{name} drawing count does not match its frame timings")
            (stage / name).mkdir()
            for index, image in enumerate(images):
                image.save(stage / name / f"{index:02}.png")
        for clip in stage.iterdir():
            dest = ART / "frames" / clip.name
            dest.mkdir(exist_ok=True, parents=True)
            for frame in clip.iterdir():
                frame.replace(dest / frame.name)


if __name__ == "__main__":
    redraw()
