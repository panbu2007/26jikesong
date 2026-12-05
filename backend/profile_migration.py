"""Compatibility with profile IDs used in saved preferences, playlists and local audio URLs."""
from .schemas import ProfileId


LEGACY_PROFILE_IDS: dict[str, ProfileId] = {
    "gem_pop_rock": "rock_band",
    "gem_acoustic": "folk_acoustic",
}


def migrate_memory(data: dict) -> bool:
    """Rename only profile references. Song titles, search terms and learned phrases are user data."""
    working = data.get("working_memory", {})
    edges = data.get("synapses", [])
    bindings = [(edge, "to") for edge in edges]
    bindings.append((working, "override_profile"))
    changed = False
    for binding, field in bindings:
        replacement = LEGACY_PROFILE_IDS.get(binding.get(field))
        if replacement:
            binding[field] = replacement
            changed = True

    tracks = [track for edge in edges for track in edge.get("custom_tracks", [])]
    if working.get("resolved_track"):
        tracks.append(working["resolved_track"])
    for track in tracks:
        url = track.get("url", "")
        if url.startswith("/audio/"):
            directory, slash, filename = url[len("/audio/"):].partition("/")
            if slash and directory in LEGACY_PROFILE_IDS:
                track["url"] = f"/audio/{LEGACY_PROFILE_IDS[directory]}/{filename}"
                changed = True
    return changed
