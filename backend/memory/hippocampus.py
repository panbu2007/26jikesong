"""Atomic single-process memory store. Factory data is always read-only."""
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..schemas import Activity, LightLevel, MemoryState, SoundTarget, TransitionMode


class Hippocampus:
    def __init__(self, factory: Path, path: Path, default_mode: TransitionMode):
        self.factory, self.path = factory, path
        if path.is_file():
            self.state = MemoryState.model_validate_json(path.read_bytes())
        else:
            initial = self.factory_state()
            initial.mode = default_mode
            self.save(initial)

    def factory_state(self) -> MemoryState:
        return MemoryState.model_validate_json(self.factory.read_bytes())

    def save(self, state: MemoryState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        encoded = state.model_dump_json(by_alias=True, indent=2).encode("utf-8")
        with NamedTemporaryFile(dir=self.path.parent, prefix=".hippocampus-", suffix=".tmp",
                                delete=False) as tmp:
            temp_path = Path(tmp.name)
        try:
            temp_path.write_bytes(encoded)
            temp_path.replace(self.path)
        finally:
            temp_path.unlink(missing_ok=True)
        self.state = state

    def reset(self) -> MemoryState:
        fresh = self.factory_state()
        fresh.mode = self.state.mode
        self.save(fresh)
        return fresh

    def target(self, activity: Activity, light: LightLevel) -> SoundTarget:
        edges = [e for e in self.state.synapses if e.from_activity == activity and e.light in (light, "ANY")]
        return max(edges, key=lambda e: (e.weight, e.light == light)).to if edges else "SILENCE"
