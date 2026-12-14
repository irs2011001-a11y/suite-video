"""API Videoescenas: proyecto (guion → escenas) → imágenes IA → voz → render."""
from __future__ import annotations

import json
import shutil
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core import common

from . import depth, images, render, scripts, voice

APP_ID = "videoescenas"
router = APIRouter(prefix=f"/api/{APP_ID}")
PROJECTS = common.app_data(APP_ID) / "projects"
PROJECTS.mkdir(exist_ok=True)
JOBS: dict[str, dict] = {}
_lock = threading.Lock()
PAD = 0.5       # segundos de aire tras la voz
MIN_DUR = 2.0


def pdir(pid: str) -> Path:
    if not pid.isalnum():
        raise HTTPException(400, "id inválido")
    d = PROJECTS / pid
    if not (d / "project.json").exists():
        raise HTTPException(404, "Proyecto no existe")
    return d


def load(pid: str) -> dict:
    return json.loads((pdir(pid) / "project.json").read_text(encoding="utf-8"))


def save(pid: str, p: dict) -> None:
    (PROJECTS / pid / "project.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")


def new_scene(text: str = "", image_prompt: str = "") -> dict:
    return {"id": uuid.uuid4().hex[:8], "text": text, "image_prompt": image_prompt, "duration": 0,
            "motion": "zoom_in", "effect": "none", "particles": "none", "image": None, "image_rev": 0, "voice": None, "voice_rev": 0,
            "voice_text": "", "voice_dur": 0}


def motion_for(i: int) -> str:
    return render.MOTIONS[i % len(render.MOTIONS)]


@router.get("/engines")
def engines():
    models = scripts.ollama_models()
    return {"ollama": {"available": models is not None, "models": models or []},
            "images": {"available": images.available()}, "depth": {"available": images.available()}, "voice": {"available": True, "engine": "Windows SAPI"}}


@router.get("/projects")
def list_projects():
    out = []
    for d in sorted(PROJECTS.glob("*/project.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        p = json.loads(d.read_text(encoding="utf-8"))
        out.append({"id": d.parent.name, "title": p.get("title", ""), "scenes": len(p.get("scenes", []))})
    return out


class NewProject(BaseModel):
    title: str = "Nuevo video"
    aspect: str = "16:9"
    lang: str = "es"


@router.post("/projects")
def create_project(req: NewProject):
    pid = uuid.uuid4().hex[:10]
    (PROJECTS / pid).mkdir(parents=True)
    save(pid, {"id": pid, "title": req.title, "aspect": req.aspect, "lang": req.lang, "seed": 42,
               "style": images.STYLE_DEFAULT, "character": {"name": "", "description": ""},
               "script": "", "scenes": []})
    return load(pid)


@router.get("/projects/{pid}")
def get_project(pid: str):
    return {**load(pid), "has_output": (PROJECTS / pid / "output.mp4").exists()}


@router.put("/projects/{pid}")
def put_project(pid: str, body: dict = Body(...)):
    p = load(pid)
    for k in ("title", "aspect", "lang", "style", "script"):
        if k in body:
            p[k] = str(body[k])
    if "seed" in body:
        p["seed"] = int(body["seed"])
    if "character" in body:
        c = body["character"] or {}
        p["character"] = {"name": str(c.get("name", "")), "description": str(c.get("description", ""))}
    if "scenes" in body:
        old = {s["id"]: s for s in p["scenes"]}
        scenes = []
        for s in body["scenes"]:
            base = old.get(s.get("id")) or new_scene()
            base = {**base, "text": str(s.get("text", "")), "image_prompt": str(s.get("image_prompt", "")),
                    "duration": float(s.get("duration") or 0),
                    "motion": s.get("motion") if s.get("motion") in render.ALL_MOTIONS else base["motion"],
                    "effect": s.get("effect") if s.get("effect") in render.EFFECTS else "none",
                    "particles": s.get("particles") if s.get("particles") in render.PARTICLES else "none"}
            scenes.append(base)
        for gone in set(old) - {s["id"] for s in scenes}:
            shutil.rmtree(PROJECTS / pid / "scenes" / gone, ignore_errors=True)
        p["scenes"] = scenes
    save(pid, p)
    return p


@router.delete("/projects/{pid}")
def delete_project(pid: str):
    shutil.rmtree(pdir(pid))
    JOBS.pop(pid, None)
    return {"ok": True}


# ---------------------------------------------------------------- trabajos
def start_job(pid: str, kind: str, fn) -> dict:
    if any(j.get("stage") == "running" for j in JOBS.values()):
        raise HTTPException(409, "Ya hay un trabajo en curso; espera a que termine.")
    st = JOBS[pid] = {"kind": kind, "stage": "running", "progress": 0.0, "message": "Iniciando…", "error": None}

    def progress(msg: str, p: float) -> None:
        st.update(message=msg, progress=min(p, 0.99))

    def worker() -> None:
        with common.busy():
            try:
                fn(progress)
                st.update(stage="done", progress=1.0, message="Listo")
            except Exception as e:  # noqa: BLE001
                st.update(stage="error", error=str(e), message="Error")

    threading.Thread(target=worker, daemon=True).start()
    return st


@router.get("/projects/{pid}/job")
def job(pid: str):
    pdir(pid)
    return JOBS.get(pid, {"kind": None, "stage": "idle", "progress": 0, "message": "", "error": None})


class GenScenes(BaseModel):
    mode: str = "rules"       # rules | llm_idea | llm_script
    text: str = ""
    count: int = 8
    model: str = ""


@router.post("/projects/{pid}/scenes/generate")
def gen_scenes(pid: str, req: GenScenes):
    p = load(pid)
    if not req.text.strip():
        raise HTTPException(400, "Escribe un guion o una idea")
    if req.mode != "rules" and not (req.model or (scripts.ollama_models() or [""])[0]):
        raise HTTPException(400, "Ollama no está disponible; usa el modo por reglas")

    def task(progress):
        progress("Creando escenas…", 0.1)
        if req.mode == "rules":
            parts = scripts.split_rules(req.text)
            items = []
            for i, t in enumerate(parts):
                progress("Preparando prompts…", 0.1 + 0.8 * i / max(len(parts), 1))
                items.append({"text": t, "image_prompt": scripts.to_english(t, p["lang"])})
        else:
            model = req.model or scripts.ollama_models()[0]
            items = scripts.llm_scenes("idea" if req.mode == "llm_idea" else "script", req.text, p["lang"],
                                       req.count, model)
        p2 = load(pid)
        for s in p2["scenes"]:
            shutil.rmtree(PROJECTS / pid / "scenes" / s["id"], ignore_errors=True)
        p2["script"] = req.text
        p2["scenes"] = [{**new_scene(it["text"], it["image_prompt"]), "motion": motion_for(i)}
                        for i, it in enumerate(items)]
        save(pid, p2)

    return start_job(pid, "scenes", task)


class Select(BaseModel):
    scene_ids: list[str] | None = None
    only_missing: bool = False


def pick(p: dict, req: Select, key: str) -> list[dict]:
    ss = [s for s in p["scenes"] if not req.scene_ids or s["id"] in req.scene_ids]
    return [s for s in ss if not (req.only_missing and s.get(key))]


@router.post("/projects/{pid}/images")
def gen_images(pid: str, req: Select):
    p = load(pid)
    todo = pick(p, req, "image")
    if not todo:
        raise HTTPException(400, "No hay escenas para generar")

    def task(progress):
        items = []
        for s in todo:
            out = PROJECTS / pid / "scenes" / s["id"] / "image.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            items.append({"prompt": images.build_prompt(p["character"], s["image_prompt"] or s["text"], p["style"]),
                          "out": out})
        progress(f"Cargando modelo de imágenes… (0/{len(items)})", 0.02)
        images.generate(items, p["aspect"], p["seed"],
                        lambda d, n: progress(f"Imagen {d}/{n} (≈1 min c/u)", 0.05 + 0.93 * d / n))
        p2 = load(pid)
        ids = {s["id"] for s in todo}
        for s in p2["scenes"]:
            if s["id"] in ids:
                s["image"] = f"scenes/{s['id']}/image.png"
                s["image_rev"] += 1
        save(pid, p2)

    return start_job(pid, "images", task)


@router.post("/projects/{pid}/scenes/{sid}/upload")
async def upload_image(pid: str, sid: str, file: UploadFile = File(...)):
    p = load(pid)
    s = next((x for x in p["scenes"] if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Escena no existe")
    ext = Path(file.filename or "i.png").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "Usa PNG, JPG o WEBP")
    d = PROJECTS / pid / "scenes" / sid
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("image.*"):
        old.unlink()
    with open(d / f"image{ext}", "wb") as f:
        shutil.copyfileobj(file.file, f)
    s["image"] = f"scenes/{sid}/image{ext}"
    s["image_rev"] += 1
    save(pid, p)
    return s


@router.post("/projects/{pid}/voices")
def gen_voices(pid: str, req: Select):
    p = load(pid)
    todo = [s for s in pick(p, req, "voice") if s["text"].strip()]
    if not todo:
        raise HTTPException(400, "No hay escenas con texto para narrar")

    def task(progress):
        done = {}
        for i, s in enumerate(todo):
            progress(f"Voz {i + 1}/{len(todo)}", 0.02 + 0.96 * i / len(todo))
            out = PROJECTS / pid / "scenes" / s["id"] / "voice.wav"
            done[s["id"]] = (voice.synth(s["text"], p["lang"], out), s["text"])
        p2 = load(pid)
        for s in p2["scenes"]:
            if s["id"] in done:
                s.update(voice=f"scenes/{s['id']}/voice.wav", voice_rev=s["voice_rev"] + 1,
                         voice_dur=round(done[s["id"]][0], 2), voice_text=done[s["id"]][1])
        save(pid, p2)

    return start_job(pid, "voices", task)


@router.post("/projects/{pid}/render")
def render_project(pid: str):
    p = load(pid)
    scenes = p["scenes"]
    if not scenes:
        raise HTTPException(400, "No hay escenas")
    missing = [i + 1 for i, s in enumerate(scenes) if not s.get("image")]
    if missing:
        raise HTTPException(400, f"Faltan imágenes en las escenas: {missing}")

    def task(progress):
        d = PROJECTS / pid
        # mapas de profundidad para escenas con paralaje o capas (una sola vez por imagen)
        need = [s for s in scenes if s["motion"].startswith(("parallax", "layers"))
                and not (d / "scenes" / s["id"] / f"depth_{s['image_rev']}.png").exists()]
        if need:
            progress("Calculando profundidad (paralaje)…", 0.02)
            depth.generate([{"image": d / s["image"], "out": d / "scenes" / s["id"] / f"depth_{s['image_rev']}.png"}
                            for s in need], lambda k, n: progress(f"Profundidad {k}/{n}", 0.02 + 0.1 * k / n))
        clips = []
        for i, s in enumerate(scenes):
            progress(f"Renderizando escena {i + 1}/{len(scenes)}", 0.12 + 0.8 * i / len(scenes))
            vdur = (s.get("voice_dur") or 0) if s.get("voice") else 0
            dur = s["duration"] or max(vdur + PAD, MIN_DUR)
            clip = d / "scenes" / s["id"] / "clip.mp4"
            render.render_clip(d / s["image"], d / s["voice"] if s.get("voice") else None, dur, s["motion"],
                               p["aspect"], clip, effect=s.get("effect", "none"), particles=s.get("particles", "none"),
                               depth=d / "scenes" / s["id"] / f"depth_{s['image_rev']}.png")
            clips.append(clip)
        progress("Uniendo escenas…", 0.95)
        render.concat(clips, d / "output.mp4")

    return start_job(pid, "render", task)


@router.get("/projects/{pid}/files/{path:path}")
def get_file(pid: str, path: str):
    base = pdir(pid).resolve()
    f = (base / path).resolve()
    if base not in f.parents or not f.is_file():
        raise HTTPException(404, "Archivo no existe")
    return FileResponse(f)


@router.get("/projects/{pid}/output")
def output(pid: str):
    f = pdir(pid) / "output.mp4"
    if not f.exists():
        raise HTTPException(404, "Aún no hay video")
    return FileResponse(f, media_type="video/mp4", filename=f"{load(pid).get('title') or 'video'}.mp4")
