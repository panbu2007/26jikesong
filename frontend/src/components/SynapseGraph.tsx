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
const fallbackNames = [
  "轻柔钢琴",
  "高燃电子",
  "Lo-Fi 节拍",
  "原声爵士",
  "流行摇滚",
  "不插电弹唱",
  "轻快流行",
  "静音守护",
];
const sy = (row: number) => 41 + row * 65,
  ty = (row: number) => 20 + row * 34;

export default function SynapseGraph({ state, library }: { state: Snapshot; library?: Library }) {
  const edges = state.synapses.filter((e) => e.light === "ANY" || e.light === state.light_level);
  const active = edges.filter((e) => e.from === state.activity).sort((a, b) => b.weight - a.weight)[0];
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
      <div className="graph-surface">
        <div className="graph-axis">
          <span>活动稳态 × 光照</span>
          <span>声场簇 / 静音</span>
        </div>
        <svg
          className="w-full"
          viewBox="0 0 520 280"
          role="img"
          aria-label="海马体偏好图，连线宽度表示活动与声场之间的权重"
        >
          {edges.map((edge, i) => {
            const start = sourceIds.indexOf(edge.from as Exclude<Activity, "EMPTY">),
              end = targets.indexOf(edge.to);
            if (start < 0 || end < 0) return null;
            const a = sy(start),
              b = ty(end),
              selected = edge === active;
            const path = "M 143 " + a + " C 230 " + a + " 288 " + b + " 365 " + b;
            return (
              <g key={edge.from + edge.light + edge.to + i}>
                <title>
                  {edge.from} × {edge.light} → {edge.to} · {edge.weight}
                </title>
                <path
                  d={path}
                  fill="none"
                  stroke={selected ? "#c2ed83" : "#657c70"}
                  opacity={selected ? 1 : 0.77}
                  strokeWidth={0.65 + edge.weight * 3.8}
                />
                {selected && (
                  <circle r="3" fill="#e2ffc0" className="signal-pulse">
                    <animateMotion dur="3s" repeatCount="indefinite" path={path} />
                  </circle>
                )}
                {selected && (
                  <g transform={"translate(251," + (a + b) / 2 + ")"}>
                    <rect x="-18" y="-9" width="36" height="17" rx="3" fill="#242e21" />
                    <text className="svg-code" textAnchor="middle" y="3" fill="#ceeb9c">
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
                <rect x="7" y={y - 21} width="134" height="42" rx="4" />
                <Icon x="17" y={y - 8} width="16" height="16" strokeWidth="1.6" />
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
            return (
              <g className={selected ? "target-node active" : "target-node"} key={id}>
                <rect x="366" y={y - 12} width="146" height="25" rx="4" />
                <circle cx="366" cy={y} r="3.2" />
                <text x="377" y={y + 4} className="svg-target">
                  {library?.profiles.find((p) => p.id === id)?.name || fallbackNames[i]}
                </text>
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
