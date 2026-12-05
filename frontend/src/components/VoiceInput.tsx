import { useEffect, useRef, useState } from "react";
import { Mic, Send, Terminal } from "lucide-react";
import type { WebAudioEngine } from "../audio/WebAudioEngine";
import type { Snapshot } from "../contracts";

interface Recognition {
  lang: string;
  interimResults: boolean;
  onresult: ((e: { results: { transcript: string }[][] }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type Source = "manual" | "gaze" | "encoder";
type Capture = { controller: AbortController; source: Source; ended: boolean; heard: boolean; sent?: boolean; stop?: () => void };
interface Props {
  online: boolean;
  state: Snapshot;
  engine: WebAudioEngine;
  submit: (text: string) => Promise<boolean>;
}
const micOptions = { audio: { echoCancellation: true, noiseSuppression: true }, video: false };
const releaseStream = (stream: MediaStream) => stream.getTracks().forEach(track => track.stop());

export default function VoiceInput({ online, state, engine, submit }: Props) {
  const current = useRef<Capture | null>(null);
  const grant = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [status, setStatus] = useState("");
  const [phase, setPhase] = useState<"idle" | "listening" | "sending">("idle");
  const [auto, setAuto] = useState(false);
  const [arming, setArming] = useState(false);
  const locked = state.oled_state.privacy_lock;
  const gaze = state.gaze_active;
  const press = state.encoder_press_revision ?? 0;
  const previous = useRef({ eligible: false, gaze, press });

  function finish(capture: Capture, message: string, useText = false) {
    if (current.current !== capture) return;
    current.current = null;
    capture.controller.abort();
    engine.setListening(false);
    setPhase("idle");
    setStatus(message);
    if (useText) input.current?.focus();
  }

  function stop(capture: Capture) {
    if (capture.ended) return;
    capture.ended = true;
    capture.stop?.();
  }

  function browserListen(capture: Capture, retry = false) {
    const browser = window as Window & {
      SpeechRecognition?: new () => Recognition;
      webkitSpeechRecognition?: new () => Recognition;
    };
    const Speech = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
    if (!Speech) return finish(capture, "语音识别暂不可用，请输入文字指令。", true);
    const recognition = new Speech();
    recognition.lang = "zh-CN";
    recognition.interimResults = false;
    recognition.onresult = event => {
      if (current.current !== capture) return;
      const transcript = event.results[0]?.[0]?.transcript.trim();
      if (transcript) {
        void submit(transcript);
        finish(capture, "已识别 · " + transcript);
      }
    };
    recognition.onerror = () => finish(capture, "未能识别语音，可重试或输入文字。", true);
    recognition.onend = () => finish(capture, "未听清指令，可重试或输入文字。");
    capture.stop = () => recognition.stop();
    capture.ended = false;
    capture.controller.signal.addEventListener("abort", () => recognition.abort(), { once: true });
    try {
      recognition.start();
      setPhase("listening");
      setStatus(retry ? "已切换浏览器识别，请再说一次。" : "正在使用浏览器识别中文…");
    } catch {
      finish(capture, "麦克风暂不可用，请输入文字指令。", true);
    }
  }

  async function start(source: Source) {
    if (!online || current.current || (source !== "manual" && locked)) return;
    const capture: Capture = { controller: new AbortController(), source, ended: false, heard: false };
    current.current = capture;
    const { signal } = capture.controller;
    let unmeter: (() => void) | undefined;
    let stream: MediaStream | undefined;
    const release = () => {
      unmeter?.();
      unmeter = undefined;
      if (stream) releaseStream(stream);
      stream = undefined;
    };
    signal.addEventListener("abort", release, { once: true });
    setPhase("listening");
    setStatus("正在打开麦克风…");
    try {
      await engine.unlock();
      if (signal.aborted || capture.ended) return finish(capture, "");
      if (source === "manual" && (!state.cloud_asr_available || typeof MediaRecorder === "undefined")) {
        browserListen(capture);
        return;
      }
      stream = await navigator.mediaDevices.getUserMedia(micOptions);
      if (signal.aborted || capture.ended) {
        release();
        return finish(capture, "");
      }
      engine.setListening(true);
      if (source !== "manual") {
        const began = performance.now();
        let lastSpeech = began;
        unmeter = engine.monitorSpeech(stream, rms => {
          const now = performance.now();
          if (rms >= 0.023) {
            capture.heard = true;
            lastSpeech = now;
          }
          if (!capture.heard && now - began >= 4000) return finish(capture, "未检测到语音");
          if ((capture.heard && now - lastSpeech >= 1000) || now - began >= 30000) stop(capture);
        });
      }
      if (!state.cloud_asr_available || typeof MediaRecorder === "undefined") {
        browserListen(capture);
        return;
      }
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      capture.stop = () => { if (recorder.state === "recording") recorder.stop(); };
      signal.addEventListener("abort", capture.stop, { once: true });
      recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
      recorder.onerror = () => finish(capture, "录音失败，可重试或输入文字。", true);
      recorder.onstop = async () => {
        release();
        if (signal.aborted) return;
        engine.setListening(false);
        if (!chunks.length || (source !== "manual" && !capture.heard)) return finish(capture, "未检测到语音");
        setPhase("sending");
        setStatus("正在转写语音…");
        const type = recorder.mimeType || "audio/webm";
        const ext = type.includes("mp4") ? "mp4" : type.includes("ogg") ? "ogg" : "webm";
        const body = new FormData();
        body.append("file", new Blob(chunks, { type }), "speech." + ext);
        capture.sent = true;
        try {
          const res = await fetch("/api/voice/transcribe", { method: "POST", body, signal });
          if (res.ok) {
            const result = await res.json();
            if (result.status === "ok") return finish(capture, "已识别 · " + result.text);
          }
        } catch { /* Keep text input available when the service is offline. */ }
        if (signal.aborted) return;
        if (source === "manual") browserListen(capture, true);
        else finish(capture, "转写暂不可用，可按住说话或输入文字。", true);
      };
      recorder.start();
      setStatus(source === "manual" ? "正在录音，松开发送。" : "正在录音，说完后自动发送。");
    } catch {
      release();
      if (signal.aborted) return;
      if (source === "manual") browserListen(capture, true);
      else finish(capture, "麦克风暂不可用，请检查授权。");
    }
  }

  async function toggleAuto() {
    if (auto) return setAuto(false);
    if (grant.current) return;
    const attempt = new AbortController();
    grant.current = attempt;
    setArming(true);
    try {
      await engine.unlock();
      if (attempt.signal.aborted) return;
      const permission = await navigator.mediaDevices.getUserMedia(micOptions);
      releaseStream(permission);
      if (!attempt.signal.aborted) {
        setAuto(true);
        setStatus("等待正脸注视或旋钮按压");
      }
    } catch {
      if (!attempt.signal.aborted) setStatus("请允许麦克风访问以启用自动拾音。");
    } finally {
      if (grant.current === attempt) {
        grant.current = null;
        setArming(false);
      }
    }
  }

  useEffect(() => {
    const eligible = auto && online && !locked;
    const prev = previous.current;
    previous.current = { eligible, gaze, press };
    const capture = current.current;
    if (locked || !online) grant.current?.abort();
    if (capture && (!online || (capture.source !== "manual" && !eligible && !capture.sent))) {
      finish(capture, "自动拾音已停止");
    } else if (eligible && capture && capture.source !== "manual" && prev.gaze && !gaze) {
      stop(capture);
    } else if (eligible && !capture) {
      if (prev.eligible && press > prev.press) void start("encoder");
      else if (gaze && (!prev.eligible || !prev.gaze)) void start("gaze");
    }
  }, [auto, online, locked, gaze, press]);

  useEffect(() => () => {
    grant.current?.abort();
    const capture = current.current;
    current.current = null;
    capture?.controller.abort();
    engine.setListening(false);
  }, [engine]);

  const releaseManual = () => {
    if (current.current?.source === "manual") stop(current.current);
  };
  return <>
    <form className="command" onSubmit={async e => {
      e.preventDefault();
      if (text.trim() && await submit(text.trim())) setText("");
    }}>
      <Terminal size={15} />
      <input ref={input} aria-label="快捷文本指令" maxLength={512} value={text} disabled={!online}
        onChange={e => setText(e.target.value)} placeholder="输入指令，如「叠一层雨声」" />
      <button type="button" className="voice-input" disabled={!online || phase === "sending"}
        aria-label="按住说话" title="按住说话，松开发送" aria-pressed={phase === "listening"}
        onPointerDown={e => {
          if (e.button !== 0) return;
          e.preventDefault();
          e.currentTarget.setPointerCapture(e.pointerId);
          void start("manual");
        }}
        onPointerUp={releaseManual}
        onPointerCancel={() => { if (current.current?.source === "manual") finish(current.current, "录音已取消"); }}
        onClick={e => { if (e.detail === 0) { if (current.current) releaseManual(); else void start("manual"); } }}>
        <Mic size={15} />
      </button>
      <button aria-label="发送指令" disabled={!text.trim() || !online}><Send size={14} /></button>
    </form>
    <label className="gaze-input">
      <input type="checkbox" checked={auto} disabled={!online || arming || (locked && !auto)}
        onChange={() => void toggleAuto()} />注视自动拾音（Gaze-to-Talk）
    </label>
    {status && <p className="voice-status" role="status">{status}</p>}
  </>;
}
