import { useEffect, useRef, useState } from "react";
import {
  Aperture,
  Camera,
  CameraOff,
  CircuitBoard,
  Fingerprint,
  Gauge,
  Monitor,
  Ruler,
  Sun,
  ScanFace,
} from "lucide-react";
import { cues, type Snapshot } from "../contracts";
import OledPreview from "./OledPreview";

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

function CameraView({ state }: { state: Snapshot }) {
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  const current = useRef<MediaStream | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const locked = state.oled_state.privacy_lock;
  const close = () => {
    generation.current++;
    current.current?.getTracks().forEach((track) => track.stop());
    current.current = null;
    setStream(null);
    setBusy(false);
  };
  useEffect(() => {
    if (locked) close();
  }, [locked]);
  useEffect(
    () => () => {
      generation.current++;
      current.current?.getTracks().forEach((track) => track.stop());
    },
    [],
  );
  useEffect(() => {
    if (video.current) video.current.srcObject = stream;
  }, [stream]);
  const toggle = async () => {
    if (stream) {
      close();
      return;
    }
    const id = ++generation.current;
    setError("");
    setBusy(true);
    try {
      const media = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      if (id !== generation.current) {
        media.getTracks().forEach((track) => track.stop());
        return;
      }
      current.current = media;
      setStream(media);
    } catch {
      if (id === generation.current) setError("摄像头不可用");
    } finally {
      if (id === generation.current) setBusy(false);
    }
  };
  return (
    <section className="panel perception">
      <header className="panel-head">
        <h2>
          <ScanFace />
          多模态感知
        </h2>
        <button
          className="icon-btn"
          title={stream ? "关闭本地摄像头" : "打开本地摄像头"}
          aria-label={stream ? "关闭本地摄像头" : "打开本地摄像头"}
          disabled={locked || busy}
          onClick={toggle}
        >
          {stream ? <CameraOff /> : <Camera />}
        </button>
      </header>
      <div className={"camera-grid " + (locked ? "locked" : "")}>
        {stream ? (
          <video ref={video} muted autoPlay playsInline />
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
          {stream ? "CAM · 本地画面" : "CAM · 骨架示意"}
        </span>
        <span className="camera-corner c1" />
        <span className="camera-corner c2" />
        <span className="camera-corner c3" />
        <span className="camera-corner c4" />
        {locked && <span className="cam-alert">隐私锁定</span>}
        <span className="cam-label">{error || (stream ? "摄像头已接入" : "模拟视窗")}</span>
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

export default function Perception({ state }: { state: Snapshot }) {
  const e = state.esp32;
  return (
    <div className="column">
      <CameraView state={state} />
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
          <b className="mono">{state.oled_state.mood}</b>
        </div>
      </section>
      <section className="panel telemetry">
        <header className="panel-head">
          <h2>
            <CircuitBoard />
            传感器遥测
          </h2>
          <span className="micro mono">{state.serial_connected ? "SERIAL" : "MOCK"}</span>
        </header>
        <div className="metrics">
          <div>
            <label>
              <Ruler />
              入座距离
            </label>
            <strong>
              {e.dist_cm.toFixed(1)}
              <small>cm</small>
            </strong>
          </div>
          <div title="光敏 ADC 归一化为 0–1000">
            <label>
              <Sun />
              环境照度
            </label>
            <strong>
              {e.lux}
              <small>lux*</small>
            </strong>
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
          </div>
          <div>
            <label>
              <Fingerprint />
              金属触摸
            </label>
            <strong className="touch-val">
              {e.tap_action === "none" ? "待触发" : e.tap_action === "double_tap" ? "双击" : "单击"}
            </strong>
          </div>
        </div>
        <div className="telemetry-note">* 板端归一化值，暗光阈值 220</div>
      </section>
    </div>
  );
}
