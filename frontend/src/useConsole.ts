import { useCallback, useEffect, useRef, useState } from "react";
import type { ClientMessage, Library, Log, ServerMessage, Snapshot } from "./contracts";
import { WebAudioEngine } from "./audio/WebAudioEngine";

export function useConsole() {
  const [state, setState] = useState<Snapshot>();
  const [library, setLibrary] = useState<Library>();
  const [logs, setLogs] = useState<Log[]>([]);
  const [online, setOnline] = useState(false);
  const [notice, setNotice] = useState("");
  const [engine] = useState(() => new WebAudioEngine());
  const [audioEnabled, setAudioEnabled] = useState(false);
  const socket = useRef<WebSocket | null>(null);
  const latest = useRef<Snapshot | undefined>(undefined);
  const catalog = useRef<Library | undefined>(undefined);
  const send = useCallback((message: ClientMessage) => {
    if (socket.current?.readyState !== WebSocket.OPEN) return false;
    socket.current.send(JSON.stringify(message));
    return true;
  }, []);

  useEffect(() => {
    let alive = true,
      retry = 0,
      delay = 400,
      libraryVersion = -1,
      request = 0;
    let libraryRetry = 0;
    const controller = new AbortController();
    engine.onStateChange = () => {
      if (!alive) return;
      setAudioEnabled(engine.enabled);
      if (engine.enabled && socket.current?.readyState === WebSocket.OPEN && latest.current && catalog.current)
        engine.sync(latest.current, catalog.current);
    };
    const unlock = () => {
      if (!engine.enabled) void engine.unlock().catch(() => {});
    };
    window.addEventListener("pointerdown", unlock);
    window.addEventListener("keydown", unlock);
    const loadLibrary = async () => {
      const token = ++request;
      clearTimeout(libraryRetry);
      try {
        const res = await fetch("/api/library", { signal: controller.signal });
        if (!res.ok) throw Error();
        const result: Library = await res.json();
        if (!alive || token !== request) return;
        catalog.current = result;
        setLibrary(result);
        if (latest.current) engine.sync(latest.current, result);
      } catch {
        if (alive && token === request) {
          setNotice("曲库暂未就绪，正在重试");
          libraryRetry = window.setTimeout(loadLibrary, 1800);
        }
      }
    };
    const connect = () => {
      const address = new URL("/ws", location.href);
      address.protocol = location.protocol === "https:" ? "wss:" : "ws:";
      const ws = new WebSocket(address);
      socket.current = ws;
      ws.onmessage = (event) => {
        if (!alive) return;
        const message: ServerMessage = JSON.parse(event.data);
        if (message.type === "STATE_SNAPSHOT") {
          const next = message.payload;
          if (libraryVersion !== next.library_revision) {
            libraryVersion = next.library_revision;
            void loadLibrary();
          }
          latest.current = next;
          setState(next);
          setOnline(true);
          delay = 400;
          if (catalog.current) engine.sync(next, catalog.current);
        } else if (message.type === "BRAIN_LOG") {
          const log = message.payload;
          setLogs((previous) =>
            previous.some((l) => l.timestamp === log.timestamp && l.message === log.message)
              ? previous
              : [log, ...previous].slice(0, 100),
          );
        } else if (catalog.current) engine.command(message.payload, catalog.current);
      };
      ws.onerror = () => ws.close();
      ws.onclose = () => {
        if (!alive) return;
        setOnline(false);
        libraryVersion = -1;
        // Silence a disconnected tab; the next handshake reconciles current playback.
        if (latest.current && catalog.current)
          engine.sync({ ...latest.current, playing: false, rain_enabled: false, ambient_layer: null }, catalog.current);
        retry = window.setTimeout(connect, delay);
        delay = Math.min(delay * 2, 4000);
      };
    };
    connect();
    engine.onFinished = (elapsed_s) =>
      send({
        type: "TRACK_EVENT",
        payload: {
          event: "TRACK_FINISHED",
          elapsed_s,
          playback_revision: latest.current?.playback_revision,
        },
      });
    engine.onNotice = setNotice;
    let sentSound = false;
    const timer = window.setInterval(() => {
      if (!engine.enabled) return;
      if (engine.sounding || sentSound) {
        send({
          type: "SPECTRUM_FRAME",
          payload: { spectrum: engine.sounding ? engine.spectrum() : [0, 0, 0, 0, 0, 0] },
        });
      }
      sentSound = engine.sounding;
    }, 1000 / 12);
    return () => {
      alive = false;
      window.removeEventListener("pointerdown", unlock);
      window.removeEventListener("keydown", unlock);
      engine.onStateChange = () => {};
      clearTimeout(retry);
      clearTimeout(libraryRetry);
      clearInterval(timer);
      controller.abort();
      socket.current?.close();
      engine.dispose();
    };
  }, [engine, send]);

  useEffect(() => {
    if (!notice) return;
    const timeout = setTimeout(() => setNotice(""), 4500);
    return () => clearTimeout(timeout);
  }, [notice]);

  const rescan = async () => {
    try {
      const res = await fetch("/api/library/rescan", { method: "POST" });
      if (!res.ok) throw Error();
      setNotice("已刷新本地曲库，并请求网易云同步");
    } catch {
      setNotice("曲库刷新失败，请检查后端连接");
    }
  };
  return { state, library, logs, online, engine, audioEnabled, send, rescan, notice, setNotice };
}
