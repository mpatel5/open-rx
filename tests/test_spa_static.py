"""Single-host SPA serving for Docker / Render deploys."""

from pathlib import Path

from fastapi.testclient import TestClient

from backend.api import app
from backend.spa import frontend_dist_dir, mount_frontend_spa


def test_api_health_always_json():
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert "llm_available" in body
    assert body["message"] == "OpenRx API is running"


def test_spa_fallback_serves_index(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>OpenRx</title>", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    (assets / "app.js").write_text("console.log(1)", encoding="utf-8")

    monkeypatch.setenv("OPENRX_FRONTEND_DIST", str(dist))

    # Fresh app routes for this dist (reuse module helpers on a thin app).
    from fastapi import FastAPI

    spa_app = FastAPI()

    @spa_app.get("/api/health")
    def health():
        return {"ok": True}

    assert mount_frontend_spa(spa_app) is True
    client = TestClient(spa_app)

    assert client.get("/api/health").json() == {"ok": True}
    home = client.get("/")
    # "/" is not registered on this thin app — only catch-all + assets.
    # Exercise catch-all via a client path that hits spa_fallback.
    sign_in = client.get("/sign-in")
    assert sign_in.status_code == 200
    assert "OpenRx" in sign_in.text

    favicon = client.get("/favicon.svg")
    assert favicon.status_code == 200
    assert favicon.text == "<svg></svg>"

    asset = client.get("/assets/app.js")
    assert asset.status_code == 200
    assert "console.log" in asset.text


def test_frontend_dist_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENRX_FRONTEND_DIST", str(tmp_path))
    assert frontend_dist_dir() == Path(tmp_path)
