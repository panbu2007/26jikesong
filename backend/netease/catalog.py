"""Default NetEase searches for the nine music genres and two ambience layers."""
import re
from unicodedata import normalize

from ..schemas import AmbientId, ProfileId, Track

Group = ProfileId | AmbientId

RECOMMENDATIONS: dict[Group, tuple[str, ...]] = {
    "piano_calm": ("久石让 Summer", "坂本龙一 Merry Christmas Mr. Lawrence", "Yiruma River Flows in You", "Chopin Nocturne Op.9 No.2"),
    "acoustic_jazz": ("Bill Evans Waltz for Debby", "押尾光太郎 黄昏", "岸部真明 花", "Chet Baker Autumn Leaves"),
    "lofi_beats": ("Nujabes Aruarian Dance", "Jinsang Affection", "Idealism controlla", "Potsu im closing my eyes"),
    "folk_acoustic": ("赵雷 成都", "陈粒 奇妙能力歌", "邓紫棋 喜欢你", "宋冬野 安和桥"),
    "rnb_soul": ("陶喆 普通朋友", "方大同 爱爱爱", "周杰伦 可爱女人", "Daniel Caesar Best Part"),
    "upbeat_pop": ("周杰伦 晴天", "周杰伦 稻香", "林俊杰 江南", "OneRepublic Counting Stars"),
    "hiphop_rap": ("蛋堡 关于小熊", "夏之禹 Hometown", "GAI周延 华夏", "Eminem Lose Yourself"),
    "rock_band": ("邓紫棋 光年之外", "邓紫棋 泡沫", "Imagine Dragons Believer", "五月天 倔强"),
    "epic_battle": ("Alan Walker Spectre", "TheFatRat Unity", "Avicii Levels", "Two Steps From Hell Victory"),
    "rain": ("窗外雨声 白噪音",),
    "campfire": ("篝火 柴火 白噪音",),
}

def _key(value: str) -> str:
    return "".join(c for c in normalize("NFKC", value).casefold() if c.isalnum())


_ARTIST_NAMES = {_key(alias): _key(name) for alias, name in {
    "久石譲": "久石让", "久石讓": "久石让", "joe hisaishi": "久石让", "坂本龍一": "坂本龙一",
    "ryuichi sakamoto": "坂本龙一", "李闰珉": "yiruma", "李閏珉": "yiruma", "肖邦": "chopin",
    "frédéric chopin": "chopin", "押尾コータロー": "押尾光太郎", "bill evans trio": "bill evans",
    "鄧紫棋": "邓紫棋", "g.e.m.邓紫棋": "邓紫棋", "g.e.m.鄧紫棋": "邓紫棋", "g.e.m.": "邓紫棋",
    "趙雷": "赵雷", "陳粒": "陈粒", "陶喆": "陶喆", "david tao": "陶喆", "khalil fong": "方大同",
    "周杰倫": "周杰伦", "jay chou": "周杰伦", "林俊傑": "林俊杰", "jj lin": "林俊杰",
    "gai": "gai周延", "周延": "gai周延", "五月天": "五月天", "mayday": "五月天",
}.items()}
_AMBIENCE = {"rain": r"雨[声聲音滴]|[小中大细細夜]雨|rainfall|rain sounds",
             "campfire": r"篝火|[营營]火|壁[炉爐]|柴火|木柴|campfire|fireplace"}


def prefer_full(tracks: list[Track]) -> list[Track]:
    complete = [t for t in tracks if not t.preview]
    return list({t.url: t for t in complete or tracks}.values())


def relevant_songs(query: str, songs: list[dict], group: Group | None) -> list[dict]:
    # Cloudsearch interleaves promoted pop tracks and unrelated recordings with the same title.
    if group in _AMBIENCE:
        return [s for s in songs if re.search(_AMBIENCE[group], s.get("name", ""), re.I)]

    def artist_key(value):
        name = _key(value)
        return _ARTIST_NAMES.get(name, name)

    def artist_names(song):
        names = set()
        for artist in song.get("ar") or song.get("artists") or []:
            names.update(artist_key(n) for n in (artist.get("name"), *(artist.get("alias") or [])) if n)
        return names

    # Match the longest whole artist name first, e.g. Daniel Caesar ahead of a singer named Daniel.
    words = query.split()
    prefixes = [query, query.partition("的")[0]]
    prefixes.extend(" ".join(words[:i]) for i in range(len(words) - 1, 0, -1))
    candidates = [(song, artist_names(song)) for song in songs]
    needle = _key(query)
    for name in dict.fromkeys(artist_key(prefix) for prefix in prefixes):
        matches = [song for song, artists in candidates if name in artists]
        if matches:
            if group:
                matches.sort(key=lambda s: not needle.endswith(_key(s.get("name", ""))))
            return matches
    return [] if group else songs
