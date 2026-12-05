import {
  Aperture,
  Camera,
  CameraOff,
  CircuitBoard,
  CircleDot,
  Fingerprint,
  Gauge,
  Monitor,
  Ruler,
  Sun,
  ScanFace,
} from "lucide-react";
import { cues, type ClientMessage, type Snapshot } from "../contracts";
import OledPreview from "./OledPreview";
import { taffyClips } from "./TaffyFrames";

const hand = [
  [114, 128],
  [93, 116],
  [75, 105],
  [57, 92],
  [45, 82],
  [92, 83],
  [77, 63],
  [66, 45],
  [59, 30],
  [110, 77],
  [102, 52],
  [95, 31],
  [90, 16],
  [127, 76],
  [127, 51],
  [124, 34],
  [120, 22],
  [142, 85],
  [151, 69],
  [157, 55],
  [162, 44],
];
const fingers = [
  [0, 1, 2, 3, 4],
  [0, 5, 6, 7, 8],
  [5, 9, 13, 17, 0],
  [9, 10, 11, 12],
  [13, 14, 15, 16],
  [17, 18, 19, 20],
];

interface Props {
  state: Snapshot;
  online: boolean;
  send: (message: ClientMessage) => boolean;
}

const vlmStatus: Record<string, string> = {
  no_key: "未配置视觉 API", idle: "等待事件", analyzing: "识别中", ready: "已识别",
  cooldown: "抽帧冷却中", waiting: "等待画面稳定", locked: "隐私锁定", unavailable: "识别暂不可用",
  low_confidence: "置信度偏低 · 已忽略",
};

function CameraView({ state, online, send }: Props) {
  const locked = state.oled_state.privacy_lock;
  const stream = online && state.camera_active && !locked;
  const cameraLabel = state.camera_requested ? "关闭后端摄像头" : "打开后端摄像头";
  const stability = state.hand_stability ?? 0;
  const status = state.vlm_status ?? "no_key";
  return (
    <section className="panel perception">
      <header className="panel-head">
        <h2>
          <ScanFace />
          多模态感知
        </h2>
        <button
          className="icon-btn"
          title={cameraLabel}
          aria-label={cameraLabel}
          aria-pressed={!!state.camera_requested}
          disabled={!online || (locked && !state.camera_requested)}
          onClick={() => send({ type: "CAMERA_CONTROL", payload: { enabled: !state.camera_requested } })}
        >
          {state.camera_requested ? <CameraOff /> : <Camera />}
        </button>
      </header>
      <div className={"camera-grid " + (locked ? "locked" : "")}>
        {stream ? (
          <img src="/api/camera/stream" alt="实时面部朝向与手部骨骼叠加画面" />
        ) : (
          !locked && (
            <svg viewBox="0 0 240 148" aria-label="模拟手部骨架示意">
              <g className={"hand " + (state.gaze_active ? "gazing" : "")} transform="translate(14,0)">
                <polygon points="114,128 92,83 110,77 127,76 142,85" fill="#bfe7a4" opacity=".055" />
                {fingers.map((chain, i) => (
                  <polyline
                    key={i}
                    points={chain.map((n) => hand[n].join(",")).join(" ")}
                    fill="none"
                    stroke="#a7cfa3"
                    strokeWidth="1.5"
                  />
                ))}
                {hand.map(([x, y], i) => (
                  <circle
                    key={i}
                    cx={x}
                    cy={y}
                    r={i % 4 === 0 ? 2.9 : 2.25}
                    fill={i % 4 === 0 ? "#d0f29e" : "#75947e"}
                  />
                ))}
              </g>
            </svg>
          )
        )}
        <span className="view-id">
          <Aperture size={11} />
          {locked ? "CAM · 隐私锁" : stream ? "CAM · 实时骨骼" : "CAM · 骨架示意"}
        </span>
        <span className="camera-corner c1" />
        <span className="camera-corner c2" />
        <span className="camera-corner c3" />
        <span className="camera-corner c4" />
        {locked && <span className="cam-alert">隐私锁定</span>}
        <span className="cam-label">{locked ? "" : stream ? "实时画面" : state.camera_status === "unavailable"
          ? "摄像头不可用 · 仿真中" : state.camera_status === "opening" ? "正在打开摄像头…" : "模拟视窗"}</span>
      </div>
      <div className="vision-metrics">
        <label>2 秒手势稳定度 <progress max={1} value={stability} /> <b>{Math.round(stability * 100)}%</b></label>
        <div><span>反射匹配 {Math.round((state.reflex_match_score ?? 0) * 100)}%</span>
          <span role="status">{vlmStatus[status]}</span></div>
        <button disabled={!stream || status === "no_key" || status === "analyzing" || status === "cooldown"}
          onClick={() => send({ type: "SCENE_CAPTURE", payload: {} })}>立即远程抽帧识别</button>
      </div>
      <div className="channel-foot">
        <span>
          <i className={"dot " + (state.gaze_active ? "green" : "")} />
          注视门控
        </span>
        <b className={state.gaze_active ? "lime" : ""}>{state.gaze_active ? "已开启" : "待注视"}</b>
      </div>
    </section>
  );
}

export default function Perception({ state, online, send }: Props) {
  const e = state.esp32;
  const face = state.oled_state.taffy;
  const lightLabel = e.light_level === "DARK" ? "暗光" : "明亮";
  const tapLabel = e.tap_action === "double_tap" ? "双击" : e.tap_action === "single_tap" ? "单击" : "";
  return (
    <div className="column">
      <CameraView state={state} online={online} send={send} />
      <section className="panel oled-panel">
        <header className="panel-head">
          <h2>
            <Monitor />
            OLED 镜像
          </h2>
          <span className="mono micro">128 × 64</span>
        </header>
        <OledPreview state={state.oled_state} revision={state.oled_revision} />
        <div className="channel-foot">
          <span>
            <i className="dot green" />
            {cues[state.oled_state.oled_cue]}
          </span>
          <b className="mono">{face && face !== "none" ? taffyClips.get(face)?.label : state.oled_state.mood}</b>
        </div>
      </section>
      <section className="panel telemetry">
        <header className="panel-head">
          <h2>
            <CircuitBoard />
            传感器遥测
          </h2>
          <span className="micro mono">{online ? (state.serial_connected ? "SERIAL" : "MOCK") : "等待遥测"}</span>
        </header>
        <div className="metrics">
          <div>
            <label>
              <Ruler />
              入座距离
            </label>
            <strong>
              {e.dist_cm == null ? "—" : e.dist_cm.toFixed(1)}
              <small>{e.dist_cm == null ? "未接入" : "cm"}</small>
            </strong>
          </div>
          <div title="原始 ADC 范围 0–4095，归一化光强范围 0–1000">
            <label>
              <Sun />
              光敏电阻
            </label>
            <strong>
              {e.raw_adc ?? e.lux}
              <small>{e.raw_adc == null ? "光强" : "ADC"}</small>
            </strong>
            <span className="metric-detail">{e.raw_adc == null ? lightLabel : `${lightLabel} · ${e.lux}/1000`}</span>
          </div>
          <div>
            <label>
              <Gauge />
              编码器音量
            </label>
            <strong>
              {e.vol}
              <small>%</small>
            </strong>
            {e.encoder_count != null && <span className="metric-detail">计数 {e.encoder_count}</span>}
          </div>
          {e.encoder_pressed != null && (
            <div>
              <label>
                <CircleDot />
                旋钮按键
              </label>
              <strong className="status-val">{e.encoder_pressed ? "已按下" : "未按下"}</strong>
            </div>
          )}
          <div>
            <label>
              <Fingerprint />
              金属触摸
            </label>
            <strong className="status-val">
              {e.touch_active == null ? (tapLabel || "待触发") : (e.touch_active ? "触碰中" : "未触碰")}
            </strong>
            {e.touch_active != null && tapLabel && <span className="metric-detail">{tapLabel}</span>}
          </div>
        </div>
        <div className="telemetry-note">归一化光强低于 220 为暗光</div>
      </section>
    </div>
  );
}
