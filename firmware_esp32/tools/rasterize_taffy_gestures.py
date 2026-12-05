"""Rebuild the three Taffy hand animations from their registered drawings."""

from animate_taffy_cels import GESTURES
from animate_taffy_cels import redraw as redraw_cels


def redraw():
    redraw_cels(GESTURES)


if __name__ == "__main__":
    redraw()
