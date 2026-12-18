from secrets import token_urlsafe

from fastapi.testclient import TestClient
import pytest

from backend.app.main import create_app


def production(monkeypatch):
    password = token_urlsafe(32)
    monkeypatch.setenv("MM_APP_ENV", "production")
    monkeypatch.setenv("MM_PUBLIC_ORIGIN", "https://api.example.test")
    monkeypatch.setenv("MM_FRONTEND_ORIGIN", "https://app.example.test")
    monkeypatch.setenv("MM_WORKSPACE_PASSWORD", password)
    return password


def test_production_protects_recordings_and_credentials(tmp_path, monkeypatch):
    password = production(monkeypatch)
    with TestClient(create_app(tmp_path, run_worker=False), base_url="https://api.example.test") as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/health", headers={"Host": "wrong.example.test"}).status_code == 400
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/access").status_code == 401
        for path in ("/api/v1/meetings", "/api/v1/meetings/private/audio", "/api/v1/generation/providers"):
            response = client.get(path, headers={"Origin": "https://app.example.test"})
            assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
            assert response.headers["access-control-allow-origin"] == "https://app.example.test"
        response = client.get("/access", auth=("meetingmind", password), follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "https://app.example.test/"
        cookie = response.headers["set-cookie"]
        assert all(value in cookie for value in ("__Host-meetingmind=", "HttpOnly", "Secure", "SameSite=lax"))
        assert password not in cookie
        assert client.get("/api/v1/meetings").status_code == 200
        assert client.post("/api/v1/demo", headers={"Origin": "https://other.example.test"}).status_code == 403
        assert client.post("/api/v1/demo", headers={"Origin": "https://app.example.test"}).status_code == 201
        client.cookies.clear()
        assert client.get("/api/v1/meetings").status_code == 401


def test_production_cannot_start_without_secret(tmp_path, monkeypatch):
    production(monkeypatch)
    monkeypatch.delenv("MM_WORKSPACE_PASSWORD")
    with pytest.raises(RuntimeError, match="MM_WORKSPACE_PASSWORD"):
        create_app(tmp_path, run_worker=False)


def test_same_origin_frontend_serves_spa_and_keeps_api_gated(tmp_path, monkeypatch):
    production(monkeypatch)
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<h1>MeetingMind</h1>", encoding="utf-8")
    (dist / "assets" / "test.js").write_text("export {};", encoding="utf-8")
    monkeypatch.setenv("MM_FRONTEND_DIR", str(dist))
    with TestClient(create_app(tmp_path / "storage", run_worker=False), base_url="https://api.example.test") as client:
        assert "MeetingMind" in client.get("/meetings/example").text
        assert client.get("/assets/test.js").text == "export {};"
        assert client.get("/api/v1/unknown").status_code == 401
