"""Rebuild the expression and standby animations from their registered drawings."""

from animate_taffy_cels import GESTURES, KEYPOSES
from animate_taffy_cels import redraw as redraw_cels


def redraw():
    redraw_cels(p.stem for p in sorted(KEYPOSES.glob("*.png")) if p.stem not in GESTURES)


if __name__ == "__main__":
    redraw()
