import { useEffect, useState } from "react";
import { BookOpen, Code2, Gamepad2, GitFork, Moon, Network, Sofa, Sun } from "lucide-react";
import {
  activityNames,
  profileIds,
  type Activity,
  type Library,
  type Snapshot,
  type Target,
} from "../contracts";

const sourceIds = ["STUDY", "GAMING", "CODING", "RELAX"] as const;
const icons = [BookOpen, Gamepad2, Code2, Sofa];
const targets: Target[] = [...profileIds, "SILENCE"];
const fallbackNames: Record<Target, string> = {
  piano_calm: "古典 · 钢琴",
  acoustic_jazz: "爵士 · 器乐",
  lofi_beats: "Lo-Fi · 轻节拍",
  folk_acoustic: "民谣 · 原声",
  rnb_soul: "R&B · 律动",
  upbeat_pop: "流行",
  hiphop_rap: "说唱 · Hip-Hop",
  rock_band: "摇滚",
  epic_battle: "电子",
  SILENCE: "静音守护",
};
const sy = (row: number) => 48 + row * 74,
  ty = (row: number) => 24 + row * 30;

export default function SynapseGraph({ state, library }: { state: Snapshot; library?: Library }) {
  const edges = state.synapses;
  const active = edges.filter((e) => e.from === state.activity && (e.light === "ANY" || e.light === state.light_level)
      && (!state.preferred_profile || e.to === state.preferred_profile))
    .sort((a, b) => Number(b.light === state.light_level) - Number(a.light === state.light_level) || b.weight - a.weight)[0];
  const newest = edges.reduce((last, e) => e.updated_at.includes("T") && e.updated_at > last ? e.updated_at : last, "");
  const [highlight, setHighlight] = useState("");
  useEffect(() => {
    const remaining = Date.parse(newest) + 4500 - Date.now();
    if (!(remaining > 0)) return setHighlight("");
    setHighlight(newest);
    const timer = window.setTimeout(() => setHighlight(""), remaining);
    return () => clearTimeout(timer);
  }, [newest]);
  const LightIcon = state.light_level === "DARK" ? Moon : Sun;
  return (
    <section className="panel graph-panel">
      <header className="panel-head">
        <h2>
          <Network />
          海马体突触图谱
        </h2>
        <span className="graph-count">
          <GitFork size={13} /> {state.synapses.length} 条突触
        </span>
      </header>
      {state.working_memory.active && <div className="working-takeover" role="status">
        短期工作记忆临时接管中（不改写长期突触）
      </div>}
      <div className="graph-surface">
        <div className="graph-axis">
          <span>活动稳态 × 光照</span>
          <span>声场簇 / 静音</span>
        </div>
        <svg
          className="w-full"
          viewBox="0 0 520 318"
          role="img"
          aria-label="海马体偏好图，连线宽度表示活动与声场之间的权重"
        >
          {edges.map((edge) => {
            const start = sourceIds.indexOf(edge.from as Exclude<Activity, "EMPTY">),
              end = targets.indexOf(edge.to);
            if (start < 0 || end < 0) return null;
            const a = sy(start),
              b = ty(end),
              selected = edge === active,
              updated = edge.updated_at === highlight,
              dark = edge.light === "DARK";
            const bend = dark ? 16 : edge.light === "BRIGHT" ? -16 : 0;
            const path = "M 143 " + a + " C 230 " + (a + bend) + " 288 " + (b + bend) + " 365 " + b;
            const badgeX = dark ? 286 : 245;
            const badgeY = dark ? a * 0.27 + b * 0.73 + bend * 0.66 : (a + b) / 2 + bend * 0.75;
            return (
              <g key={edge.from + edge.light + edge.to} className={updated ? "edge-updated" : ""}>
                <title>
                  {edge.from} × {edge.light} → {edge.custom_query || edge.to} · {edge.weight}
                </title>
                <path
                  d={path}
                  fill="none"
                  stroke={updated ? "#d97706" : selected ? "#158050" : "#b5c2ba"}
                  strokeDasharray={dark ? "5 4" : undefined}
                  strokeLinecap="round"
                  opacity={selected || updated ? 1 : 0.72}
                  strokeWidth={0.8 + edge.weight * 3.8}
                />
                {(updated || (selected && !state.working_memory.active)) && (
                  <circle
                    r={updated ? 4.2 : 3.5}
                    fill={updated ? "#f59e0b" : "#10b981"}
                    stroke="#ffffff"
                    strokeWidth="1.4"
                    className="signal-pulse"
                  >
                    <animateMotion dur={updated ? "0.8s" : "3s"} repeatCount="indefinite" path={path} />
                  </circle>
                )}
                {(selected || updated) && (
                  <g transform={"translate(" + badgeX + "," + badgeY + ")"}>
                    <rect
                      x="-19"
                      y="-9.5"
                      width="38"
                      height="19"
                      rx="5"
                      fill={updated ? "#fef3c7" : "#e6f6ee"}
                      stroke={updated ? "#f59e0b" : "#75d4a6"}
                      strokeWidth="1"
                    />
                    <text className="svg-code" textAnchor="middle" y="3.2" fill={updated ? "#b45309" : "#0e5a3a"}>
                      {edge.weight.toFixed(2)}
                    </text>
                  </g>
                )}
              </g>
            );
          })}
          {sourceIds.map((id, i) => {
            const y = sy(i),
              selected = id === state.activity,
              Icon = icons[i];
            return (
              <g key={id} className={selected ? "source-node active" : "source-node"}>
                <rect x="7" y={y - 21} width="134" height="42" rx="7" />
                <Icon x="17" y={y - 8} width="16" height="16" strokeWidth="1.7" />
                <text x="42" y={y - 2} className="svg-name">
                  {activityNames[id]}
                </text>
                <text x="42" y={y + 12} className="svg-code">
                  {id}
                </text>
                <circle cx="142" cy={y} r="3.4" />
              </g>
            );
          })}
          {targets.map((id, i) => {
            const y = ty(i),
              selected = id === active?.to;
            const query = selected ? active?.custom_query : undefined;
            const name = library?.profiles.find((p) => p.id === id)?.name || fallbackNames[id];
            const label = query ? name + " · " + query : name;
            return (
              <g className={selected ? "target-node active" : "target-node"} key={id}>
                <title>{label}</title>
                <rect x="366" y={y - 11.5} width="146" height="23" rx="6" />
                <circle cx="366" cy={y} r="3.2" />
                <foreignObject x="377" y={y - 11} width="118" height="22">
                  <div className="svg-target">{label}</div>
                </foreignObject>
                {selected && <circle cx="501" cy={y} r="2.5" />}
              </g>
            );
          })}
        </svg>
      </div>
      <div className="graph-legend">
        <span className="legend-current">
          <i />
          {activityNames[state.activity]}
          <b> / </b>
          <LightIcon size={12} />
          {state.light_level === "BRIGHT" ? "明亮" : "暗光"}
        </span>
        {edges.some(e => e.light === "DARK") && <span><i className="dark-edge" />暗光专属</span>}
        <span>
          <i className="weight-line" />
          线宽 ∝ 权重
        </span>
      </div>
      {state.candidate_activity && (
        <div className="dwell">
          <span>
            {activityNames[state.candidate_activity]} · 驻留 {Math.round(state.candidate_progress * 100)}
            %
          </span>
          <progress value={state.candidate_progress} max={1} />
        </div>
      )}
    </section>
  );
}
