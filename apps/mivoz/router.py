"""API de Mi Voz: texto → voz en la nube → audio guardado en data/mivoz/audios/<id>/."""
from __future__ import annotations

import json
import re
import shutil
import time
import unicodedata
import uuid
import wave
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core import common

from . import cloud

APP_ID = "mivoz"
router = APIRouter(prefix=f"/api/{APP_ID}")
AUDIOS = common.app_data(APP_ID) / "audios"
AUDIOS.mkdir(exist_ok=True)
CONFIG = common.app_data(APP_ID) / "config.json"
PCM_RATE = 44100               # HeyGen: PCM 16 bits mono


def get_pin() -> str:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))["pin"]
    except (OSError, ValueError, KeyError):
        return ""


def call(path: str, pin: str, body: dict) -> tuple[bytes, str]:
    try:
        return cloud.post(path, pin, body)
    except cloud.CloudError as e:
        raise HTTPException(e.status, str(e)) from e


def audio_dir(aid: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{10}", aid):
        raise HTTPException(400, "id inválido")
    d = AUDIOS / aid
    if not (d / "meta.json").exists():
        raise HTTPException(404, "El audio no existe")
    return d


def slug(text: str) -> str:
    s = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s)[:40].strip("-") or "audio"


class Pin(BaseModel):
    pin: str


class Speech(BaseModel):
    text: str
    engine: str = "fish"          # fish | heygen (el servicio valida los valores)
    voice: str = ""
    voice_name: str = ""
    speed: float = 1


@router.get("/status")
def status():
    return {"ready": bool(get_pin())}


@router.post("/pin")
def set_pin(req: Pin):
    call("/api/login", req.pin, {})
    CONFIG.write_text(json.dumps({"pin": req.pin}), encoding="utf-8")
    return {"ready": True}


@router.delete("/pin")
def forget_pin():
    CONFIG.unlink(missing_ok=True)
    return {"ready": False}


@router.post("/speech")
def speech(req: Speech):
    pin = get_pin()
    if not pin:
        raise HTTPException(401, "Escribe tu PIN primero.")
    body = {"text": req.text, "engine": req.engine, "voice": req.voice}
    if req.engine == "fish":
        body["speed"] = req.speed
    with common.busy():
        data, fmt = call("/api/speech", pin, body)
    if not data:
        raise HTTPException(502, "El audio llegó vacío. Intenta de nuevo.")

    aid = uuid.uuid4().hex[:10]
    d = AUDIOS / aid
    d.mkdir()
    name = "audio.wav" if fmt == "pcm" else "audio.mp3"
    if fmt == "pcm":
        with wave.open(str(d / name), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(PCM_RATE)
            w.writeframes(data)
    else:
        (d / name).write_bytes(data)
    meta = {"id": aid, "text": req.text.strip(), "voice_name": req.voice_name, "file": name, "created": time.time()}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


@router.get("/audios")
def audios():
    out = [json.loads(f.read_text(encoding="utf-8")) for f in AUDIOS.glob("*/meta.json")]
    return sorted(out, key=lambda m: m["created"], reverse=True)


@router.get("/audios/{aid}/file")
def audio_file(aid: str, dl: int = 0):
    d = audio_dir(aid)
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    path = d / meta["file"]
    return FileResponse(path, media_type="audio/wav" if path.suffix == ".wav" else "audio/mpeg",
                        filename=f"{slug(meta['text'])}-{aid[:4]}{path.suffix}" if dl else None)


@router.delete("/audios/{aid}")
def delete_audio(aid: str):
    shutil.rmtree(audio_dir(aid))
    return {"ok": True}
