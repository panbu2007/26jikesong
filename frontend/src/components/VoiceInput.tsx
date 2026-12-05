import { useEffect, useRef, useState } from "react";
import { Mic } from "lucide-react";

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
type Capture = { controller: AbortController; held: boolean; stop?: () => void };

interface Props {
  online: boolean;
  cloud: boolean;
  unlock: () => Promise<void>;
  submit: (text: string) => Promise<boolean>;
  status: (text: string) => void;
  focusText: () => void;
}

export default function VoiceInput({ online, cloud, unlock, submit, status, focusText }: Props) {
  const current = useRef<Capture | null>(null);
  const [phase, setPhase] = useState<"idle" | "listening" | "sending">("idle");
  useEffect(() => {
    setPhase("idle");
    return () => {
      const capture = current.current;
      current.current = null;
      capture?.controller.abort();
    };
  }, [online]);

  const finish = (capture: Capture, message: string, useText = false) => {
    if (current.current !== capture) return;
    current.current = null;
    capture.controller.abort();
    setPhase("idle");
    status(message);
    if (useText) focusText();
  };

  const browserListen = (capture: Capture, retry = false) => {
    const browser = window as Window & {
      SpeechRecognition?: new () => Recognition;
      webkitSpeechRecognition?: new () => Recognition;
    };
    const Speech = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
    if (!Speech) return finish(capture, "语音识别暂不可用，请输入文字指令。", true);
    const recognition = new Speech();
    recognition.lang = "zh-CN";
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      if (current.current !== capture) return;
      const text = event.results[0]?.[0]?.transcript.trim();
      if (text) {
        void submit(text);
        finish(capture, "已识别 · " + text);
      }
    };
    recognition.onerror = () => finish(capture, "未能识别语音，请重试或输入文字。", true);
    recognition.onend = () => finish(capture, "未听清指令，可重试或输入文字。", true);
    capture.controller.signal.addEventListener("abort", () => recognition.abort(), { once: true });
    capture.stop = () => recognition.stop();
    try {
      recognition.start();
      setPhase("listening");
      status(retry ? "已切换浏览器识别，请再说一次。" : "正在使用浏览器识别中文…");
    } catch {
      finish(capture, "麦克风暂不可用，请输入文字指令。", true);
    }
  };

  const start = async () => {
    if (!online || current.current) return;
    const capture: Capture = { controller: new AbortController(), held: true };
    current.current = capture;
    void unlock().catch(() => {});
    if (!cloud || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      browserListen(capture);
      return;
    }
    setPhase("listening");
    status("正在打开麦克风…");
    let stream: MediaStream | undefined;
    const releaseMic = () => stream?.getTracks().forEach((track) => track.stop());
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true } });
      if (current.current !== capture || !capture.held) {
        releaseMic();
        return finish(capture, "麦克风已就绪，请按住按钮说话。");
      }
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      capture.stop = () => { if (recorder.state === "recording") recorder.stop(); };
      capture.controller.signal.addEventListener("abort", () => {
        if (recorder.state === "recording") recorder.stop();
        releaseMic();
      }, { once: true });
      recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => finish(capture, "录音失败，请重试或输入文字。", true);
      recorder.onstop = async () => {
        releaseMic();
        if (current.current !== capture) return;
        setPhase("sending");
        status("正在转写语音…");
        const type = recorder.mimeType || "audio/webm";
        const ext = type.includes("mp4") ? "mp4" : type.includes("ogg") ? "ogg" : "webm";
        const body = new FormData();
        body.append("file", new Blob(chunks, { type }), "speech." + ext);
        try {
          const res = await fetch("/api/voice/transcribe", { method: "POST", body, signal: capture.controller.signal });
          if (res.ok) {
            const result = await res.json();
            if (result.status === "ok") return finish(capture, "已识别 · " + result.text);
          }
        } catch { /* Browser recognition can still be available when the server is offline. */ }
        if (current.current === capture) browserListen(capture, true);
      };
      recorder.start();
      status("正在录音，松开发送。");
    } catch {
      releaseMic();
      if (current.current === capture) browserListen(capture, true);
    }
  };

  const release = () => {
    if (current.current) {
      current.current.held = false;
      current.current.stop?.();
    }
  };
  return <button type="button" className="voice-input" disabled={!online || phase === "sending"}
    aria-label="按住说话" title="按住说话，松开发送" aria-pressed={phase === "listening"}
    onPointerDown={(e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.currentTarget.setPointerCapture(e.pointerId);
      void start();
    }}
    onPointerUp={release}
    onPointerCancel={() => { if (current.current) finish(current.current, "录音已取消"); }}
    onClick={(e) => { if (e.detail === 0) { if (current.current) release(); else void start(); } }}>
    <Mic size={15} />
  </button>;
}
