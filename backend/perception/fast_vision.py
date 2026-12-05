from dataclasses import dataclass


@dataclass(frozen=True)
class VisionSample:
    gaze_active: bool
    pose_vector: tuple[float, ...] = ()


class FastVision:
    """Local input boundary for the future camera worker. No camera is opened at startup."""
    def __init__(self, camera_index: int):
        self.camera_index = camera_index
        self.latest = VisionSample(False)

    def observe(self, sample: VisionSample) -> None:
        self.latest = sample
