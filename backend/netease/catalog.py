"""The seven manifest profiles and the two independent ambience layers."""
import re
from unicodedata import normalize

from ..schemas import AmbientId, ProfileId, Track

Group = ProfileId | AmbientId

RECOMMENDATIONS: dict[Group, tuple[str, ...]] = {
    "piano_calm": ("久石让 Summer", "坂本龙一 Merry Christmas Mr. Lawrence", "Yiruma River Flows in You"),
    "epic_battle": ("Alan Walker Spectre", "Two Steps From Hell Victory", "TheFatRat Unity"),
    "lofi_beats": ("Nujabes Aruarian Dance", "Jinsang Affection", "Idealism controlla"),
    "acoustic_jazz": ("押尾光太郎 黄昏", "Bill Evans Waltz for Debby", "岸部真明 花"),
    "gem_pop_rock": ("邓紫棋 光年之外", "邓紫棋 泡沫", "邓紫棋 来自天堂的魔鬼"),
    "gem_acoustic": ("邓紫棋 喜欢你", "邓紫棋 后会无期", "邓紫棋 唯一"),
    "upbeat_pop": ("Imagine Dragons Believer", "OneRepublic Counting Stars", "周杰伦 晴天", "周杰伦 稻香"),
    "rain": ("窗外雨声 白噪音",),
    "campfire": ("篝火 柴火 白噪音",),
}

_ARTIST_NAMES = {"久石譲": "久石让", "押尾コータロー": "押尾光太郎", "坂本龍一": "坂本龙一",
                 "李闰珉": "yiruma", "鄧紫棋": "邓紫棋", "g.e.m.邓紫棋": "邓紫棋", "周杰倫": "周杰伦"}
_AMBIENCE = {"rain": r"雨[声聲音滴]|[小中大细細夜]雨|rainfall|rain sounds",
             "campfire": r"篝火|[营營]火|壁[炉爐]|柴火|木柴|campfire|fireplace"}


def prefer_full(tracks: list[Track]) -> list[Track]:
    complete = [t for t in tracks if not t.preview]
    return list({t.url: t for t in complete or tracks}.values())


def relevant_songs(query: str, songs: list[dict], group: Group | None) -> list[dict]:
    # Cloudsearch interleaves promoted pop tracks and unrelated recordings with the same title.
    if group in _AMBIENCE:
        return [s for s in songs if re.search(_AMBIENCE[group], s.get("name", ""), re.I)]

    def key(value):
        value = normalize("NFKC", value).casefold()
        for alias, canonical in _ARTIST_NAMES.items():
            value = value.replace(alias, canonical)
        return "".join(c for c in value if c.isalnum())

    needle = key(query)
    matches = []
    for song in songs:
        for artist in song.get("ar") or song.get("artists") or []:
            names = [key(n) for n in (artist.get("name"), *(artist.get("alias") or [])) if n]
            if any(n and (n == needle or needle.startswith(n + "的") or
                          (group and (n in needle or needle in n))) for n in names):
                matches.append(song)
                break
    if group:
        # The recommendation names a particular artist. Prefer the original title among their versions.
        return sorted(matches, key=lambda s: not needle.endswith(key(s.get("name", ""))))
    return matches or songs
