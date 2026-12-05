import asyncio
from collections import deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, Query, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from . import schemas as s
from .config import DATA_DIR, ROOT, Settings
from .core.state_machine import StateMachine
from .hardware.serial_bridge import SerialBridge
from .library_scanner import LibraryScanner
from .memory.hippocampus import Hippocampus
from .voice.asr_tts import transcribe

WS_DISCONNECT_ERRORS = (WebSocketDisconnect, RuntimeError, asyncio.CancelledError)


class Hub:
    """One writer per socket. Slow or closed subscribers cannot hold up the instrument."""
    def __init__(self):
        self.clients: set[asyncio.Queue] = set()
        self.logs: deque[str] = deque(maxlen=32)

    def broadcast(self, message: s.ServerMessage) -> None:
        wire = message.model_dump_json(by_alias=True)
        if isinstance(message, s.BrainLog):
            self.logs.append(wire)
        for queue in self.clients.copy():
            if queue.full():
                self.clients.remove(queue)
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
            else:
                queue.put_nowait(wire)

    async def send(self, ws: WebSocket, queue: asyncio.Queue):
        with suppress(*WS_DISCONNECT_ERRORS):
            while (wire := await queue.get()) is not None:
                await ws.send_text(wire)
            await ws.close(code=1013, reason="reconnect for current snapshot")


def create_app(settings: Settings | None = None, *, library_dir: Path = ROOT / "audio_library",
               memory_path: Path = DATA_DIR / "hippocampus.json", hardware: bool = True,
               http_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    settings = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        hub = Hub()
        library = LibraryScanner(library_dir)
        memory = Hippocampus(DATA_DIR / "innate_priors.json", memory_path, settings.DEFAULT_TRANSITION_MODE)
        machine = StateMachine(settings, library, memory, hub.broadcast, http_transport)
        bridge = SerialBridge(settings.ESP32_SERIAL_PORT, settings.ESP32_BAUDRATE)
        app.state.machine, app.state.hub = machine, hub
        machine.log("FAST_BRAIN", "状态总线就绪 · 等待 ESP32 心跳")
        machine.log("SLOW_BRAIN", f"海马体载入 {len(memory.state.synapses)} 条突触")
        machine.log("FAST_BRAIN", f"曲库扫描完成 · {len(library.library.profiles)} 个声场簇")

        async def clock():
            while True:
                await asyncio.sleep(0.12)
                machine.tick()

        # A slow cloud reply must not queue up sensor or track events on the same socket.
        app.state.utterances = asyncio.Queue()

        async def slow_brain():
            while True:
                text, activity, pairing = await app.state.utterances.get()
                await machine.route_utterance(text, activity, pairing)

        tasks = [asyncio.create_task(clock()), asyncio.create_task(slow_brain())]
        if hardware:
            tasks.append(asyncio.create_task(bridge.run(
                machine.on_serial, machine.disconnected, lambda: (machine.oled_revision, machine.state.oled_state))))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await machine.vision.close()
            await machine.voice.close()

    app = FastAPI(title="SynapBox", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
                       allow_methods=["GET", "POST"], allow_headers=["*"])
    app.mount("/audio", StaticFiles(directory=library_dir), name="audio")

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "service": "SynapBox", "serial_connected": app.state.machine.state.serial_connected}

    @app.get("/api/state", response_model=s.SystemStateSnapshot)
    async def state():
        return app.state.machine.state

    @app.get("/api/camera/stream")
    async def camera_stream():
        vision = app.state.machine.vision
        headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        if not vision.live:
            return Response(status_code=423 if vision.state.oled_state.privacy_lock else 204, headers=headers)
        return StreamingResponse(vision.mjpeg(vision.camera.generation),
                                 media_type="multipart/x-mixed-replace; boundary=frame", headers=headers)

    @app.post("/api/voice/transcribe")
    async def voice_input(file: UploadFile):
        machine = app.state.machine
        if not machine.router.remote_enabled:
            return {"status": "browser_fallback", "reason": "no_api_key", "text": "", "route": None}
        pairing, activity = machine.vision.capture(), machine.state.activity
        try:
            text = await transcribe(settings, file, http_transport)
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError, TypeError, KeyError):
            machine.log("SLOW_BRAIN", "语音转写暂不可用 · 切换浏览器识别或文本输入")
            return {"status": "browser_fallback", "reason": "asr_unavailable", "text": "", "route": None}
        return {"status": "ok", "text": text, "route": await machine.route_utterance(text, activity, pairing)}

    @app.get("/api/voice/tts")
    async def voice_output(text: Annotated[str, Query(min_length=1, max_length=15, pattern=r"\S")]):
        audio = await app.state.machine.voice.synthesize(text.strip())
        if not audio:
            return Response(status_code=204, headers={"X-Audio-Fallback": "chime", "Cache-Control": "no-store"})
        return Response(content=audio, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/library", response_model=s.AudioLibrary)
    async def library():
        return app.state.machine.library.library

    @app.post("/api/library/rescan", response_model=s.AudioLibrary)
    async def rescan():
        machine = app.state.machine
        library = machine.library.rescan()
        machine.state.library_revision += 1
        if not machine.state.playing:
            profile = machine.state.current_profile
            working = machine.state.working_memory
            _, match = machine.library.match_track(working.override_track if working.active else None, profile)
            machine.state.current_track = match or machine.library.next_track(profile)
            machine.state.oled_state.title = machine.library.title(profile, machine.state.current_track)
        count = sum(len(p.tracks) for p in library.profiles) + len(library.ambient_tracks)
        machine.log("FAST_BRAIN", f"曲库已刷新 · {count} 个本地音频文件")
        machine.snapshot()
        return library

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        try:
            await ws.accept()
        except WS_DISCONNECT_ERRORS:
            return
        hub, machine = app.state.hub, app.state.machine
        queue = asyncio.Queue(maxsize=96)
        # Register and seed synchronously so no live transition can slip past the handshake.
        hub.clients.add(queue)
        queue.put_nowait(s.SnapshotMessage(payload=machine.state).model_dump_json(by_alias=True))
        for item in hub.logs:
            queue.put_nowait(item)

        async def receive():
            while True:
                try:
                    raw = await ws.receive_text()
                except WS_DISCONNECT_ERRORS:
                    return
                try:
                    message = s.client_adapter.validate_json(raw)
                except ValidationError as exc:
                    error = exc.errors(include_input=False, include_url=False)[0]
                    machine.log("FAST_BRAIN", f"消息校验失败 · {error['loc']} {error['type']}")
                    continue
                if isinstance(message, s.UserUtterance) and machine.router.remote_enabled:
                    app.state.utterances.put_nowait((message.payload.text.strip(), machine.state.activity,
                                                     machine.vision.capture()))
                else:
                    await machine.handle(message)

        tasks = [asyncio.create_task(hub.send(ws, queue)), asyncio.create_task(receive())]
        # The ASGI transport can cancel the endpoint during either wait or cleanup.
        with suppress(asyncio.CancelledError):
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                hub.clients.discard(queue)
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    return app


app = create_app()
