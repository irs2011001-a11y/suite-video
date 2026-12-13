"""Servidor único de Suite Video.

Descubre cada carpeta apps/<id>/ que tenga app.json y router.py:
  - monta su router de API (apps/<id>/router.py → variable `router`)
  - sirve su interfaz (apps/<id>/static/) en /<id>/
La pantalla principal (core/static) lista las apps encontradas.
"""
from __future__ import annotations

import importlib
import json
import os
import threading
import time

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import common

app = FastAPI(title="Suite Video")
apps_meta: list[dict] = []

IDLE_LIMIT = 90        # s sin latidos de la ventana → apagar
STARTUP_GRACE = 180    # s para que la ventana abra por primera vez
_last_ping = time.time()
_seen_ping = False


def load_apps() -> None:
    for d in sorted((common.ROOT / "apps").iterdir()):
        manifest = d / "app.json"
        if not (d.is_dir() and manifest.exists()):
            continue
        try:
            meta = json.loads(manifest.read_text(encoding="utf-8"))
            mod = importlib.import_module(f"apps.{d.name}.router")
            app.include_router(mod.router)
            if (d / "static").exists():
                app.mount(f"/{d.name}", StaticFiles(directory=d / "static", html=True), name=d.name)
            meta.update(id=d.name, url=f"/{d.name}/")
            apps_meta.append(meta)
        except Exception as e:  # una app rota no tumba la suite
            print(f"[suite] no se pudo cargar '{d.name}': {e}", flush=True)


@app.get("/api/_ping")
def ping():
    global _last_ping, _seen_ping
    _last_ping, _seen_ping = time.time(), True
    return {"ok": True}


@app.get("/api/_apps")
def list_apps():
    return apps_meta


def _watchdog() -> None:
    while True:
        time.sleep(5)
        limit = IDLE_LIMIT if _seen_ping else STARTUP_GRACE
        if time.time() - _last_ping > limit and not common.is_busy():
            os._exit(0)


@app.on_event("startup")
def _start() -> None:
    if os.environ.get("SUITE_AUTOEXIT", "1") == "1":
        threading.Thread(target=_watchdog, daemon=True).start()


load_apps()
app.mount("/", StaticFiles(directory=common.ROOT / "core" / "static", html=True), name="home")
