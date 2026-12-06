import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Mic, Send, Terminal } from "lucide-react";
import { SpeechSegment, type CaptureSource } from "../audio/SpeechSegment";
import type { WebAudioEngine } from "../audio/WebAudioEngine";
import type { Snapshot } from "../contracts";

interface Recognition {
  lang: string;
  interimResults: boolean;
  onresult: ((event: { results: { transcript: string }[][] }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

const browser = window as Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};
const BrowserSpeech = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
type Session = { source: CaptureSource; finish: () => void; frame?: (data: Int16Array, rms: number) => void };
type UploadQueue = { controller: AbortController; tail?: Promise<void> };

interface Props {
  online: boolean;
  state: Snapshot;
  engine: WebAudioEngine;
  submit: (text: string) => Promise<boolean>;
}

export default function VoiceInput({ online, state, engine, submit }: Props) {
  const [mode, setMode] = useState<"always" | "gaze" | "off">("always");
  const alwaysOn = mode === "always";
  const gazeAuto = mode === "gaze";
  const [wake, setWake] = useState<"gaze" | "encoder" | null>(null);
  const [manual, setManual] = useState(false);
  const [recording, setRecording] = useState(false);
  const [sending, setSending] = useState(false);
  const [ready, setReady] = useState(false);
  const [preferBrowser, setPreferBrowser] = useState(false);
  const [micError, setMicError] = useState("");
  const [message, setMessage] = useState("");
  const [text, setText] = useState("");
  const session = useRef<Session | null>(null);
  const uploads = useRef<UploadQueue | null>(null);
  const gaze = state.gaze_active;
  const press = state.encoder_press_revision ?? 0;
  const previous = useRef({ eligible: false, gaze, press });
  const source = !online ? null : manual ? "manual" : gazeAuto ? wake : alwaysOn ? "always" : null;
  const useBrowser = !!BrowserSpeech && source !== "always" && (!state.cloud_asr_available || preferBrowser);
  const needsPcm = !!source && !useBrowser;

  useLayoutEffect(() => {
    if (!online) {
      setManual(false);
      setSending(false);
      setPreferBrowser(false);
      setMessage("");
      return;
    }
    const queue: UploadQueue = { controller: new AbortController() };
    uploads.current = queue;
    return () => {
      uploads.current = null;
      queue.controller.abort();
    };
  }, [online]);

  const upload = useCallback((wav: Blob) => {
    const queue = uploads.current;
    if (!queue) return;
    const { signal } = queue.controller;
    setSending(true);
    // A manual press may interrupt standby while the previous sentence is still being routed.
    const job = (queue.tail ?? Promise.resolve()).then(async () => {
      if (signal.aborted) return;
      const body = new FormData();
      body.append("file", wav, "speech.wav");
      try {
        const response = await fetch("/api/voice/transcribe", { method: "POST", body, signal });
        if (!response.ok) throw Error();
        const result = await response.json();
        if (signal.aborted) return;
        if (result.status === "no_speech") setMessage("");
        else if (result.status === "ok") {
          setMessage("已识别 · " + result.text);
          setPreferBrowser(false);
        } else if (result.status === "browser_fallback") {
          const noKey = result.reason === "no_api_key";
          setPreferBrowser(noKey);
          if (noKey) {
            setMessage(BrowserSpeech ? "云端转写暂不可用，可按住使用浏览器识别。" : "转写暂不可用，可输入文字指令。");
          } else {
            setMessage("云端转写繁忙，请再说一次或输入文字。");
          }
        } else throw Error();
      } catch {
        if (!signal.aborted) setMessage("转写暂不可用，请重试或输入文字。");
      }
    });
    queue.tail = job;
    void job.then(() => {
      if (!signal.aborted && queue.tail === job) {
        queue.tail = undefined;
        setSending(false);
      }
    });
  }, []);

  useLayoutEffect(() => {
    const eligible = online && gazeAuto;
    const prev = previous.current;
    previous.current = { eligible, gaze, press };
    if (!eligible) setWake(null);
    else if (session.current?.source !== "manual") {
      if (prev.eligible && press > prev.press) setWake(active => active ?? "encoder");
      else if (gaze && (!prev.eligible || !prev.gaze)) setWake(active => active ?? "gaze");
      else if (prev.eligible && prev.gaze && !gaze) session.current?.finish();
    }
  }, [online, gazeAuto, gaze, press]);

  useLayoutEffect(() => {
    if (!source) return;
    let ducked = false;
    const duck = (active: boolean) => {
      if (ducked === active) return;
      ducked = active;
      engine.setListening(active);
      setRecording(active);
    };
    const disarm = () => {
      duck(false);
      if (source === "manual") setManual(false);
      else if (source !== "always") setWake(null);
    };

    if (useBrowser && BrowserSpeech) {
      const recognition = new BrowserSpeech();
      recognition.lang = "zh-CN";
      recognition.interimResults = false;
      session.current = { source, finish: () => { duck(false); recognition.stop(); } };
      recognition.onresult = event => {
        const transcript = event.results[0]?.[0]?.transcript.trim();
        if (transcript) {
          setMessage("已识别 · " + transcript);
          void submit(transcript);
        }
      };
      recognition.onerror = () => { setMessage("未能识别语音，可重试或输入文字。"); disarm(); };
      recognition.onend = disarm;
      try {
        recognition.start();
        duck(true);
      } catch {
        setMessage("浏览器识别暂不可用，可输入文字指令。");
        disarm();
      }
      return () => {
        session.current = null;
        recognition.onresult = recognition.onerror = recognition.onend = null;
        recognition.abort();
        duck(false);
      };
    }

    const segment = new SpeechSegment(source);
    let ended = false;
    let feedbackTail = 0;
    const finish = () => {
      if (ended) return;
      ended = source !== "always";
      const wav = segment.takeWav();
      disarm();
      if (wav) upload(wav);
    };
    const frame = (pcm: Int16Array, rms: number) => {
      if (ended) return;
      if (source === "always") {
        if (engine.feedbackSounding) feedbackTail = 8; // also discard 160 ms of acoustic echo
        if (engine.feedbackSounding || uploads.current?.tail || feedbackTail > 0) {
          if (!engine.feedbackSounding && feedbackTail > 0) feedbackTail--;
          segment.clear();
          duck(false);
          return;
        }
      } else duck(true);
      const event = segment.push(pcm, rms);
      if (event === "speech") duck(true);
      if (event === "end") finish();
    };
    session.current = { source, finish, frame };
    return () => { session.current = null; duck(false); };
  }, [source, engine, useBrowser, upload, submit]);

  // Keep the device open across standby, speech and manual takeover. Gaze-only idle releases it.
  useEffect(() => {
    setReady(false);
    setMicError("");
    if (!needsPcm) return;
    const controller = new AbortController();
    const { signal } = controller;
    const retry = () => {
      window.removeEventListener("pointerdown", retry);
      window.removeEventListener("keydown", retry);
      void open(false);
    };
    async function open(retryOnGesture: boolean) {
      try {
        await engine.capturePcm(signal, (pcm, rms) => session.current?.frame?.(pcm, rms));
        if (!signal.aborted) { setReady(true); setMicError(""); }
      } catch {
        if (signal.aborted) return;
        if (retryOnGesture) {
          setMicError("点击页面并允许麦克风访问");
          if (navigator.userActivation?.hasBeenActive) return retry();
          window.addEventListener("pointerdown", retry, { signal });
          window.addEventListener("keydown", retry, { signal });
        } else {
          setMicError("麦克风暂不可用，请检查浏览器授权。");
          if (BrowserSpeech) setPreferBrowser(true);
        }
      }
    }
    void open(!navigator.userActivation?.hasBeenActive);
    return () => controller.abort();
  }, [engine, needsPcm]);

  const startManual = () => { setWake(null); setManual(true); setMessage(""); };
  const releaseManual = () => {
    if (session.current?.source === "manual") session.current.finish();
    else setManual(false);
  };
  function statusText() {
    if (!online) return "";
    if (recording) return manual ? "正在录音，松开发送。" : "正在录音，说完后自动发送。";
    if (sending) return "正在转写语音…";
    if (micError || message) return micError || message;
    if (!source) return gazeAuto ? "等待正脸注视或旋钮按压" : "";
    if (!engine.enabled) return "点击页面激活音频与拾音";
    if (!ready) return "正在打开麦克风…";
    return alwaysOn ? "常开拾音待命" : "等待语音…";
  }
  const hint = statusText();

  return <>
    <form className="command" onSubmit={async e => {
      e.preventDefault();
      if (text.trim() && await submit(text.trim())) setText("");
    }}>
      <Terminal size={15} />
      <input aria-label="快捷文本指令" maxLength={512} value={text} disabled={!online}
        onChange={e => setText(e.target.value)} placeholder="输入指令，如「叠一层雨声」" />
      <button type="button" className="voice-input" disabled={!online} aria-label="按住说话"
        title="按住说话，松开发送" aria-pressed={manual}
        onPointerDown={e => {
          if (e.button !== 0) return;
          e.preventDefault();
          e.currentTarget.setPointerCapture(e.pointerId);
          startManual();
        }}
        onPointerUp={releaseManual} onPointerCancel={() => setManual(false)}
        onKeyDown={e => {
          if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) startManual(); }
        }}
        onKeyUp={e => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); releaseManual(); } }}
        onClick={e => { if (e.detail === 0) { if (manual) releaseManual(); else startManual(); } }}>
        <Mic size={15} />
      </button>
      <button aria-label="发送指令" disabled={!text.trim() || !online}><Send size={14} /></button>
    </form>
    <label className="gaze-input">
      <input type="checkbox" checked={alwaysOn} disabled={!online || gazeAuto}
        onChange={e => { setMode(e.target.checked ? "always" : "off"); setMessage(""); }} />常开语音拾音
    </label>
    <label className="gaze-input">
      <input type="checkbox" checked={gazeAuto} disabled={!online}
        onChange={e => { setMode(e.target.checked ? "gaze" : "always"); setMessage(""); }} />注视自动拾音（Gaze-to-Talk）
    </label>
    {hint && <p className="voice-status" role="status">{hint}</p>}
  </>;
}
