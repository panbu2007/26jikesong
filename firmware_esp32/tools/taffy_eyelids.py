"""Animate a slow blink by moving the upper and lower edges around the drawn iris."""

from typing import NamedTuple

import cv2
import numpy as np


class Eye(NamedTuple):
    ink: np.ndarray
    left: int
    right: int
    top: np.ndarray
    bottom: np.ndarray


def separate_eyes(drawing, outlines, scale):
    if not outlines:
        return drawing, ()
    skin = drawing.copy()
    eyes = []
    for polygon in outlines:
        region = np.zeros_like(drawing)
        points = np.rint(np.asarray(polygon) * scale).astype(np.int32)
        cv2.fillPoly(region, [points], 1)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(np.uint8((drawing < 128) & (region != 0)), 8)
        if count < 2:
            raise ValueError("Eye outline contains no ink")
        eye_label = 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
        edge = cv2.dilate(np.uint8(labels == eye_label), np.ones((3, 3), np.uint8))
        ink = np.where((edge != 0) & (region != 0), 255 - drawing, 0).astype(np.uint8)
        skin[ink != 0] = 255
        columns = np.flatnonzero(np.any(ink > 32, axis=0))
        if len(columns) < 2:
            raise ValueError("Eye outline is too narrow to interpolate")
        left, right = columns[0], columns[-1]
        visible = ink[:, left : right + 1] > 32
        top = visible.argmax(axis=0)
        bottom = visible.shape[0] - 1 - visible[::-1].argmax(axis=0)
        eyes.append(Eye(ink, left, right, top, bottom))
    return skin, eyes


def draw_eye(canvas, first, second, t):
    left = (1 - t) * first.left + t * second.left
    right = (1 - t) * first.right + t * second.right
    columns = np.arange(np.ceil(left), np.floor(right) + 1)
    u = (columns - left) / (right - left)

    def edges(eye):
        axis = np.linspace(0, 1, len(eye.top))
        return np.interp(u, axis, eye.top), np.interp(u, axis, eye.bottom)

    top_a, bottom_a = edges(first)
    top_b, bottom_b = edges(second)
    top = (1 - t) * top_a + t * top_b
    bottom = (1 - t) * bottom_a + t * bottom_b
    y0, y1 = int(np.floor(top.min())) - 1, int(np.ceil(bottom.max())) + 1
    rows = np.arange(y0, y1 + 1)[:, None]
    v = (rows - top) / np.maximum(bottom - top, 1)

    def sample(eye, upper, lower):
        x = np.broadcast_to(eye.left + u * (eye.right - eye.left), v.shape).astype(np.float32)
        y = (upper + (lower - upper) * v).astype(np.float32)
        return cv2.remap(eye.ink, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)

    # The more open drawing supplies the iris and its glint as the lids part.
    open_a = max(1, np.median(first.bottom - first.top))
    open_b = max(1, np.median(second.bottom - second.top))
    mix = t * open_b / ((1 - t) * open_a + t * open_b)
    ink = np.rint((1 - mix) * sample(first, top_a, bottom_a) + mix * sample(second, top_b, bottom_b))
    ink[(v < 0) | (v > 1)] = 0
    patch = canvas[y0 : y1 + 1, int(columns[0]) : int(columns[-1]) + 1]
    np.minimum(patch, 255 - ink.astype(np.uint8), out=patch)
