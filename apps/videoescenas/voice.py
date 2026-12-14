"""Voz en off local y gratuita. Motor actual: voces de Windows (SAPI). Intercambiable (p. ej. Piper)."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

PS1 = Path(__file__).with_name("sapi.ps1")
CULTURE = {"es": "es-MX", "en": "en-US"}


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, check=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def synth(text: str, lang: str, out: Path, rate: int = 0) -> float:
    """Genera `out` (wav) y devuelve su duración en segundos."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
        tmp = f.name
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1),
             "-TextFile", tmp, "-Out", str(out), "-Culture", CULTURE.get(lang, "es-MX"), "-Rate", str(rate)],
            capture_output=True, text=True)
        if r.returncode != 0 or not out.exists():
            raise RuntimeError(f"Voz falló: {(r.stderr or r.stdout)[-400:]}")
    finally:
        Path(tmp).unlink(missing_ok=True)
    return duration(out)
