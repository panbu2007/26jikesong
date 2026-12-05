import { useState } from "react";
import { ChevronDown, ListMusic } from "lucide-react";
import type { AmbientId, Library, ProfileId, Snapshot, Track } from "../contracts";

type Genre = ProfileId | "ambient";
interface LibraryRow {
  target: ProfileId | AmbientId;
  title: string;
  track: Track | null;
}
interface LibraryGroup {
  id: Genre;
  name: string;
  rows: LibraryRow[];
}

function groupLibrary(library: Library | undefined, state: Snapshot): LibraryGroup[] {
  if (!library) return [];
  const owners = new Map<string, { profile: ProfileId; track: Track }>();
  const tracksByProfile = new Map<ProfileId, Track[]>();
  function collect(profile: ProfileId, tracks: Track[]) {
    if (!tracks.length) return;
    if (!tracksByProfile.has(profile)) tracksByProfile.set(profile, []);
    for (const track of tracks) {
      // Keep a shared URL in its playing or queued profile when it has several owners.
      const preferred = track.url === state.current_track?.url ? state.current_profile
        : track.url === state.next_track?.url ? state.next_track_profile : null;
      const owner = owners.get(track.url);
      if (!owner || (profile === preferred && owner.profile !== profile))
        owners.set(track.url, { profile, track });
    }
  }
  for (const edge of state.synapses)
    if (edge.to !== "SILENCE" && edge.custom_tracks) collect(edge.to, edge.custom_tracks);
  for (const profile of library.profiles) collect(profile.id, profile.tracks);
  for (const { profile, track } of owners.values()) tracksByProfile.get(profile)!.push(track);

  const groups: LibraryGroup[] = library.profiles.map(({ id, name }) => {
    const tracks = tracksByProfile.get(id);
    const rows = tracks
      ? tracks.map((track) => ({ target: id, title: track.title, track }))
      : [{ target: id, title: `合成声场 · ${name}`, track: null }];
    return { id, name, rows };
  });
  groups.push({
    id: "ambient",
    name: "自然环境音",
    rows: library.ambient.map((layer) => ({
      target: layer.id, title: layer.name, track: layer.tracks[0] ?? null,
    })),
  });
  return groups;
}

interface Props {
  state: Snapshot;
  library?: Library;
  online: boolean;
  ambientLayer: AmbientId | null;
  sourceFor: (track: Track | null, channel: "music" | "ambient") => "NCM" | "本地" | "合成";
  playTrack: (profile: ProfileId, track: Track | null) => void;
  toggleAmbient: (id: AmbientId) => void;
}

export default function LibraryDrawer({ state, library, online, ambientLayer, sourceFor, playTrack, toggleAmbient }: Props) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState<Genre | "全部">("全部");
  const groups = groupLibrary(library, state);
  const total = groups.reduce((sum, group) => sum + group.rows.length, 0);

  const renderRow = ({ target, title, track }: LibraryRow) => {
    const isAmbient = target === "rain" || target === "campfire";
    const enabled = ambientLayer === target;
    const current = target === state.current_profile && track?.url === state.current_track?.url;
    const queued = track ? track.url === state.next_track?.url
      : target === state.next_track_profile && !state.next_track;
    const source = sourceFor(track, isAmbient ? "ambient" : "music");
    let status = "";
    if (isAmbient) status = enabled ? "叠加中" : "未开启";
    else if (current) status = state.playing ? "正在播放" : "已暂停";
    else if (queued) status = "待播";
    return (
      <li key={isAmbient ? target : track?.url ?? target}>
        <button type="button" className="library-row" title={title} disabled={!online}
          aria-current={current || undefined} aria-pressed={isAmbient ? enabled : undefined}
          onClick={() => isAmbient ? toggleAmbient(target) : playTrack(target, track)}>
          <span className="library-title">{title}</span>
          <span className="library-source">{source}</span>
          {!isAmbient && track?.preview && source !== "合成" && <span className="library-tag">试听</span>}
          {status && <span className="library-status">{status}</span>}
        </button>
      </li>
    );
  };

  return (
    <>
      <button type="button" className="library-toggle" disabled={!library}
        aria-expanded={open} aria-controls="player-library" onClick={() => setOpen(!open)}>
        <ListMusic size={15} /> 曲库列表 <span>· {library ? `共 ${total} 首` : "载入中"}</span>
        <ChevronDown size={14} className="library-chevron" />
      </button>
      <div id="player-library" hidden={!open}>
        {open && <>
          <div className="library-filters" role="group" aria-label="按音乐大类筛选">
            <button type="button" aria-pressed={filter === "全部"} onClick={() => setFilter("全部")}>
              全部 <small>{total}</small>
            </button>
            {groups.map(({ id, name, rows }) => (
              <button type="button" key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}
                className={state.playing && (id === state.current_profile || (id === "ambient" && ambientLayer))
                  ? "has-playback" : undefined}>
                {name} <small>{rows.length}</small>
              </button>
            ))}
          </div>
          <div className="library-scroll" key={filter}>
            {groups.filter(({ id }) => filter === "全部" || filter === id).map(({ id, name, rows }) => (
              <section key={id} aria-label={name} className="library-group">
                {filter === "全部" && <h3>{name}</h3>}
                <ul>{rows.map(renderRow)}</ul>
              </section>
            ))}
          </div>
        </>}
      </div>
    </>
  );
}
