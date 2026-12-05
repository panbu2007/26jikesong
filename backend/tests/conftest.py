import pytest
import pyncm

from backend.netease.client import NeteaseClient


@pytest.fixture(autouse=True)
def offline_music_by_default(monkeypatch, tmp_path):
    # Integration tests explicitly inject a client with mocked SDK calls and a private data directory.
    monkeypatch.setattr("backend.app.NeteaseClient",
                        lambda settings, directory: NeteaseClient(settings, tmp_path / "offline-netease", enabled=False))
    def no_public_api(*args, **kwargs):
        pytest.fail("测试中的网易云请求必须使用 Mock")
    monkeypatch.setattr(pyncm.Session, "request", no_public_api)
