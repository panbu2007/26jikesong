"""Play 128x64 Taffy expression frames from taffy_frames.bin into a framebuffer."""
import framebuf
import time

from taffy_catalog import EXPRESSIONS, FRAME_BYTES, HEIGHT, WIDTH


class TaffyFace:
    def __init__(self, path="taffy_frames.bin"):
        self.path = path
        self._fh = open(path, "rb")
        self._buf = bytearray(FRAME_BYTES)
        self._index = -1
        self.name = None
        self.label = ""
        self.start = 0
        self.count = 1
        self.interval = 120
        self.loop = True
        self.frame = 0
        self._last = time.ticks_ms()
        self._acc = 0
        self.set("idle")

    def set(self, name):
        start = 0
        for item in EXPRESSIONS:
            expr, label, count, interval, loop = item
            if expr == name:
                self.name = expr
                self.label = label
                self.start = start
                self.count = count
                self.interval = interval
                self.loop = loop
                self.frame = 0
                self._acc = 0
                self._last = time.ticks_ms()
                self._index = -1
                return True
            start += count
        return False

    def _advance(self):
        now = time.ticks_ms()
        dt = time.ticks_diff(now, self._last)
        self._last = now
        if dt < 0 or dt > 800:
            dt = 0
        self._acc += dt
        step = self.interval if self.interval > 0 else 1
        while self._acc >= step:
            self._acc -= step
            nxt = self.frame + 1
            if nxt >= self.count:
                if self.loop:
                    nxt = 0
                else:
                    self.frame = self.count - 1
                    self._acc = 0
                    break
            self.frame = nxt

    def blit(self, fb, x=0, y=0):
        self._advance()
        idx = self.start + self.frame
        if idx != self._index:
            self._fh.seek(idx * FRAME_BYTES)
            got = self._fh.readinto(self._buf)
            if got != FRAME_BYTES:
                return False
            self._index = idx
        src = framebuf.FrameBuffer(self._buf, WIDTH, HEIGHT, framebuf.MONO_VLSB)
        fb.blit(src, x, y)
        return True
