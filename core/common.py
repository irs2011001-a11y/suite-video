"""Utilidades compartidas por todas las apps de la suite."""
from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"          # datos por app: data/<app_id>/...
FONTS = ROOT / "fonts"        # fuentes libres compartidas (ffmpeg: fontsdir=fonts)

_busy = 0
_lock = threading.Lock()


def app_data(app_id: str) -> Path:
    d = DATA / app_id
    d.mkdir(parents=True, exist_ok=True)
    return d


@contextmanager
def busy():
    """Marca trabajo en curso: el servidor no se apaga solo mientras haya algo ejecutándose."""
    global _busy
    with _lock:
        _busy += 1
    try:
        yield
    finally:
        with _lock:
            _busy -= 1


def is_busy() -> bool:
    return _busy > 0
