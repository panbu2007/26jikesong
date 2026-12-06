import re
from pathlib import Path
from unicodedata import normalize
from urllib.parse import quote

from .netease.catalog import prefer_full
from .schemas import AudioLibrary, ProfileId, SongMood, SoundTarget, SynapseEdge, Track

EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac"}
VERSION_SUFFIX = re.compile(r"(?:\s*[\(\[][^()\[\]]*[\)\]])+$")
SAD_TITLE = re.compile(r"伤心|伤感|悲伤|难过|心碎|失恋|孤独|淚|眼泪|\b(sad|unhappy|heartbreak|heartbroken|lonely|melancholy)\b")
HAPPY_TITLE = re.compile(r"开心|快樂|快乐|欢快|欢乐|幸福|喜悦|\b(happy|joy|joyful|cheerful)\b")


def mood_key(title: str) -> str:
    return normalize("NFKC", title).casefold().strip(" .")


class LibraryScanner:
    def __init__(self, root: Path, online_tracks: dict[str, list[Track]] | None = None):
        self.root = root.resolve()
        self.online_tracks = online_tracks or {}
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

    def rescan(self, online_tracks: dict[str, list[Track]] | None = None) -> AudioLibrary:
        if online_tracks is not None:
            self.online_tracks = online_tracks
        result = AudioLibrary.model_validate_json((self.root / "manifest.json").read_bytes())
        self.song_moods = {mood_key(title): mood for title, mood in result.song_moods.items()}
        self.default_moods = {profile.id: profile.default_mood for profile in result.profiles}
        for profile in result.profiles:
            profile.tracks = self._tracks(profile.id) + self.online_tracks.get(profile.id, [])
        local_ambient = self._tracks("ambient")
        result.ambient_tracks = list(local_ambient)
        for layer in result.ambient:
            local = [t for t in local_ambient if t.title.casefold() == layer.filename]
            remote = self.online_tracks.get(layer.id, [])
            layer.tracks = local + remote
            result.ambient_tracks.extend(remote)
        self.library = result
        return result

    def next_track(self, profile: SoundTarget, after: Track | None = None,
                   pool: list[Track] | None = None) -> Track | None:
        tracks = pool or next((p.tracks for p in self.library.profiles if p.id == profile), [])
        if not tracks:
            return None
        index = next((i + 1 for i, t in enumerate(tracks) if after and t.url == after.url), 0)
        return tracks[index % len(tracks)]

    def title(self, profile: SoundTarget, track: Track | None) -> str:
        if track:
            return track.title
        return next((p.name for p in self.library.profiles if p.id == profile), "静音守护")

    def song_mood(self, profile: SoundTarget, track: Track | None) -> SongMood:
        if track:
            title = mood_key(track.title)
            recording = VERSION_SUFFIX.sub("", title).strip()
            song = recording.partition(" - ")[2] or recording
            for key in (title, recording, song):
                if key in self.song_moods:
                    return self.song_moods[key]
            if SAD_TITLE.search(song):
                return "sad"
            if HAPPY_TITLE.search(song):
                return "happy"
        return self.default_moods.get(profile, "happy")

    def matches(self, query: str | None, preferred: SoundTarget) -> list[tuple[ProfileId, Track]]:
        if not query:
            return []
        profiles = sorted(self.library.profiles, key=lambda p: p.id != preferred)
        hits = [(p.id, t) for p in profiles for t in p.tracks if self.title_matches(query, t)]
        return sorted(hits, key=lambda hit: (not hit[1].url.startswith("/audio/"), hit[1].preview))

    @staticmethod
    def title_matches(query: str, track: Track) -> bool:
        def key(value):
            return "".join(c for c in normalize("NFKC", value).casefold() if c.isalnum())
        needle = key(query)
        return bool(needle) and any(needle in key(title) for title in
                                   (track.title, track.title.replace(" - ", "的")))

    def custom_pool(self, edge: SynapseEdge) -> list[Track]:
        hits = [t for _, t in self.matches(edge.custom_query, edge.to)]
        local = [t for t in hits if t.url.startswith("/audio/")]
        return prefer_full([*local, *edge.custom_tracks, *hits])

    def match_track(self, query: str | None, preferred: SoundTarget) -> tuple[SoundTarget, Track | None]:
        return next(iter(self.matches(query, preferred)), (preferred, None))

    def tune(self, current: SoundTarget, dimension: str) -> ProfileId:
        profiles = self.library.profiles
        base = next((p for p in profiles if p.id == current), profiles[0])
        if dimension in ("VOCAL_ON", "VOCAL_OFF"):
            candidates = [p for p in profiles if p.vocal == (dimension == "VOCAL_ON")]
        else:
            direction = 1 if dimension == "ENERGY_UP" else -1
            candidates = [p for p in profiles if (p.energy - base.energy) * direction > 0]
        return min(candidates, key=lambda p: abs(p.energy - base.energy), default=base).id
