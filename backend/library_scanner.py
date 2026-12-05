from pathlib import Path
from urllib.parse import quote

from .schemas import AudioLibrary, SoundTarget, Track

EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac"}


class LibraryScanner:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.library = self.rescan()

    def _tracks(self, folder: str) -> list[Track]:
        tracks = []
        directory = self.root / folder
        for path in sorted(directory.rglob("*"), key=lambda p: p.as_posix().casefold()):
            if path.suffix.lower() not in EXTENSIONS or not path.is_file():
                continue
            if not path.resolve().is_relative_to(self.root):
                continue
            relative = path.relative_to(self.root).as_posix()
            tracks.append(Track(title=path.stem, url="/audio/" + quote(relative)))
        return tracks

    def rescan(self) -> AudioLibrary:
        result = AudioLibrary.model_validate_json((self.root / "manifest.json").read_bytes())
        for profile in result.profiles:
            profile.tracks = self._tracks(profile.id)
        result.ambient_tracks = self._tracks("ambient")
        for layer in result.ambient:
            layer.tracks = [t for t in result.ambient_tracks if t.title.casefold() == layer.filename]
        self.library = result
        return result

    def next_track(self, profile: SoundTarget, after: Track | None = None) -> Track | None:
        tracks = next((p.tracks for p in self.library.profiles if p.id == profile), [])
        if not tracks:
            return None
        index = tracks.index(after) + 1 if after in tracks else 0
        return tracks[index % len(tracks)]

    def title(self, profile: SoundTarget, track: Track | None) -> str:
        if track:
            return track.title
        return next((p.name for p in self.library.profiles if p.id == profile), "静音守护")
