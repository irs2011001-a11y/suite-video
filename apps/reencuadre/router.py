"""API de Reencuadre: subir video → vista previa → exportar en otro formato."""
from __future__ import annotations

import shutil
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core import common

from . import frame

APP_ID = "reencuadre"
router = APIRouter(prefix=f"/api/{APP_ID}")
JOBS = common.app_data(APP_ID) / "jobs"
JOBS.mkdir(exist_ok=True)
state: dict[str, dict] = {}


def job_dir(jid: str) -> Path:
    if not jid.isalnum():
        raise HTTPException(400, "id inválido")
    d = JOBS / jid
    if not d.exists():
        raise HTTPException(404, "Job no existe")
    return d


@router.post("/upload")
async def upload(file: UploadFile = File(...)):
    jid = uuid.uuid4().hex[:10]
    d = JOBS / jid
    d.mkdir(parents=True)
    ext = Path(file.filename or "v.mp4").suffix.lower() or ".mp4"
    with open(d / f"input{ext}", "wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        info = frame.probe(d / f"input{ext}")
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(400, "Archivo de video no válido")
    state[jid] = {"stage": "idle", "message": "", "error": None, **info}
    return {"id": jid, **info}


@router.get("/jobs/{jid}")
def status(jid: str):
    job_dir(jid)
    return state.get(jid, {})


class Req(BaseModel):
    ratio: str = "9:16"      # 16:9 | 9:16 | 1:1 | original
    mode: str = "blur"       # crop | pad | blur
    x: float = 0.5           # desplazamiento horizontal del recorte (0..1)
    y: float = 0.5
    time: float = 1.0        # solo preview


def _filter(jid: str, req: Req) -> tuple[Path, str]:
    d = job_dir(jid)
    info = state.get(jid) or frame.probe(next(d.glob("input.*")))
    try:
        return d, frame.vfilter(req.ratio, req.mode, info["width"], info["height"], req.x, req.y)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/jobs/{jid}/preview")
def preview(jid: str, req: Req):
    d, filt = _filter(jid, req)
    try:
        p = frame.render_frame(d, filt, req.time)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, str(e))
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/jobs/{jid}/render")
def render(jid: str, req: Req):
    d, filt = _filter(jid, req)
    st = state.setdefault(jid, {})
    st.update(stage="running", message="Renderizando video (puede tardar)…", error=None)

    def worker() -> None:
        with common.busy():
            try:
                frame.render_video(d, filt)
                st.update(stage="done", message="Listo")
            except Exception as e:  # noqa: BLE001
                st.update(stage="error", error=str(e), message="Error")

    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True}


@router.get("/jobs/{jid}/video")
def video(jid: str):
    return FileResponse(next(job_dir(jid).glob("input.*")))


@router.get("/jobs/{jid}/output")
def output(jid: str):
    d = job_dir(jid)
    if not (d / "output.mp4").exists():
        raise HTTPException(404, "Aún no hay salida")
    return FileResponse(d / "output.mp4", media_type="video/mp4", filename="video_reencuadrado.mp4")
