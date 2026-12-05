import { useState } from "react";
import {
  AudioLines,
  CloudRain,
  Flame,
  Headphones,
  Pause,
  Play,
  RefreshCw,
  SkipForward,
  Square,
} from "lucide-react";
import type { ClientMessage, Library, ProfileId, Snapshot } from "../contracts";
import type { WebAudioEngine } from "../audio/WebAudioEngine";
import NeteaseControl from "./NeteaseControl";

interface Props {
  state: Snapshot;
  library?: Library;
  engine: WebAudioEngine;
  online: boolean;
  send: (message: ClientMessage) => boolean;
  rescan: () => Promise<void>;
  warn: (message: string) => void;
}
export default function Player({ state, library, engine, online, send, rescan, warn }: Props) {
  const [selected, setSelected] = useState<ProfileId>("piano_calm");
  const [audition, setAudition] = useState(false);
  const [scanning, setScanning] = useState(false);
  const profile = library?.profiles.find((p) => p.id === state.current_profile);
  const utter = (text: string) => send({ type: "USER_UTTERANCE_TEXT", payload: { text } });
  const withAudio = async (action: () => void) => {
    try {
      await engine.unlock();
      if (library) engine.sync(state, library);
      action();
    } catch {
      warn("本机音频输出未就绪，请重新点击播放");
    }
  };
  const preview = () => {
    if (audition) {
      engine.stopPreview();
      setAudition(false);
      return;
    }
    const p = library?.profiles.find((p) => p.id === selected);
    if (p)
      void withAudio(() => {
        engine.preview(p, () => setAudition(false));
        setAudition(true);
      });
  };
  const toggle = () => {
    const needsUnlock = state.playing && !engine.enabled;
    void withAudio(() => {
      if (!needsUnlock) utter(state.playing ? "暂停" : "播放");
    });
  };
  const stopIcon = state.playing && engine.enabled;
  const track = state.current_track;
  const source = !track || engine.synthFallback(track) ? "SYNTH · 合成音源"
    : track.url.startsWith("/api/netease/stream/") ? "NCM · 网易云" : "LOCAL · 本地文件";
  return (
    <section className="panel player">
      <header className="panel-head player-head">
        <h2>
          <AudioLines />
          双轨播放器
        </h2>
        <NeteaseControl online={online} revision={state.library_revision} />
        <button
          className="text-action"
          disabled={scanning || !online}
          onClick={async () => {
            setScanning(true);
            try {
              await rescan();
            } finally {
              setScanning(false);
            }
          }}
        >
          <RefreshCw size={12} className={scanning ? "spin" : ""} />
          刷新曲库
        </button>
      </header>
      <div className="deck">
        <div className="album-icon">
          <i />
          <i />
          <i />
          <i />
          <i />
        </div>
        <div className="track-info">
          <strong>
            {state.current_track?.title ||
              profile?.name ||
              (state.current_profile === "SILENCE" ? "静音守护" : "等待曲库")}
          </strong>
          <span>
            {state.current_profile === "SILENCE" ? "静音" : source}
            {track?.preview && !engine.synthFallback(track) ? " · 试听" : ""}
            <b>·</b>
            {state.playing ? engine.buffering ? "缓冲中" : "播放中" : "待播放"}
          </span>
        </div>
        <button
          className="play-button"
          disabled={!online || !library || state.current_profile === "SILENCE"}
          aria-label={stopIcon ? "暂停播放" : "播放声场"}
          onClick={toggle}
        >
          {stopIcon ? <Pause /> : <Play />}
        </button>
        <button
          className="icon-btn next"
          aria-label="下一首"
          disabled={!online || state.current_profile === "SILENCE"}
          onClick={() => {
            const elapsed_s = engine.elapsed();
            if (state.playing && engine.enabled)
              send({
                type: "TRACK_EVENT",
                payload: {
                  event: elapsed_s < 15 ? "TRACK_SKIPPED_EARLY" : "TRACK_SKIPPED",
                  elapsed_s,
                  playback_revision: state.playback_revision,
                },
              });
            else utter("下一首");
          }}
        >
          <SkipForward />
        </button>
      </div>
      {state.next_track_profile && (
        <div className="queued">
          待播 ·{" "}
          {state.next_track?.title ||
            library?.profiles.find((p) => p.id === state.next_track_profile)?.name ||
            state.next_track_profile}
        </div>
      )}
      <div className="player-tools">
        <label>
          <Headphones size={14} />
          <select
            aria-label="合成试听声场"
            value={selected}
            onChange={(e) => setSelected(e.target.value as ProfileId)}
          >
            {library?.profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <button
          className={"preview-button " + (audition ? "on" : "")}
          disabled={!online || !library}
          onClick={preview}
        >
          {audition ? <Square /> : <Play />}
          {audition ? "停止试听" : "合成试听"}
        </button>
        <button
          className={"rain-button " + (state.rain_enabled ? "on" : "")}
          disabled={!online}
          aria-pressed={state.rain_enabled}
          onClick={() => void withAudio(() => utter(state.rain_enabled ? "关闭雨声" : "叠加雨声"))}
        >
          <CloudRain />
          雨声
        </button>
        <button
          className={"rain-button fire-button " + (state.ambient_layer === "campfire" ? "on" : "")}
          disabled={!online}
          aria-pressed={state.ambient_layer === "campfire"}
          onClick={() => void withAudio(() => utter(state.ambient_layer === "campfire" ? "关闭篝火" : "叠加壁炉柴火声"))}
        >
          <Flame />
          壁炉
        </button>
      </div>
    </section>
  );
}
