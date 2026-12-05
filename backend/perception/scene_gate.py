from time import monotonic

from ..schemas import Activity, TransitionMode

DWELL_SECONDS = {TransitionMode.DEMO_MODE: 3.5, TransitionMode.PROD_MODE: 35.0}


class SceneGate:
    def __init__(self):
        self.candidate: Activity | None = None
        self.since = 0.0

    def observe(self, candidate: Activity | None) -> None:
        if self.candidate != candidate:
            self.candidate, self.since = candidate, monotonic()

    def progress(self, mode: TransitionMode) -> float:
        if self.candidate is None:
            return 0.0
        return min(1.0, (monotonic() - self.since) / DWELL_SECONDS[mode])
