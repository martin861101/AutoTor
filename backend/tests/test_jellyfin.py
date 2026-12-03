import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings


def client_with_settings(**kwargs):
    defaults = {"jellyfin_url": "", "jellyfin_api_key": ""}
    defaults.update(kwargs)
    main.app.state.settings = Settings(**defaults)
    return TestClient(main.app, client=("127.0.0.1", 50000))


def mock_jellyfin(monkeypatch, handler):
    client_class = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(main.httpx, "AsyncClient", lambda **kwargs: client_class(transport=transport, **kwargs))


def test_status_exposes_configuration_without_credentials():
    client = client_with_settings(jellyfin_url="http://jellyfin:8096", jellyfin_api_key="private-key")
    assert client.get("/api/jellyfin").json() == {"configured": True}


@pytest.mark.parametrize("settings", [{}, {"jellyfin_url": "http://jellyfin:8096"}, {"jellyfin_api_key": "key"}])
def test_refresh_requires_complete_configuration(settings):
    client = client_with_settings(**settings)
    assert client.get("/api/jellyfin").json() == {"configured": False}
    response = client.post("/api/jellyfin/refresh")
    assert response.status_code == 503
    assert "Configure" in response.json()["detail"]


def test_refresh_preserves_base_path_and_authenticates_on_backend(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "POST"
        assert str(request.url) == "http://jellyfin:8096/jellyfin/Library/Refresh"
        assert request.headers["Authorization"] == 'MediaBrowser Token="private-key"'
        assert "X-Emby-Token" not in request.headers
        assert "private-key" not in str(request.url)
        return httpx.Response(204)

    mock_jellyfin(monkeypatch, handler)
    client = client_with_settings(jellyfin_url="http://jellyfin:8096/jellyfin/", jellyfin_api_key="private-key")
    response = client.post("/api/jellyfin/refresh")
    assert response.status_code == 202
    assert "refresh requested" in response.json()["message"]
    assert len(requests) == 1
    assert "private-key" not in response.text


@pytest.mark.parametrize("status,detail", [(401, "API key"), (403, "API key"), (404, "base path"), (500, "try again"), (302, "try again")])
def test_refresh_reports_jellyfin_errors_without_exposing_response(monkeypatch, status, detail):
    mock_jellyfin(monkeypatch, lambda _request: httpx.Response(status, text="sensitive upstream response", headers={"Location": "http://other-server"}))
    client = client_with_settings(jellyfin_url="http://jellyfin:8096", jellyfin_api_key="private-key")
    response = client.post("/api/jellyfin/refresh")
    assert response.status_code == 502
    assert detail in response.json()["detail"]
    assert "sensitive" not in response.text


@pytest.mark.parametrize("error,status,detail", [(httpx.ReadTimeout, 504, "may still be running"), (httpx.ConnectError, 502, "Could not reach")])
def test_refresh_reports_connection_failures(monkeypatch, error, status, detail):
    def handler(request):
        raise error("private connection details", request=request)

    mock_jellyfin(monkeypatch, handler)
    client = client_with_settings(jellyfin_url="http://jellyfin:8096", jellyfin_api_key="private-key")
    response = client.post("/api/jellyfin/refresh")
    assert response.status_code == status
    assert detail in response.json()["detail"]
    assert "private" not in response.text


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://user:password@jellyfin:8096", "http://jellyfin:8096?api_key=key"])
def test_refresh_rejects_invalid_server_urls(url):
    client = client_with_settings(jellyfin_url=url, jellyfin_api_key="key")
    assert client.post("/api/jellyfin/refresh").status_code == 503


def test_refresh_remains_restricted_to_trusted_networks():
    main.app.state.settings = Settings(trusted_networks="127.0.0.0/8")
    client = TestClient(main.app, client=("203.0.113.10", 50000))
    assert client.post("/api/jellyfin/refresh").status_code == 403
