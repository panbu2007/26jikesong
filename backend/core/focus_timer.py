from math import ceil
from time import monotonic


class FocusTimer:
    def __init__(self):
        self.deadline: float | None = None
        self.duration = 0

    def start(self, seconds: int) -> None:
        if seconds <= 0:
            raise ValueError("计时长度须为正数")
        self.duration = seconds
        self.deadline = monotonic() + seconds

    def remaining(self) -> int | None:
        return None if self.deadline is None else max(0, ceil(self.deadline - monotonic()))

    def stop(self) -> None:
        self.deadline = None
