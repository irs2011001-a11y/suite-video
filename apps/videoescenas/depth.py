"""Mapas de profundidad para el paralaje 2.5D (modelo local, descarga única ~100 MB)."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from . import images

WORKER = Path(__file__).with_name("depthworker.py")


def generate(items: list[dict], progress) -> None:
    """items: [{image, out}]. progress(done, total)."""
    if not images.available():
        raise RuntimeError("Entorno de IA no instalado (data/spike/venv); el paralaje no está disponible.")
    jobs = [{"image": str(i["image"]), "out": str(i["out"])} for i in items]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(jobs, f)
        jf = f.name
    try:
        p = subprocess.Popen([str(images.IMG_PY), str(WORKER), jf, str(images.CACHE)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, errors="replace")
        tail: list[str] = []
        for line in p.stdout:  # type: ignore[union-attr]
            line = line.strip()
            if line.startswith("DONE "):
                progress(int(line.split()[1]) + 1, len(jobs))
            elif line:
                tail = (tail + [line])[-12:]
        if p.wait() != 0:
            raise RuntimeError("Mapa de profundidad falló: " + " | ".join(tail[-4:]))
    finally:
        Path(jf).unlink(missing_ok=True)
