"""Serve the Vite SPA from frontend/dist when present (single-host Render deploys)."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

_REPO_ROOT = Path(__file__).resolve().parents[1]


def frontend_dist_dir() -> Path:
    override = (os.environ.get("OPENRX_FRONTEND_DIST") or "").strip()
    if override:
        return Path(override)
    return _REPO_ROOT / "frontend" / "dist"


def frontend_index_path() -> Path | None:
    index = frontend_dist_dir() / "index.html"
    return index if index.is_file() else None


def mount_frontend_spa(app: FastAPI) -> bool:
    """
    Mount hashed assets + SPA fallback.

    Returns True when the UI is available. Call this *after* all API routes are
    registered so ``/{path}`` does not shadow ``/api/...``.
    """
    dist = frontend_dist_dir()
    index = dist / "index.html"
    if not index.is_file():
        return False

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="frontend-assets")

    reserved_prefixes = ("api/", "docs", "redoc", "openapi.json")

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        cleaned = (full_path or "").lstrip("/")
        if cleaned == "api" or cleaned.startswith(reserved_prefixes):
            raise HTTPException(status_code=404, detail="Not Found")

        candidate = (dist / cleaned).resolve()
        try:
            candidate.relative_to(dist.resolve())
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Not Found") from exc

        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index)

    return True
