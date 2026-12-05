from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Path, Query, Request, Response
from fastapi.responses import StreamingResponse

from .client import NeteaseClient, Unavailable

router = APIRouter(prefix="/api/netease")
NO_STORE = {"Cache-Control": "no-store"}


@router.get("/status")
async def status(request: Request):
    return request.app.state.netease.status()


@router.post("/sync", status_code=202)
async def sync(request: Request):
    client = request.app.state.netease
    client.schedule_sync()
    return client.status()


@router.post("/login/qr/start")
async def qr_start(request: Request, response: Response):
    response.headers.update(NO_STORE)
    return await request.app.state.netease.start_qr()


@router.get("/login/qr/poll")
async def qr_poll(request: Request, response: Response, unikey: Annotated[str, Query(min_length=1, max_length=256)]):
    response.headers.update(NO_STORE)
    client = request.app.state.netease
    code = await client.poll_qr(unikey)
    return {"code": code, **client.status()}


@router.post("/logout")
async def logout(request: Request):
    client = request.app.state.netease
    await client.logout()
    return client.status()


class AudioStream(StreamingResponse):
    def __init__(self, upstream: httpx.Response, headers: dict):
        self.upstream = upstream
        body = upstream.aiter_bytes() if upstream.is_stream_consumed else upstream.aiter_raw()
        super().__init__(body, status_code=upstream.status_code, headers=headers)

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self.upstream.aclose()


@router.get("/stream/{song_id}")
@router.head("/stream/{song_id}")
async def stream(request: Request, song_id: Annotated[int, Path(gt=0)]):
    netease: NeteaseClient = request.app.state.netease
    if netease.session is None and netease.status()["syncing"]:
        await netease.connect()
    cdn: httpx.AsyncClient = request.app.state.netease_cdn
    headers = {"Accept-Encoding": "identity", "Referer": "https://music.163.com/"}
    if byte_range := request.headers.get("range"):
        headers["Range"] = byte_range
    for rates in ((320000, 128000), (128000,)):
        link = (await netease.audio_links([song_id], bitrates=rates)).get(song_id)
        if not link:
            raise HTTPException(404, "当前会话没有可播音源")
        try:
            upstream = await cdn.send(cdn.build_request(request.method, link.url, headers=headers), stream=True)
        except httpx.HTTPError:
            raise Unavailable("网易云音频连接失败") from None
        if upstream.status_code not in (403, 404) or link.requested_bitrate == 128000:
            break
        await upstream.aclose()
    forwarded = {k: upstream.headers[k] for k in ("content-type", "content-length", "content-range",
                 "accept-ranges", "content-encoding") if k in upstream.headers}
    if upstream.status_code == 206 and forwarded.get("content-range", "").startswith("bytes "):
        forwarded.setdefault("accept-ranges", "bytes")
    forwarded["Cache-Control"] = "private, no-store"
    if upstream.status_code not in (200, 206):
        await upstream.aclose()
        if upstream.status_code == 416:
            return Response(status_code=416, headers={k: v for k, v in forwarded.items() if k == "content-range"})
        raise HTTPException(502, "网易云音频暂不可用")
    mime = forwarded.get("content-type", "").split(";")[0].lower()
    if mime in ("", "application/octet-stream", "binary/octet-stream"):
        forwarded["content-type"] = {"aac": "audio/aac", "m4a": "audio/mp4", "flac": "audio/flac",
                                     "ogg": "audio/ogg"}.get(link.format, "audio/mpeg")
    elif not mime.startswith("audio/"):
        await upstream.aclose()
        raise HTTPException(502, "上游未返回音频")
    if request.method == "HEAD":
        await upstream.aclose()
        response = Response(status_code=upstream.status_code, headers=forwarded)
        if "content-length" not in forwarded:
            del response.headers["content-length"]
        return response
    return AudioStream(upstream, forwarded)
