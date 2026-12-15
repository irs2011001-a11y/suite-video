"""Imágenes por IA local (SD-Turbo en CPU, ~1 min/imagen). Corre en un proceso aparte con su propio entorno."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from core import common

WORKER = Path(__file__).with_name("imgworker.py")
IMG_PY = Path(os.environ.get("SUITE_IMG_PY", common.DATA / "spike" / "venv" / "Scripts" / "python.exe"))
CACHE = common.DATA / "spike" / "hf"

STYLE_DEFAULT = ("flat vector cartoon, thick black outlines, solid bright colors, simple shapes, "
                 "children's book illustration, plain light background")
SIZES = {"16:9": (640, 360), "9:16": (360, 640), "1:1": (512, 512)}


def available() -> bool:
    return IMG_PY.exists()


def build_prompt(character: dict | list, scene_prompt: str, style: str) -> str:
    """character: un personaje (dict) o la lista de personajes presentes en la escena."""
    chars = character if isinstance(character, list) else [character or {}]
    descs = [c.get("description", "").strip() for c in chars if c.get("description", "").strip()]
    parts = [" and ".join(descs), scene_prompt.strip(), (style or STYLE_DEFAULT).strip()]
    return ", ".join(p for p in parts if p)


def generate(items: list[dict], aspect: str, seed: int, progress) -> None:
    """items: [{prompt, out}]. progress(done, total)."""
    if not available():
        raise RuntimeError("Entorno de IA de imágenes no instalado (data/spike/venv). Sube imágenes propias.")
    w, h = SIZES.get(aspect, SIZES["16:9"])
    jobs = [{"prompt": i["prompt"], "out": str(i["out"]), "seed": seed, "w": w, "h": h,
             **({"init": str(i["init"]), "strength": i.get("strength", 0.6)} if i.get("init") else {})} for i in items]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(jobs, f)
        jf = f.name
    try:
        p = subprocess.Popen([str(IMG_PY), str(WORKER), jf, str(CACHE)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, errors="replace")
        tail: list[str] = []
        for line in p.stdout:  # type: ignore[union-attr]
            line = line.strip()
            if line.startswith("DONE "):
                progress(int(line.split()[1]) + 1, len(jobs))
            elif line:
                tail = (tail + [line])[-12:]
        if p.wait() != 0:
            raise RuntimeError("Generación de imágenes falló: " + " | ".join(tail[-4:]))
    finally:
        Path(jf).unlink(missing_ok=True)
