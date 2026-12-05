from ..schemas import GestureReflexItem


class GestureReflex:
    """Explicit simulator fixture, isolated from future camera matching and training."""
    MOCK_ID = "mock_shush"

    @classmethod
    def record_mock(cls) -> GestureReflexItem:
        return GestureReflexItem(id=cls.MOCK_ID, label="食指贴唇 · 仿真", pose_vector=[],
                                 requires_gaze=True, action="PAUSE_MUTE",
                                 learned_from_utterance="模拟录制：先别放了")

    @classmethod
    def matches_mock(cls, reflexes: list[GestureReflexItem], gaze_active: bool) -> bool:
        return gaze_active and any(r.id == cls.MOCK_ID for r in reflexes)
