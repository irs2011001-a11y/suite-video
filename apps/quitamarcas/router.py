"""API de Quitar marcas: subir video → marcar zonas → vista previa → exportar sin marca de agua."""
from __future__ import annotations

import shutil
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from core import common

from . import clean

APP_ID = "quitamarcas"
router = APIRouter(prefix=f"/api/{APP_ID}")
JOBS = common.app_data(APP_ID) / "jobs"
JOBS.mkdir(exist_ok=True)
state: dict[str, dict] = {}
_running = threading.Lock()


def job_dir(jid: str) -> Path:
    if not jid.isalnum():
        raise HTTPException(400, "id inválido")
    d = JOBS / jid
    if not d.exists():
        raise HTTPException(404, "Trabajo no existe")
    return d


def info_of(jid: str) -> dict:
    d = job_dir(jid)
    st = state.get(jid)
    if not st or "width" not in st:
        st = state.setdefault(jid, {"stage": "idle", "message": "", "error": None})
        st.update(clean.probe(next(d.glob("input.*"))))
    return st


@router.post("/upload")
async def upload(file: UploadFile = File(...)):
    jid = uuid.uuid4().hex[:10]
    d = JOBS / jid
    d.mkdir(parents=True)
    ext = Path(file.filename or "v.mp4").suffix.lower() or ".mp4"
    with open(d / f"input{ext}", "wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        info = clean.probe(d / f"input{ext}")
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(400, "Archivo de video no válido")
    state[jid] = {"stage": "idle", "message": "", "error": None, "progress": 0, **info}
    return {"id": jid, **info}


@router.get("/jobs/{jid}")
def status(jid: str):
    return info_of(jid)


@router.get("/jobs/{jid}/frame")
def frame(jid: str, t: float = 1.0):
    d = job_dir(jid)
    try:
        p = clean.grab_frame(next(d.glob("input.*")), t, d / "frame.png")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, str(e))
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/jobs/{jid}/detect")
def detect(jid: str):
    info = info_of(jid)
    with common.busy():
        try:
            return {"zones": clean.detect(job_dir(jid), info)}
        except Exception as e:  # noqa: BLE001
            raise HTTPException(500, str(e))


class Zone(BaseModel):
    x: float
    y: float
    w: float
    h: float
    start: float = 0
    end: float | None = None


class Req(BaseModel):
    method: str = "delogo"          # delogo | inpaint | blur
    precise: bool = True            # inpaint: solo píxeles de la marca
    zones: list[Zone] = Field(default_factory=list)
    time: float = 1.0               # solo vista previa


def _prep(jid: str, req: Req) -> tuple[Path, dict, list[dict]]:
    if req.method not in clean.METHODS:
        raise HTTPException(400, "método inválido")
    info = info_of(jid)
    try:
        zones = clean.norm_zones([z.model_dump() for z in req.zones], info["width"], info["height"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    return job_dir(jid), info, zones


@router.post("/jobs/{jid}/preview")
def preview(jid: str, req: Req):
    d, info, zones = _prep(jid, req)
    with common.busy():
        try:
            p = clean.render_frame(d, info, req.method, zones, req.time, req.precise)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(500, str(e))
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/jobs/{jid}/render")
def render(jid: str, req: Req):
    d, info, zones = _prep(jid, req)
    if not _running.acquire(blocking=False):
        raise HTTPException(409, "Ya hay un video procesándose; espera a que termine")
    st = state[jid]
    st.update(stage="running", message="Procesando video…", error=None, progress=0)
    (d / "output.mp4").unlink(missing_ok=True)

    def prog(p: float) -> None:
        st.update(progress=round(p, 3), message=f"Procesando video… {int(p * 100)} %")

    def worker() -> None:
        try:
            with common.busy():
                clean.render_video(d, info, req.method, zones, req.precise, prog)
            st.update(stage="done", message="Listo", progress=1)
        except Exception as e:  # noqa: BLE001
            st.update(stage="error", error=str(e), message="Error")
        finally:
            _running.release()

    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True}


@router.get("/jobs/{jid}/video")
def video(jid: str):
    return FileResponse(next(job_dir(jid).glob("input.*")))


@router.get("/jobs/{jid}/output")
def output(jid: str, dl: int = 1):
    d = job_dir(jid)
    if not (d / "output.mp4").exists():
        raise HTTPException(404, "Aún no hay salida")
    return FileResponse(d / "output.mp4", media_type="video/mp4",
                        filename="video_sin_marca.mp4" if dl else None)
