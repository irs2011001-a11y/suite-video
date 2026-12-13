"""Servidor local: subir video → transcribir → (traducir) → previsualizar → renderizar."""
from __future__ import annotations

import shutil
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ass, render
from .transcribe import transcribe
from .translate import translate_segments

ROOT = Path(__file__).resolve().parent.parent
JOBS = ROOT / "jobs"
JOBS.mkdir(exist_ok=True)

app = FastAPI(title="Subtítulos para video")
state: dict[str, dict] = {}


def job_dir(jid: str) -> Path:
    d = JOBS / jid
    if jid not in state and not d.exists():
        raise HTTPException(404, "Job no existe")
    if not jid.isalnum():
        raise HTTPException(400, "id inválido")
    return d


def run_task(jid: str, fn) -> None:
    st = state[jid]
    st.update(stage="running", progress=0.0, message="Iniciando…", error=None)

    def progress(msg: str, p: float) -> None:
        st.update(message=msg, progress=p)

    def worker() -> None:
        try:
            fn(progress)
            st.update(stage="done", progress=1.0, message="Listo")
        except Exception as e:  # noqa: BLE001
            st.update(stage="error", error=str(e), message="Error")

    threading.Thread(target=worker, daemon=True).start()


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    jid = uuid.uuid4().hex[:10]
    d = JOBS / jid
    d.mkdir(parents=True)
    ext = Path(file.filename or "v.mp4").suffix.lower() or ".mp4"
    with open(d / f"input{ext}", "wb") as f:
        shutil.copyfileobj(file.file, f)
    try:
        info = render.probe(d / f"input{ext}")
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(400, "Archivo de video no válido")
    state[jid] = {"stage": "idle", "progress": 0, "message": "", "error": None, "segments": [], "lang": None, **info}
    return {"id": jid, **info}


@app.get("/api/jobs/{jid}")
def status(jid: str):
    job_dir(jid)
    return state.get(jid, {})


class TranscribeReq(BaseModel):
    language: str | None = None  # None = autodetectar
    model: str = "small"


@app.post("/api/jobs/{jid}/transcribe")
def do_transcribe(jid: str, req: TranscribeReq):
    d = job_dir(jid)
    st = state[jid]
    src = next(d.glob("input.*"))

    def fn(progress):
        segs, lang = transcribe(str(src), req.language, req.model, progress)
        st.update(segments=segs, lang=lang)

    run_task(jid, fn)
    return {"ok": True}


class TranslateReq(BaseModel):
    segments: list[dict]
    src: str
    dst: str


@app.post("/api/jobs/{jid}/translate")
def do_translate(jid: str, req: TranslateReq):
    job_dir(jid)
    st = state[jid]

    def fn(progress):
        st.update(segments=translate_segments(req.segments, req.src, req.dst, progress), lang=req.dst)

    run_task(jid, fn)
    return {"ok": True}


class RenderReq(BaseModel):
    segments: list[dict]
    options: dict = {}
    aspect: str = "original"  # original | 16:9 | 9:16 | 1:1
    mode: str = "blur"  # blur | crop | pad
    time: float = 1.0  # solo preview


def _prepare(jid: str, req: RenderReq):
    d = job_dir(jid)
    info = state[jid]
    w, h = render.out_size(req.aspect, info["width"], info["height"])
    (d / "subs.ass").write_text(ass.build_ass(req.segments, w, h, req.options), encoding="utf-8")
    (d / "subs.srt").write_text(ass.build_srt(req.segments), encoding="utf-8")
    return d, w, h


@app.post("/api/jobs/{jid}/preview")
def preview(jid: str, req: RenderReq):
    d, w, h = _prepare(jid, req)
    try:
        # vista previa reducida para ir rápido
        p = render.render_frame(d, "subs.ass", w, h, req.mode, req.time)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, str(e))
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/jobs/{jid}/render")
def do_render(jid: str, req: RenderReq):
    d, w, h = _prepare(jid, req)

    def fn(progress):
        progress("Renderizando video (puede tardar)…", 0.3)
        render.render_video(d, "subs.ass", w, h, req.mode, "output.mp4")

    run_task(jid, fn)
    return {"ok": True}


@app.get("/api/jobs/{jid}/video")
def video(jid: str):
    d = job_dir(jid)
    return FileResponse(next(d.glob("input.*")))


@app.get("/api/jobs/{jid}/output")
def output(jid: str):
    d = job_dir(jid)
    if not (d / "output.mp4").exists():
        raise HTTPException(404, "Aún no hay salida")
    return FileResponse(d / "output.mp4", media_type="video/mp4", filename="video_con_subtitulos.mp4")


@app.get("/api/jobs/{jid}/srt")
def srt(jid: str):
    d = job_dir(jid)
    return PlainTextResponse((d / "subs.srt").read_text(encoding="utf-8"),
                             headers={"Content-Disposition": 'attachment; filename="subtitulos.srt"'})


@app.get("/api/options")
def options():
    return {"fonts": list(ass.FONTS.keys())}


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")
