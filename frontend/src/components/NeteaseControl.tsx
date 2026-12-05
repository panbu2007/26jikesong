import { useEffect, useRef, useState } from "react";
import { Disc3, RefreshCw, X } from "lucide-react";
import type { NeteaseStatus } from "../contracts";

async function api<T>(path: string, method: "GET" | "POST", signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api/netease/" + path, { method, signal, cache: "no-store" });
  if (!response.ok) throw Error("网易云连接暂不可用");
  return response.json();
}

function modeLabel(status?: NeteaseStatus) {
  if (!status) return "网易云曲库";
  if (status.mode === "anonymous") return "网易云匿名畅听";
  if (status.mode === "offline") return status.syncing ? "正在连接网易云" : "离线本地模式";
  const account = status.vip ? "网易云 VIP 已连接" : "网易云已连接";
  return status.nickname ? account + " · " + status.nickname : account;
}

function AccountDialog({ status, update, close }: {
  status?: NeteaseStatus; update: (status: NeteaseStatus) => void; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [attempt, setAttempt] = useState(0);
  const [qr, setQr] = useState("");
  const [hint, setHint] = useState("正在获取二维码…");
  const [retry, setRetry] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const loggedIn = status?.mode === "vip_or_user";
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    if (loggedIn) return;
    const controller = new AbortController();
    const signal = controller.signal;
    let timer = 0;
    const failure = () => {
      if (signal.aborted) return;
      setQr(""); setHint("二维码暂不可用，请重新获取"); setRetry(true);
    };
    setQr(""); setHint("正在获取二维码…"); setRetry(false);
    const start = async () => {
      const data = await api<{ unikey: string; qr_data_url: string }>("login/qr/start", "POST", signal);
      if (signal.aborted) return;
      setQr(data.qr_data_url); setHint("请用网易云音乐 App 扫码");
      const poll = async () => {
        const result = await api<NeteaseStatus & { code: number }>(
          "login/qr/poll?unikey=" + encodeURIComponent(data.unikey), "GET", signal);
        if (signal.aborted) return;
        if (result.code === 803) { update(result); return; }
        if (result.code === 800) {
          setQr(""); setHint("二维码已过期"); setRetry(true); return;
        }
        if (result.code === 802) setHint("已扫码，请在手机上确认登录");
        timer = window.setTimeout(() => void poll().catch(failure), 1800);
      };
      timer = window.setTimeout(() => void poll().catch(failure), 1800);
    };
    void start().catch(failure);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [loggedIn, attempt, update]);

  const action = async (path: "sync" | "logout") => {
    setBusy(true); setError("");
    try { update(await api<NeteaseStatus>(path, "POST")); }
    catch { setError("操作未完成，请重试"); }
    finally { setBusy(false); }
  };
  return (
    <dialog ref={dialog} className="ncm-dialog" aria-labelledby="ncm-title" onCancel={close}
      onClick={event => { if (event.target === dialog.current) close(); }}>
      <div className="ncm-content">
        <header><h2 id="ncm-title"><Disc3 size={18} />网易云曲库</h2>
          <button className="icon-btn" aria-label="关闭网易云曲库" onClick={close}><X size={16} /></button>
        </header>
        <p className="ncm-account">{modeLabel(status)}</p>
        {!loggedIn && <div className="ncm-login">
          {qr && <img alt="网易云音乐登录二维码" src={qr} width="180" height="180" />}
          <p role="status">{hint}</p>
          {retry && <button className="small-action" onClick={() => setAttempt(n => n + 1)}>重新获取二维码</button>}
        </div>}
        <div className="ncm-sync">
          <span role="status">{status?.syncing ? "同步中" : "已同步"} · {status?.synced_tracks ?? 0} 首</span>
          <button className="text-action" disabled={busy || status?.syncing} onClick={() => void action("sync")}>
            <RefreshCw size={13} className={status?.syncing ? "spin" : ""} />同步网易云曲库
          </button>
        </div>
        {(error || status?.last_error) && <p role="status">{error || status?.last_error}</p>}
        {loggedIn && <button className="text-action" disabled={busy} onClick={() => void action("logout")}>退出登录</button>}
      </div>
    </dialog>
  );
}

export default function NeteaseControl({ online, revision }: { online: boolean; revision: number }) {
  const [status, setStatus] = useState<NeteaseStatus>();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!online) { setOpen(false); setStatus(undefined); return; }
    const controller = new AbortController();
    let timer = 0;
    const refresh = async () => {
      let delay = 4000;
      try {
        const value = await api<NeteaseStatus>("status", "GET", controller.signal);
        if (controller.signal.aborted) return;
        setStatus(value);
        delay = value.syncing || open ? 2000 : 15000;
      } catch { /* The WebSocket handles backend reconnects. */ }
      if (!controller.signal.aborted) timer = window.setTimeout(refresh, delay);
    };
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [online, revision, open]);
  return <>
    <button className="ncm-pill" disabled={!online} aria-haspopup="dialog" aria-expanded={open}
      title="网易云曲库 · 扫码登录与同步" onClick={() => setOpen(true)}>
      <Disc3 size={13} /><span>{modeLabel(status)}</span>
    </button>
    {open && <AccountDialog status={status} update={setStatus} close={() => setOpen(false)} />}
  </>;
}
