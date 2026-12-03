import httpx
import pytest
from httpx import AsyncClient

from app import main, plex
from app.config import Settings


SECTIONS = """<MediaContainer>
    <Directory key="7"><Location path="/media/movies" /></Directory>
    <Directory key="12"><Location path="/media/series/Shows" /></Directory>
    <Directory key="3"><Location path="/media/movies-archive" /></Directory>
</MediaContainer>"""


def client_with_settings(**kwargs):
    defaults = {"plex_url": "", "plex_token": ""}
    defaults.update(kwargs)
    main.app.state.settings = Settings(**defaults)
    transport = httpx.ASGITransport(app=main.app, client=("127.0.0.1", 50000))
    return AsyncClient(transport=transport, base_url="http://autotor")


@pytest.mark.asyncio
async def test_scan_discovers_shared_libraries_and_requests_file_scans(monkeypatch):
    calls = []

    def plex_server(request):
        calls.append(request.url.path)
        assert request.method == "GET"
        assert request.headers["X-Plex-Token"] == "private-token"
        assert not request.url.query
        return httpx.Response(200, text=SECTIONS if request.url.path.endswith("/sections") else "")

    transport = httpx.MockTransport(plex_server)
    monkeypatch.setattr(plex.httpx, "AsyncClient", lambda **kwargs: AsyncClient(transport=transport, **kwargs))
    async with client_with_settings(plex_url="http://plex:32400", plex_token="private-token") as client:
        status = await client.get("/api/plex")
        response = await client.post("/api/plex/scan")
    assert status.json() == {"configured": True}
    assert response.status_code == 202
    assert "private-token" not in response.text
    assert set(calls) == {"/library/sections", "/library/sections/7/refresh", "/library/sections/12/refresh"}


@pytest.mark.asyncio
async def test_scan_requires_a_plex_token():
    async with client_with_settings(plex_url="http://plex:32400") as client:
        status = await client.get("/api/plex")
        response = await client.post("/api/plex/scan")
    assert status.json() == {"configured": False}
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_scan_reports_when_a_library_failed_after_another_started(monkeypatch):
    def plex_server(request):
        if request.url.path.endswith("/sections"):
            return httpx.Response(200, text=SECTIONS)
        return httpx.Response(500 if request.url.path.endswith("/7/refresh") else 200)

    transport = httpx.MockTransport(plex_server)
    monkeypatch.setattr(plex.httpx, "AsyncClient", lambda **kwargs: AsyncClient(transport=transport, **kwargs))
    async with client_with_settings(plex_url="http://plex:32400", plex_token="private-token") as client:
        response = await client.post("/api/plex/scan")
    assert response.status_code == 502
    assert "accepted 1 of 2" in response.json()["detail"]
