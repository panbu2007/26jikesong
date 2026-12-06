"""Atomic single-process memory store. Factory data is always read-only."""
import json
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from ..profile_migration import migrate_memory
from ..schemas import (Activity, GestureReflexItem, LightLevel, MemoryState, SoundTarget, SynapseEdge,
                       Track, TransitionMode, WorkingMemoryState)

LightScope = LightLevel | Literal["ANY"]


def _weight(value: float) -> float:
    return min(0.98, max(0.05, round(value, 2)))


def _timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="microseconds")


class Hippocampus:
    def __init__(self, factory: Path, path: Path, default_mode: TransitionMode):
        self.factory, self.path = factory, path
        if path.is_file():
            data = json.loads(path.read_bytes())
            migrated = migrate_memory(data)
            self.state = MemoryState.model_validate(data)
            if migrated:
                self.save(self.state)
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

    def preferred_edge(self, activity: Activity, light: LightLevel) -> SynapseEdge | None:
        edges = [e for e in self.state.synapses if e.from_activity == activity and e.light in (light, "ANY")]
        if light == LightLevel.DARK and any(e.origin == "light_modulated" for e in edges):
            daylight = self.preferred_edge(activity, LightLevel.BRIGHT)
            if not daylight or daylight.to != "rock_band":
                edges = [e for e in edges if e.origin != "light_modulated"]
        return max(edges, key=lambda e: (e.light == light, e.weight), default=None)

    def target(self, activity: Activity, light: LightLevel) -> SoundTarget:
        temporary = self.state.working_memory
        if temporary.active and temporary.override_profile:
            return temporary.override_profile
        edge = self.preferred_edge(activity, light)
        return edge.to if edge else "SILENCE"

    def override(self, activity: Activity, light: LightScope, target: SoundTarget, *, clear_working: bool,
                 custom_query: str | None = None, tracks: list[Track] | None = None):
        state = self.state.model_copy(deep=True)
        stamp = _timestamp()
        scoped = [e for e in state.synapses if e.from_activity == activity and e.light == light]
        competitor = max((e for e in scoped if e.to != target), key=lambda e: e.weight, default=None)
        if competitor:
            competitor.weight, competitor.updated_at = _weight(competitor.weight * 0.35), stamp
        edge = next((e for e in scoped if e.to == target), None)
        if edge:
            edge.weight, edge.origin, edge.updated_at = _weight(edge.weight + 0.45), "explicit_override", stamp
        else:
            edge = SynapseEdge(**{"from": activity}, light=light, to=target,
                               weight=0.88, origin="explicit_override", updated_at=stamp)
            state.synapses.append(edge)
        edge.custom_query, edge.custom_tracks = custom_query, tracks or []
        if light != LightLevel.DARK and target == "rock_band":
            dark = next((e for e in state.synapses if e.from_activity == activity
                         and e.light == LightLevel.DARK and e.to == "folk_acoustic"), None)
            if dark is None:
                state.synapses.append(SynapseEdge(**{"from": activity}, light=LightLevel.DARK,
                                      to="folk_acoustic", weight=0.82, origin="light_modulated", updated_at=stamp))
            else:
                dark.weight, dark.origin, dark.updated_at = 0.82, "light_modulated", stamp
        if clear_working:
            state.working_memory = WorkingMemoryState()
        self.save(state)

    def set_working(self, working: WorkingMemoryState) -> None:
        self.save(self.state.model_copy(update={"working_memory": working}))

    def refresh_pool(self, query: str, tracks: list[Track]) -> bool:
        state = self.state.model_copy(deep=True)
        updated = [t.model_dump() for t in tracks]
        changed = False
        for edge in state.synapses:
            if edge.custom_query == query and [t.model_dump() for t in edge.custom_tracks] != updated:
                edge.custom_tracks = tracks
                changed = True
        if changed:
            self.save(state)
        return changed

    def store_reflex(self, item: GestureReflexItem, replace_id: str | list[str] | None = None) -> None:
        replaced = {item.id}
        replaced.update([replace_id] if isinstance(replace_id, str) else replace_id or [])
        old = self.state.reflexes
        position = next((i for i, r in enumerate(old) if r.id in replaced), len(old))
        items = [r for r in old if r.id not in replaced]
        items.insert(position, item)
        self.save(self.state.model_copy(update={"reflexes": items}))

    def reinforce(self, key: tuple[Activity, LightScope, SoundTarget], delta: float) -> SynapseEdge | None:
        state = self.state.model_copy(deep=True)
        for edge in state.synapses:
            if (edge.from_activity, edge.light, edge.to) == key:
                weight = _weight(edge.weight + delta)
                if edge.weight != weight:
                    edge.weight, edge.updated_at = weight, _timestamp()
                    self.save(state)
                    return edge
        return None

    def prefs_summary(self, volume: int) -> dict:
        def profiles(light: LightLevel) -> dict:
            return {a.value: edge.to for a in Activity if (edge := self.preferred_edge(a, light))}

        return {"vol": volume, "profiles": profiles(LightLevel.BRIGHT), "dark_profiles": profiles(LightLevel.DARK)}
