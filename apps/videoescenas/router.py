"""API Videoescenas: proyecto (guion → escenas) → personajes → imágenes IA → voz → música → render.

Lo usan la Guía (guia.html, asistente por pasos) y Studio (studio.html, editor de escenas)."""
from __future__ import annotations

import json
import shutil
import threading
import uuid
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core import common

from . import catalog, depth, images, render, scripts, voice

APP_ID = "videoescenas"
router = APIRouter(prefix=f"/api/{APP_ID}")
PROJECTS = common.app_data(APP_ID) / "projects"
PROJECTS.mkdir(exist_ok=True)
LIB = common.app_data(APP_ID) / "library"
(LIB / "characters").mkdir(parents=True, exist_ok=True)
(LIB / "music").mkdir(parents=True, exist_ok=True)
JOBS: dict[str, dict] = {}
PAD = 0.5            # segundos de aire tras la voz
MIN_DUR = 2.0
VOICE_DELAY = 0.2    # la voz entra un poco después del inicio de la escena
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")
VID_EXT = (".mp4", ".mov", ".webm", ".mkv")
AUD_EXT = (".mp3", ".wav", ".ogg", ".m4a", ".aac", ".flac")
MAX_VIDEO = 300 * 1024 * 1024
MAX_MUSIC = 60 * 1024 * 1024


def _id() -> str:
    return uuid.uuid4().hex[:8]


def pdir(pid: str) -> Path:
    if not pid.isalnum():
        raise HTTPException(400, "id inválido")
    d = PROJECTS / pid
    if not (d / "project.json").exists():
        raise HTTPException(404, "Proyecto no existe")
    return d


def new_scene(text: str = "", image_prompt: str = "") -> dict:
    return {"id": _id(), "text": text, "image_prompt": image_prompt, "duration": 0,
            "motion": "zoom_in", "effect": "none", "particles": "none", "transition": "fade",
            "characters": [], "speaker": "narrator", "intensity": 1.0, "caption": "",
            "image": None, "image_rev": 0, "video": None, "video_rev": 0,
            "ref": None, "ref_rev": 0, "ref_strength": 0.6, "preview_rev": 0, "layers": [],
            # voz: voice_id/speed/volume vacíos = los del proyecto; voice_src = tts | upload
            "voice_id": "", "speed": None, "volume": None, "voice_src": "tts",
            "voice": None, "voice_rev": 0, "voice_text": "", "voice_key": "", "voice_dur": 0}


def clean_layer(L: dict) -> dict | None:
    """Valida una capa de texto o imagen (posición/tamaño relativos al cuadro; tiempos en s dentro de la escena)."""
    if not isinstance(L, dict) or L.get("type") not in ("text", "image"):
        return None
    src = str(L.get("src") or "")
    if L["type"] == "image" and not (src.startswith("assets/") and ".." not in src):
        return None
    col = lambda v, d: v if isinstance(v, str) and len(v) == 7 and v[0] == "#" else d  # noqa: E731
    return {"id": str(L.get("id") or _id())[:12], "type": L["type"], "name": str(L.get("name", ""))[:40],
            "text": str(L.get("text", ""))[:500], "src": src if L["type"] == "image" else "",
            "x": _num(L.get("x"), -0.5, 1.5, 0.5), "y": _num(L.get("y"), -0.5, 1.5, 0.5),
            "size": _num(L.get("size"), 0.01, 1.5, 0.08 if L["type"] == "text" else 0.3),
            "font": L.get("font") if L.get("font") in render.FONTS else "Arial",
            "color": col(L.get("color"), "#ffffff"), "box_color": col(L.get("box_color"), "#000000"),
            "bold": bool(L.get("bold")), "look": L.get("look") if L.get("look") in ("outline", "box", "none") else "outline",
            "opacity": _num(L.get("opacity"), 0, 1, 1.0), "float": bool(L.get("float")),
            "start": _num(L.get("start"), 0, 600, 0), "end": _num(L.get("end"), 0, 600, 0),
            "anim_in": L.get("anim_in") if L.get("anim_in") in render.LAYER_ANIMS_IN else "fade",
            "anim_out": L.get("anim_out") if L.get("anim_out") in render.LAYER_ANIMS_OUT else "fade"}


SUBS_DEFAULT = {"enabled": False, "position": "bottom", "size": "m", "look": "outline"}


def new_character(name: str = "", description: str = "") -> dict:
    return {"id": _id(), "name": name, "description": description, "image": None, "image_rev": 0, "voice": ""}


def norm(p: dict) -> dict:
    """Completa campos nuevos en proyectos antiguos (MVP) sin perder nada."""
    p.setdefault("style_id", "custom")
    p.setdefault("scene_count", 0)
    p.setdefault("guide_step", 0)
    if "characters" not in p:
        c = p.get("character") or {}
        p["characters"] = [new_character(c.get("name", ""), c.get("description", ""))] if (c.get("name") or c.get("description")) else []
        legacy_ids = [x["id"] for x in p["characters"]]
        for s in p.get("scenes", []):
            s.setdefault("characters", list(legacy_ids))
    p.setdefault("voice", {"mode": "narrator", "narrator": voice.default_voice(p.get("lang", "es")), "style": "standard",
                           "prompt": "", "speed": 1.0, "volume": 1.0})
    p.setdefault("music", {"id": None, "style": "standard", "volume": 0.25, "prompt": "", "duck": True})
    p.setdefault("export", {"resolution": "720", "fps": 30, "quality": "medium"})
    p.setdefault("subtitles", dict(SUBS_DEFAULT))
    p.setdefault("upscale", True)    # ampliar ×4 las imágenes generadas por IA (si el ampliador está instalado)
    base = new_scene()
    for s in p.get("scenes", []):
        for k, v in base.items():
            if k != "id":
                s.setdefault(k, v)
    c0 = p["characters"][0] if p["characters"] else {"name": "", "description": ""}
    p["character"] = {"name": c0["name"], "description": c0["description"]}  # compatibilidad con Studio
    return p


def load(pid: str) -> dict:
    return norm(json.loads((pdir(pid) / "project.json").read_text(encoding="utf-8")))


def save(pid: str, p: dict) -> None:
    (PROJECTS / pid / "project.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")


def motion_for(i: int) -> str:
    return render.MOTIONS[i % len(render.MOTIONS)]


def assign_characters(p: dict, scene: dict) -> list[str]:
    """Personajes cuyo nombre aparece en el texto de la escena."""
    low = scene["text"].lower()
    return [c["id"] for c in p["characters"] if c["name"] and c["name"].lower() in low]


def scene_chars(p: dict, s: dict) -> list[dict]:
    return [c for c in p["characters"] if c["id"] in s.get("characters", [])]


def scene_voice(p: dict, s: dict) -> dict:
    v = p["voice"]
    vid = v["narrator"]
    if v["mode"] == "characters" and s.get("speaker") not in (None, "", "narrator"):
        ch = next((c for c in p["characters"] if c["id"] == s["speaker"]), None)
        if ch and ch.get("voice"):
            vid = ch["voice"]
    return {"voice": s.get("voice_id") or vid, "style": v["style"],
            "speed": v["speed"] if s.get("speed") is None else s["speed"],
            "volume": v["volume"] if s.get("volume") is None else s["volume"]}


def voice_key(p: dict, s: dict) -> str:
    v = scene_voice(p, s)
    return f"{v['voice']}|{v['style']}|{v['speed']}|{v['volume']}|{s['text']}"


def voice_stale(p: dict, s: dict) -> bool:
    """La escena necesita (re)generar voz: hay texto y no hay audio subido ni voz al día."""
    if s.get("voice_src") == "upload" and s.get("voice"):
        return False
    return bool(s["text"].strip()) and (not s.get("voice") or s.get("voice_key") != voice_key(p, s))


def scene_dur(s: dict) -> float:
    if s["duration"]:
        return float(s["duration"])
    if s.get("voice"):
        return max((s.get("voice_dur") or 0) + VOICE_DELAY + PAD, MIN_DUR)
    return max(len(s["text"]) / 14 + PAD, MIN_DUR + 1) if s["text"] else 4.0


# ---------------------------------------------------------------- catálogo
@router.get("/engines")
def engines():
    models = scripts.ollama_models()
    return {"ollama": {"available": models is not None, "models": models or []},
            "images": {"available": images.available()}, "upscale": {"available": images.upscale_available()},
            "depth": {"available": images.available()},
            "voice": {"available": True, "engine": "Piper" if voice.piper_available() else "Windows SAPI",
                      "piper": voice.piper_available()}}


@router.get("/catalog")
def get_catalog():
    return {**catalog.public(), "voices": voice.catalog()}


@router.get("/ideas")
def get_ideas(lang: str = "es"):
    return {"ideas": catalog.ideas(lang)}


# ---------------------------------------------------------------- proyectos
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
    aspect = req.aspect if req.aspect in render.SIZES else "16:9"
    save(pid, norm({"id": pid, "title": req.title, "aspect": aspect, "lang": req.lang, "seed": 42,
                    "style_id": catalog.DEFAULT_STYLE, "style": catalog.style_prompt(catalog.DEFAULT_STYLE),
                    "characters": [], "script": "", "scenes": []}))
    return load(pid)


@router.get("/projects/{pid}")
def get_project(pid: str):
    return {**load(pid), "has_output": (PROJECTS / pid / "output.mp4").exists()}


def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        return max(lo, min(float(v), hi))
    except (TypeError, ValueError):
        return default


@router.put("/projects/{pid}")
def put_project(pid: str, body: dict = Body(...)):
    p = load(pid)
    for k in ("title", "lang", "style", "script"):
        if k in body:
            p[k] = str(body[k])
    if body.get("aspect") in render.SIZES:
        p["aspect"] = body["aspect"]
    if "seed" in body:
        p["seed"] = int(body["seed"])
    if "scene_count" in body:
        p["scene_count"] = int(_num(body["scene_count"], 0, 60, 0))
    if "guide_step" in body:
        p["guide_step"] = int(_num(body["guide_step"], 0, 10, 0))
    if "style_id" in body:
        sid = str(body["style_id"])
        p["style_id"] = sid if sid in catalog.VISUAL_STYLES or sid == "custom" else catalog.DEFAULT_STYLE
        if p["style_id"] != "custom":
            p["style"] = catalog.style_prompt(p["style_id"])
    if "characters" in body:
        old = {c["id"]: c for c in p["characters"]}
        chars = []
        for c in body["characters"]:
            base = old.get(c.get("id")) or new_character()
            chars.append({**base, "name": str(c.get("name", "")), "description": str(c.get("description", "")),
                          "voice": str(c.get("voice", ""))})
        for gone in set(old) - {c["id"] for c in chars}:
            shutil.rmtree(PROJECTS / pid / "characters" / gone, ignore_errors=True)
        p["characters"] = chars
    elif "character" in body:  # Studio edita el personaje principal
        c = body["character"] or {}
        if not p["characters"] and (c.get("name") or c.get("description")):
            p["characters"] = [new_character()]
        if p["characters"]:
            p["characters"][0].update(name=str(c.get("name", "")), description=str(c.get("description", "")))
    if isinstance(body.get("voice"), dict):
        v = body["voice"]
        p["voice"] = {"mode": "characters" if v.get("mode") == "characters" else "narrator",
                      "narrator": str(v.get("narrator") or p["voice"]["narrator"]),
                      "style": v.get("style") if v.get("style") in voice.STYLES else "standard",
                      "prompt": str(v.get("prompt", "")), "speed": _num(v.get("speed"), 0.5, 2.0, 1.0),
                      "volume": _num(v.get("volume"), 0.0, 2.0, 1.0)}
    if isinstance(body.get("music"), dict):
        m = body["music"]
        mid = m.get("id")
        p["music"] = {"id": mid if mid and (LIB / "music" / str(mid) / "meta.json").exists() else None,
                      "style": m.get("style") if m.get("style") in catalog.MUSIC_STYLES else "standard",
                      "volume": _num(m.get("volume"), 0.0, 1.0, 0.25), "prompt": str(m.get("prompt", "")),
                      "duck": bool(m.get("duck", True))}
    if "upscale" in body:
        p["upscale"] = bool(body["upscale"])
    if isinstance(body.get("export"), dict):
        e = body["export"]
        p["export"] = {"resolution": e.get("resolution") if e.get("resolution") in catalog.RESOLUTIONS else "720",
                       "fps": int(e.get("fps")) if e.get("fps") in catalog.FPS_OPTIONS else 30,
                       "quality": e.get("quality") if e.get("quality") in catalog.QUALITY else "medium"}
    if isinstance(body.get("subtitles"), dict):
        b = body["subtitles"]
        p["subtitles"] = {"enabled": bool(b.get("enabled")),
                          "position": b.get("position") if b.get("position") in ("bottom", "middle", "top") else "bottom",
                          "size": b.get("size") if b.get("size") in ("s", "m", "l") else "m",
                          "look": b.get("look") if b.get("look") in ("outline", "box") else "outline"}
    if "scenes" in body:
        old = {s["id"]: s for s in p["scenes"]}
        cids = {c["id"] for c in p["characters"]}
        scenes = []
        for s in body["scenes"]:
            base = old.get(s.get("id")) or new_scene()
            g = lambda k, ok, d: s.get(k) if s.get(k) in ok else base.get(k, d)  # noqa: E731
            base = {**base, "text": str(s.get("text", base["text"])),
                    "image_prompt": str(s.get("image_prompt", base["image_prompt"])),
                    "duration": _num(s.get("duration", base["duration"]) or 0, 0, 120, 0),
                    "motion": g("motion", render.ALL_MOTIONS, "zoom_in"),
                    "effect": g("effect", render.EFFECTS, "none"),
                    "particles": g("particles", render.PARTICLES, "none"),
                    "transition": g("transition", catalog.TRANSITIONS, "fade")}
            if isinstance(s.get("characters"), list):
                base["characters"] = [c for c in s["characters"] if c in cids]
            if "speaker" in s:
                base["speaker"] = s["speaker"] if s["speaker"] in cids else "narrator"
            if isinstance(s.get("layers"), list):
                base["layers"] = [x for x in (clean_layer(L) for L in s["layers"][:30]) if x]
            if "intensity" in s:
                base["intensity"] = _num(s["intensity"], 0, 2, 1.0)
            if "caption" in s:
                base["caption"] = str(s["caption"] or "")
            if "ref_strength" in s:
                base["ref_strength"] = _num(s["ref_strength"], 0.25, 0.95, 0.6)
            if "voice_id" in s:
                vid = str(s["voice_id"] or "")
                base["voice_id"] = vid if vid.startswith(("piper:", "sapi:")) else ""
            for key, lo, hi in (("speed", 0.5, 2.0), ("volume", 0.0, 2.0)):
                if key in s:
                    base[key] = None if s[key] in (None, "") else _num(s[key], lo, hi, 1.0)
            scenes.append(base)
        for gone in set(old) - {s["id"] for s in scenes}:
            shutil.rmtree(PROJECTS / pid / "scenes" / gone, ignore_errors=True)
        p["scenes"] = scenes
    save(pid, p)
    return norm(p)


@router.delete("/projects/{pid}")
def delete_project(pid: str):
    shutil.rmtree(pdir(pid))
    JOBS.pop(pid, None)
    return {"ok": True}


# ---------------------------------------------------------------- trabajos
def start_job(pid: str, kind: str, fn, stages: list[str] | None = None) -> dict:
    if any(j.get("stage") == "running" for j in JOBS.values()):
        raise HTTPException(409, "Ya hay un trabajo en curso; espera a que termine.")
    st = JOBS[pid] = {"kind": kind, "stage": "running", "progress": 0.0, "message": "Iniciando…", "error": None,
                      "stages": [{"name": n, "progress": 0.0} for n in (stages or [])], "scenes": {}}

    def progress(msg: str, p: float) -> None:
        st.update(message=msg, progress=min(p, 0.99))

    def worker() -> None:
        with common.busy():
            try:
                fn(progress)
                for x in st["stages"]:
                    x["progress"] = 1.0
                st.update(stage="done", progress=1.0, message="Listo")
            except Exception as e:  # noqa: BLE001
                st.update(stage="error", error=str(e), message="Error")

    threading.Thread(target=worker, daemon=True).start()
    return st


def stage(pid: str, name: str, p: float) -> None:
    for x in JOBS[pid]["stages"]:
        if x["name"] == name:
            x["progress"] = round(min(max(p, 0), 1), 3)


def scene_state(pid: str, sid: str, state: str) -> None:
    JOBS[pid]["scenes"][sid] = state


@router.get("/projects/{pid}/job")
def job(pid: str):
    pdir(pid)
    return JOBS.get(pid, {"kind": None, "stage": "idle", "progress": 0, "message": "", "error": None,
                          "stages": [], "scenes": {}})


# ---------------------------------------------------------------- escenas y personajes
class GenScenes(BaseModel):
    mode: str = "rules"       # rules | llm_idea | llm_script
    text: str = ""
    count: int = 0            # 0 = automático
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
            parts = scripts.split_count(req.text, req.count)
            items = []
            for i, t in enumerate(parts):
                progress("Preparando prompts…", 0.1 + 0.8 * i / max(len(parts), 1))
                items.append({"text": t, "image_prompt": scripts.to_english(t, p["lang"])})
        else:
            model = req.model or scripts.ollama_models()[0]
            items = scripts.llm_scenes("idea" if req.mode == "llm_idea" else "script", req.text, p["lang"],
                                       req.count or 8, model)
        p2 = load(pid)
        for s in p2["scenes"]:
            shutil.rmtree(PROJECTS / pid / "scenes" / s["id"], ignore_errors=True)
        p2["script"] = req.text if req.mode != "llm_idea" else "\n\n".join(it["text"] for it in items)
        p2["scene_count"] = req.count
        p2["scenes"] = []
        for i, it in enumerate(items):
            s = {**new_scene(it["text"], it["image_prompt"]), "motion": motion_for(i)}
            s["characters"] = assign_characters(p2, s)
            p2["scenes"].append(s)
        save(pid, p2)

    return start_job(pid, "scenes", task)


class Detect(BaseModel):
    text: str = ""


@router.post("/projects/{pid}/characters/detect")
def detect_characters(pid: str, req: Detect):
    p = load(pid)
    text = req.text or p["script"] or "\n".join(s["text"] for s in p["scenes"])
    if not text.strip():
        raise HTTPException(400, "Primero escribe el guion")
    models = scripts.ollama_models()
    if models:
        try:
            return {"engine": "ollama", "characters": scripts.llm_characters(text, models[0])}
        except Exception:  # noqa: BLE001
            pass
    return {"engine": "rules", "characters": [{"name": n, "description": ""} for n in scripts.find_names(text)]}


@router.post("/projects/{pid}/characters/assign")
def reassign_characters(pid: str):
    """Marca en cada escena los personajes cuyo nombre aparece en su texto."""
    p = load(pid)
    for s in p["scenes"]:
        s["characters"] = assign_characters(p, s)
    save(pid, p)
    return p


def _char(p: dict, cid: str) -> dict:
    c = next((x for x in p["characters"] if x["id"] == cid), None)
    if not c:
        raise HTTPException(404, "Personaje no existe")
    return c


def _save_upload(file: UploadFile, folder: Path, stem: str, exts: tuple, limit: int) -> str:
    ext = Path(file.filename or "x").suffix.lower()
    if ext not in exts:
        raise HTTPException(400, f"Formato no admitido; usa {', '.join(exts)}")
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{stem}.*"):
        old.unlink()
    dst = folder / f"{stem}{ext}"
    size = 0
    with open(dst, "wb") as f:
        while chunk := file.file.read(1 << 20):
            size += len(chunk)
            if size > limit:
                f.close()
                dst.unlink(missing_ok=True)
                raise HTTPException(413, f"Archivo demasiado grande (máx. {limit // (1024 * 1024)} MB)")
            f.write(chunk)
    return dst.name


@router.post("/projects/{pid}/characters/{cid}/upload")
async def upload_character(pid: str, cid: str, file: UploadFile = File(...)):
    p = load(pid)
    c = _char(p, cid)
    name = _save_upload(file, PROJECTS / pid / "characters" / cid, "image", IMG_EXT, 20 << 20)
    c.update(image=f"characters/{cid}/{name}", image_rev=c["image_rev"] + 1)
    save(pid, p)
    return c


@router.post("/projects/{pid}/characters/images")
def gen_character_images(pid: str, body: dict = Body(default={})):
    """Retrato de referencia de cada personaje (o de los indicados) con la IA local."""
    p = load(pid)
    ids = body.get("ids") or [c["id"] for c in p["characters"]]
    todo = [c for c in p["characters"] if c["id"] in ids and c["description"].strip()]
    if not todo:
        raise HTTPException(400, "Escribe la descripción del personaje primero")

    def task(progress):
        items = []
        for c in todo:
            out = PROJECTS / pid / "characters" / c["id"] / "image.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            for old in out.parent.glob("image.*"):
                old.unlink()
            items.append({"prompt": images.build_prompt(c, "full body character portrait, standing, facing viewer, simple plain background", p["style"]),
                          "out": out})
        progress("Cargando modelo de imágenes…", 0.02)
        images.generate(items, "1:1", p["seed"], lambda d, n: progress(f"Personaje {d}/{n}", 0.05 + 0.93 * d / n))
        p2 = load(pid)
        for c in p2["characters"]:
            if c["id"] in {x["id"] for x in todo}:
                c.update(image=f"characters/{c['id']}/image.png", image_rev=c["image_rev"] + 1)
        save(pid, p2)

    return start_job(pid, "characters", task)


# ---------------------------------------------------------------- bibliotecas (compartidas entre proyectos)
@router.get("/library/characters")
def lib_characters():
    out = []
    for f in sorted((LIB / "characters").glob("*/char.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        c = json.loads(f.read_text(encoding="utf-8"))
        img = next(f.parent.glob("image.*"), None)
        out.append({**c, "id": f.parent.name, "has_image": img is not None})
    return out


@router.post("/projects/{pid}/characters/{cid}/to_library")
def char_to_library(pid: str, cid: str):
    p = load(pid)
    c = _char(p, cid)
    lid = _id()
    d = LIB / "characters" / lid
    d.mkdir(parents=True)
    (d / "char.json").write_text(json.dumps({"name": c["name"], "description": c["description"], "voice": c.get("voice", "")},
                                            ensure_ascii=False), encoding="utf-8")
    if c.get("image"):
        src = PROJECTS / pid / c["image"]
        if src.exists():
            shutil.copy2(src, d / f"image{src.suffix}")
    return {"id": lid}


@router.post("/projects/{pid}/characters/from_library/{lid}")
def char_from_library(pid: str, lid: str):
    d = LIB / "characters" / lid
    if not lid.isalnum() or not (d / "char.json").exists():
        raise HTTPException(404, "No existe en la biblioteca")
    p = load(pid)
    meta = json.loads((d / "char.json").read_text(encoding="utf-8"))
    c = {**new_character(meta.get("name", ""), meta.get("description", "")), "voice": meta.get("voice", "")}
    img = next(d.glob("image.*"), None)
    if img:
        dst = PROJECTS / pid / "characters" / c["id"]
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(img, dst / img.name)
        c.update(image=f"characters/{c['id']}/{img.name}", image_rev=1)
    p["characters"].append(c)
    save(pid, p)
    return norm(p)


@router.delete("/library/characters/{lid}")
def lib_char_delete(lid: str):
    if lid.isalnum():
        shutil.rmtree(LIB / "characters" / lid, ignore_errors=True)
    return {"ok": True}


@router.get("/library/characters/{lid}/image")
def lib_char_image(lid: str):
    img = next((LIB / "characters" / lid).glob("image.*"), None) if lid.isalnum() else None
    if not img:
        raise HTTPException(404, "Sin imagen")
    return FileResponse(img)


@router.get("/library/music")
def lib_music():
    out = []
    for f in sorted((LIB / "music").glob("*/meta.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        out.append({**json.loads(f.read_text(encoding="utf-8")), "id": f.parent.name})
    return out


@router.post("/library/music")
async def lib_music_upload(file: UploadFile = File(...), style: str = Form("standard")):
    mid = _id()
    d = LIB / "music" / mid
    name = _save_upload(file, d, "track", AUD_EXT, MAX_MUSIC)
    try:
        dur = voice.duration(d / name)
    except Exception:  # noqa: BLE001
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(400, "No se pudo leer el audio")
    meta = {"name": Path(file.filename or "musica").stem, "style": style if style in catalog.MUSIC_STYLES else "standard",
            "file": name, "duration": round(dur, 1)}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return {**meta, "id": mid}


@router.get("/library/music/{mid}/file")
def lib_music_file(mid: str):
    f = LIB / "music" / mid / "meta.json"
    if not mid.isalnum() or not f.exists():
        raise HTTPException(404, "No existe")
    return FileResponse(f.parent / json.loads(f.read_text(encoding="utf-8"))["file"])


@router.delete("/library/music/{mid}")
def lib_music_delete(mid: str):
    if mid.isalnum():
        shutil.rmtree(LIB / "music" / mid, ignore_errors=True)
    return {"ok": True}


def music_path(p: dict) -> Path | None:
    mid = p["music"].get("id")
    f = LIB / "music" / str(mid) / "meta.json"
    if not mid or not f.exists():
        return None
    return f.parent / json.loads(f.read_text(encoding="utf-8"))["file"]


# ---------------------------------------------------------------- imágenes, videos y voces por escena
class Select(BaseModel):
    scene_ids: list[str] | None = None
    only_missing: bool = False


def pick(p: dict, req: Select, key: str) -> list[dict]:
    ss = [s for s in p["scenes"] if not req.scene_ids or s["id"] in req.scene_ids]
    return [s for s in ss if not (req.only_missing and s.get(key))]


def _images_task(pid: str, p: dict, todo: list[dict], progress, lo: float = 0.0, hi: float = 1.0) -> None:
    items = []
    for s in todo:
        out = PROJECTS / pid / "scenes" / s["id"] / "image.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        it = {"prompt": images.build_prompt(scene_chars(p, s), s["image_prompt"] or s["text"], p["style"]), "out": out}
        if s.get("ref") and (PROJECTS / pid / s["ref"]).exists():   # imagen de referencia → img2img
            it.update(init=PROJECTS / pid / s["ref"], strength=s.get("ref_strength", 0.6))
        items.append(it)
        if pid in JOBS:
            scene_state(pid, s["id"], "image")

    def cb(d: int, n: int) -> None:
        progress(f"Imagen {d}/{n} (≈1 min c/u)", lo + (hi - lo) * d / n)
        if JOBS.get(pid, {}).get("stages"):
            stage(pid, "images", d / n)
        if d - 1 < len(todo):
            p2 = load(pid)
            for s in p2["scenes"]:
                if s["id"] == todo[d - 1]["id"]:
                    for old in (PROJECTS / pid / "scenes" / s["id"]).glob("image.*"):
                        if old.suffix != ".png":
                            old.unlink()
                    s["image"] = f"scenes/{s['id']}/image.png"
                    s["image_rev"] += 1
            save(pid, p2)
            scene_state(pid, todo[d - 1]["id"], "image_done")

    up = bool(p.get("upscale")) and images.upscale_available()
    mid = lo + (hi - lo) * (0.8 if up else 1.0)
    hi_gen, hi = hi, mid   # cb usa lo..hi para la generación
    progress(f"Cargando modelo de imágenes… (0/{len(items)})", lo + 0.02 * (hi - lo))
    images.generate(items, p["aspect"], p["seed"], cb)
    if up:
        _upscale_task(pid, todo, progress, mid, hi_gen)


def _upscale_task(pid: str, todo: list[dict], progress, lo: float = 0.0, hi: float = 1.0) -> int:
    """Amplía ×4 la imagen de cada escena (las ya grandes se dejan). Devuelve cuántas cambiaron."""
    d = PROJECTS / pid
    items, before = [], {}
    for s in todo:
        cur = load(pid)
        s2 = next((x for x in cur["scenes"] if x["id"] == s["id"]), None)
        if not s2 or not s2.get("image") or not (d / s2["image"]).exists():
            continue
        out = d / "scenes" / s["id"] / "image.png"
        before[s["id"]] = out.stat().st_mtime_ns if out.exists() else 0
        items.append({"in": d / s2["image"], "out": out, "sid": s["id"]})
    if not items:
        return 0
    progress(f"Ampliando imágenes ×4… (0/{len(items)})", lo)
    images.upscale(items, lambda k, n: progress(f"Ampliando imagen {k}/{n} (≈15 s c/u)", lo + (hi - lo) * k / n))
    p2, changed = load(pid), 0
    for it in items:
        out = it["out"]
        if out.exists() and out.stat().st_mtime_ns != before[it["sid"]]:
            for s in p2["scenes"]:
                if s["id"] == it["sid"]:
                    for old in out.parent.glob("image.*"):
                        if old.suffix != ".png":
                            old.unlink()
                    s["image"] = f"scenes/{s['id']}/image.png"
                    s["image_rev"] += 1
                    changed += 1
    save(pid, p2)
    return changed


@router.post("/projects/{pid}/scenes/{sid}/prompt_ai")
def prompt_ai(pid: str, sid: str):
    """Ollama propone el prompt de imagen de la escena (no se guarda: Studio lo pone en el campo)."""
    models = scripts.ollama_models()
    if not models:
        raise HTTPException(400, "Ollama no está disponible")
    p = load(pid)
    s = _scene(p, sid)
    try:
        txt = scripts.llm_image_prompt(s["text"], s["image_prompt"], [c["description"] for c in scene_chars(p, s)], models[0])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Ollama: {e}") from e
    return {"image_prompt": txt}


@router.post("/projects/{pid}/upscale")
def upscale_images(pid: str, req: Select):
    """Amplía ×4 (Real-ESRGAN) las imágenes de las escenas elegidas; las de ≥1280 px de ancho no cambian."""
    if not images.upscale_available():
        raise HTTPException(400, "Ampliador no instalado")
    p = load(pid)
    todo = [s for s in pick(p, req, "image") if s.get("image") and not s.get("video")]
    if not todo:
        raise HTTPException(400, "No hay imágenes para ampliar")

    def task(progress):
        n = _upscale_task(pid, todo, progress, 0.02, 1.0)
        progress(f"Ampliadas: {n} de {len(todo)}", 1.0)

    return start_job(pid, "upscale", task)


@router.post("/projects/{pid}/images")
def gen_images(pid: str, req: Select):
    p = load(pid)
    todo = pick(p, req, "image")
    if not todo:
        raise HTTPException(400, "No hay escenas para generar")
    return start_job(pid, "images", lambda progress: _images_task(pid, p, todo, progress))


@router.post("/projects/{pid}/scenes/{sid}/upload")
async def upload_image(pid: str, sid: str, file: UploadFile = File(...)):
    p = load(pid)
    s = next((x for x in p["scenes"] if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Escena no existe")
    name = _save_upload(file, PROJECTS / pid / "scenes" / sid, "image", IMG_EXT, 20 << 20)
    s["image"] = f"scenes/{sid}/{name}"
    s["image_rev"] += 1
    save(pid, p)
    return s


@router.post("/projects/{pid}/scenes/{sid}/video")
async def upload_video(pid: str, sid: str, file: UploadFile = File(...)):
    p = load(pid)
    s = next((x for x in p["scenes"] if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Escena no existe")
    name = _save_upload(file, PROJECTS / pid / "scenes" / sid, "video", VID_EXT, MAX_VIDEO)
    s["video"] = f"scenes/{sid}/{name}"
    s["video_rev"] += 1
    save(pid, p)
    return s


@router.delete("/projects/{pid}/scenes/{sid}/video")
def delete_video(pid: str, sid: str):
    p = load(pid)
    for s in p["scenes"]:
        if s["id"] == sid and s.get("video"):
            (PROJECTS / pid / s["video"]).unlink(missing_ok=True)
            s["video"] = None
    save(pid, p)
    return {"ok": True}


def _scene(p: dict, sid: str) -> dict:
    s = next((x for x in p["scenes"] if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Escena no existe")
    return s


@router.post("/projects/{pid}/assets")
async def upload_asset(pid: str, file: UploadFile = File(...)):
    """Imagen para capas (logo, sticker…); vive a nivel de proyecto para poder copiarla a todas las escenas."""
    pdir(pid)
    name = _save_upload(file, PROJECTS / pid / "assets", _id(), IMG_EXT, 20 << 20)
    return {"src": f"assets/{name}"}


@router.post("/projects/{pid}/assets/from_media")
def asset_from_media(pid: str, body: dict = Body(...)):
    src = _media_path(str(body.get("src", "")))
    if src.suffix.lower() not in IMG_EXT:
        raise HTTPException(400, "Solo imágenes")
    d = PROJECTS / pdir(pid).name / "assets"
    d.mkdir(exist_ok=True)
    dst = d / f"{_id()}{src.suffix.lower()}"
    shutil.copy2(src, dst)
    return {"src": f"assets/{dst.name}"}


@router.post("/projects/{pid}/scenes/{sid}/reference")
async def upload_reference(pid: str, sid: str, file: UploadFile = File(...)):
    """Imagen de referencia: al generar, la IA parte de ella (img2img) en vez de empezar de cero."""
    p = load(pid)
    s = _scene(p, sid)
    name = _save_upload(file, PROJECTS / pid / "scenes" / sid, "ref", IMG_EXT, 20 << 20)
    s.update(ref=f"scenes/{sid}/{name}", ref_rev=s["ref_rev"] + 1)
    save(pid, p)
    return s


@router.post("/projects/{pid}/scenes/{sid}/reference/from")
def reference_from(pid: str, sid: str, body: dict = Body(default={})):
    """Usa como referencia la imagen actual de la escena o el retrato de un personaje (body.character)."""
    p = load(pid)
    s = _scene(p, sid)
    cid = body.get("character")
    src_rel = _char(p, cid).get("image") if cid else s.get("image")
    if not src_rel or not (PROJECTS / pid / src_rel).exists():
        raise HTTPException(400, "No hay imagen para usar como referencia")
    src = PROJECTS / pid / src_rel
    d = PROJECTS / pid / "scenes" / sid
    for old in d.glob("ref.*"):
        old.unlink()
    shutil.copy2(src, d / f"ref{src.suffix}")
    s.update(ref=f"scenes/{sid}/ref{src.suffix}", ref_rev=s["ref_rev"] + 1)
    save(pid, p)
    return s


@router.delete("/projects/{pid}/scenes/{sid}/reference")
def delete_reference(pid: str, sid: str):
    p = load(pid)
    s = _scene(p, sid)
    if s.get("ref"):
        (PROJECTS / pid / s["ref"]).unlink(missing_ok=True)
    s["ref"] = None
    save(pid, p)
    return s


@router.post("/projects/{pid}/scenes/{sid}/audio")
async def upload_audio(pid: str, sid: str, file: UploadFile = File(...)):
    """Audio propio (voz grabada) para la escena; no se regenera con TTS."""
    p = load(pid)
    s = _scene(p, sid)
    d = PROJECTS / pid / "scenes" / sid
    name = _save_upload(file, d, "upload", AUD_EXT, MAX_MUSIC)
    try:
        dur = voice.duration(d / name)
    except Exception:  # noqa: BLE001
        (d / name).unlink(missing_ok=True)
        raise HTTPException(400, "No se pudo leer el audio")
    (d / "voice.wav").unlink(missing_ok=True)
    s.update(voice=f"scenes/{sid}/{name}", voice_rev=s["voice_rev"] + 1, voice_dur=round(dur, 2),
             voice_src="upload", voice_text=s["text"], voice_key="upload")
    save(pid, p)
    return s


@router.delete("/projects/{pid}/scenes/{sid}/audio")
def delete_audio(pid: str, sid: str):
    p = load(pid)
    s = _scene(p, sid)
    if s.get("voice"):
        (PROJECTS / pid / s["voice"]).unlink(missing_ok=True)
    s.update(voice=None, voice_dur=0, voice_src="tts", voice_key="")
    save(pid, p)
    return s


# ---------------------------------------------------------------- biblioteca de medios (imágenes y videos de todos los proyectos)
@router.get("/library/media")
def lib_media(kind: str = "image"):
    exts = IMG_EXT if kind == "image" else VID_EXT
    stem = "image" if kind == "image" else "video"
    found = []
    for f in PROJECTS.glob(f"*/scenes/*/{stem}.*"):
        if f.suffix.lower() in exts:
            found.append(f)
    if kind == "image":
        found += [f for f in PROJECTS.glob("*/characters/*/image.*") if f.suffix.lower() in exts]
        found += [f for f in (LIB / "characters").glob("*/image.*") if f.suffix.lower() in exts]
        found += [f for f in PROJECTS.glob("*/assets/*") if f.suffix.lower() in exts]
    found.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    base = common.app_data(APP_ID)
    return [{"src": f.relative_to(base).as_posix(), "size": f.stat().st_size} for f in found[:300]]


def _media_path(src: str) -> Path:
    base = common.app_data(APP_ID).resolve()
    f = (base / src).resolve()
    if base not in f.parents or not f.is_file() or f.suffix.lower() not in IMG_EXT + VID_EXT:
        raise HTTPException(404, "No existe")
    return f


@router.get("/library/media/file")
def lib_media_file(src: str):
    return FileResponse(_media_path(src))


@router.post("/projects/{pid}/scenes/{sid}/use_media")
def use_media(pid: str, sid: str, body: dict = Body(...)):
    """Copia una imagen o video de la biblioteca a la escena."""
    src = _media_path(str(body.get("src", "")))
    p = load(pid)
    s = _scene(p, sid)
    d = PROJECTS / pid / "scenes" / sid
    d.mkdir(parents=True, exist_ok=True)
    is_img = src.suffix.lower() in IMG_EXT
    stem = "image" if is_img else "video"
    dst = d / f"{stem}{src.suffix.lower()}"
    if src.resolve() != dst.resolve():
        for old in d.glob(f"{stem}.*"):
            old.unlink()
        shutil.copy2(src, dst)
    if is_img:
        s.update(image=f"scenes/{sid}/{dst.name}", image_rev=s["image_rev"] + 1)
    else:
        s.update(video=f"scenes/{sid}/{dst.name}", video_rev=s["video_rev"] + 1)
    save(pid, p)
    return s


def _voices_task(pid: str, p: dict, todo: list[dict], progress, lo: float = 0.0, hi: float = 1.0) -> None:
    items = []
    for s in todo:
        items.append({**scene_voice(p, s), "text": s["text"], "out": str(PROJECTS / pid / "scenes" / s["id"] / "voice.wav")})
        if pid in JOBS:
            scene_state(pid, s["id"], "voice")

    def cb(d: int, n: int) -> None:
        progress(f"Voz {d}/{n}", lo + (hi - lo) * d / n)
        if JOBS.get(pid, {}).get("stages"):
            stage(pid, "voices", d / n)

    durs = voice.synth_batch(items, cb)
    p2 = load(pid)
    done = {s["id"]: (d, s) for s, d in zip(todo, durs)}
    for s in p2["scenes"]:
        if s["id"] in done:
            d, src = done[s["id"]]
            for old in (PROJECTS / pid / "scenes" / s["id"]).glob("upload.*"):
                old.unlink()
            s.update(voice=f"scenes/{s['id']}/voice.wav", voice_rev=s["voice_rev"] + 1, voice_dur=round(d, 2),
                     voice_text=src["text"], voice_key=voice_key(p, src), voice_src="tts")
            scene_state(pid, s["id"], "voice_done")
    save(pid, p2)


@router.post("/projects/{pid}/voices")
def gen_voices(pid: str, req: Select):
    p = load(pid)
    todo = [s for s in pick(p, req, "voice") if s["text"].strip()]
    if not todo:
        raise HTTPException(400, "No hay escenas con texto para narrar")
    return start_job(pid, "voices", lambda progress: _voices_task(pid, p, todo, progress))


class Preview(BaseModel):
    voice: str
    style: str = "standard"
    speed: float = 1.0
    text: str = ""


@router.post("/voice/preview")
def voice_preview(req: Preview):
    """Muestra corta de una voz/estilo (se sobrescribe cada vez)."""
    out = common.app_data(APP_ID) / "preview" / "voice.wav"
    lang = "en" if req.voice.endswith(":en") or req.voice[6:8] == "en" else "es"
    text = req.text or ("Hola, así sonará la narración de tu video." if lang == "es" else "Hi, this is how your video narration will sound.")
    voice.synth_batch([{"text": text[:300], "voice": req.voice, "style": req.style, "speed": req.speed, "out": str(out)}])
    return FileResponse(out, media_type="audio/wav")


# ---------------------------------------------------------------- render y "Crear video"
def render_scene(pid: str, p: dict, s: dict, clip: Path, fade_in: bool = True, fade_out: bool = True) -> None:
    """Un clip de escena con su animación, intensidad, voz y subtítulos (render.configure ya aplicado)."""
    d = PROJECTS / pid
    dur = scene_dur(s)
    has_voice = bool(s.get("voice")) and (d / s["voice"]).exists()
    subs = None
    sub_cfg = p.get("subtitles", SUBS_DEFAULT)
    text = (s.get("caption") or s["text"]).strip()
    if sub_cfg.get("enabled") and text:
        start = VOICE_DELAY if has_voice else 0.2
        end = start + s["voice_dur"] if has_voice and s.get("voice_dur") else dur - 0.3
        subs = {"text": text, "start": start, "end": end, "style": sub_cfg}
    gain = 1.0
    if s.get("voice_src") == "upload":   # el TTS ya trae el volumen aplicado; el audio subido no
        gain = scene_voice(p, s)["volume"]
    render.render_clip(d / s["image"] if s.get("image") else None, d / s["voice"] if has_voice else None,
                       dur, s["motion"], p["aspect"], clip, effect=s.get("effect", "none"),
                       particles=s.get("particles", "none"),
                       depth=d / "scenes" / s["id"] / f"depth_{s['image_rev']}.png",
                       video=d / s["video"] if s.get("video") else None,
                       fade_in=fade_in, fade_out=fade_out, voice_delay=VOICE_DELAY if has_voice else 0,
                       intensity=s.get("intensity", 1.0), voice_gain=gain, subs=subs,
                       layers=[{**L, "src": str(d / L["src"]) if L.get("src") else ""} for L in s.get("layers", [])])


def _ensure_depth(pid: str, scenes: list[dict], progress, lo: float, hi: float) -> None:
    d = PROJECTS / pid
    need = [s for s in scenes if not s.get("video") and s["motion"].startswith(("parallax", "layers"))
            and not (d / "scenes" / s["id"] / f"depth_{s['image_rev']}.png").exists()]
    if need:
        progress("Calculando profundidad (paralaje)…", lo)
        depth.generate([{"image": d / s["image"], "out": d / "scenes" / s["id"] / f"depth_{s['image_rev']}.png"}
                        for s in need], lambda k, n: progress(f"Profundidad {k}/{n}", lo + (hi - lo) * k / n))


@router.post("/projects/{pid}/scenes/{sid}/preview")
def preview_scene(pid: str, sid: str):
    """Vista previa rápida de una escena (720p, calidad borrador) en scenes/<sid>/preview.mp4."""
    p = load(pid)
    s = _scene(p, sid)
    if not s.get("image") and not s.get("video"):
        raise HTTPException(400, "La escena no tiene imagen ni video")

    def task(progress):
        render.configure(p["aspect"], 720, 30, *catalog.QUALITY["draft"])
        _ensure_depth(pid, [s], progress, 0.0, 0.4)
        progress("Renderizando vista previa…", 0.45)
        render_scene(pid, p, s, PROJECTS / pid / "scenes" / sid / "preview.mp4")
        p2 = load(pid)
        for x in p2["scenes"]:
            if x["id"] == sid:
                x["preview_rev"] = x.get("preview_rev", 0) + 1
        save(pid, p2)

    return start_job(pid, "preview", task)


def _clips_task(pid: str, p: dict, progress, lo: float, hi: float) -> None:
    d = PROJECTS / pid
    scenes = p["scenes"]
    ex = p["export"]
    preset, crf = catalog.QUALITY[ex["quality"]]
    render.configure(p["aspect"], catalog.RESOLUTIONS[ex["resolution"]], int(ex["fps"]), preset, crf)
    span = hi - lo
    _ensure_depth(pid, scenes, progress, lo, lo + 0.1 * span)
    trans = [catalog.TRANSITIONS.get(s.get("transition", "fade"), catalog.TRANSITIONS["fade"])[2] for s in scenes[:-1]]
    xf = any(trans)
    clips = []
    for i, s in enumerate(scenes):
        progress(f"Renderizando escena {i + 1}/{len(scenes)}", lo + span * (0.1 + 0.75 * i / len(scenes)))
        if JOBS[pid].get("stages"):
            stage(pid, "render", i / len(scenes))
        scene_state(pid, s["id"], "render")
        clip = d / "scenes" / s["id"] / "clip.mp4"
        render_scene(pid, p, s, clip, fade_in=(i == 0 or not xf), fade_out=(i == len(scenes) - 1 or not xf))
        clips.append(clip)
        scene_state(pid, s["id"], "done")
    if JOBS[pid].get("stages"):
        stage(pid, "render", 1)
    progress("Uniendo escenas y transiciones…", lo + span * 0.88)
    mus = music_path(p)
    joined = d / ("joined.mp4" if mus else "output.mp4")
    render.assemble(clips, trans, joined, catalog.TRANSITION_SEC)
    if mus:
        progress("Mezclando música…", lo + span * 0.96)
        render.add_music(joined, mus, d / "output.mp4", p["music"]["volume"], p["music"].get("duck", True))
        joined.unlink(missing_ok=True)
    if JOBS[pid].get("stages"):
        stage(pid, "export", 1)


def _check_renderable(p: dict, need_images: bool = True) -> None:
    if not p["scenes"]:
        raise HTTPException(400, "No hay escenas")
    if need_images:
        missing = [i + 1 for i, s in enumerate(p["scenes"]) if not s.get("image") and not s.get("video")]
        if missing:
            raise HTTPException(400, f"Faltan imágenes en las escenas: {missing}")


@router.post("/projects/{pid}/render")
def render_project(pid: str):
    p = load(pid)
    _check_renderable(p)
    return start_job(pid, "render", lambda progress: _clips_task(pid, p, progress, 0.0, 1.0))


def plan(p: dict) -> dict:
    """Qué falta por hacer y cuánto tardará (aprox., medido en este equipo: i3 sin GPU)."""
    sc = p["scenes"]
    imgs = [s for s in sc if not s.get("image") and not s.get("video")]
    voices = [s for s in sc if voice_stale(p, s)]
    ex = p["export"]
    scale = (catalog.RESOLUTIONS[ex["resolution"]] / 720) ** 2 * ex["fps"] / 30
    qf = {"draft": 0.5, "medium": 1.0, "high": 1.7, "ultra": 2.8}[ex["quality"]]
    t_img = (60 + 45 * len(imgs)) if imgs else 0
    if imgs and p.get("upscale") and images.upscale_available():
        t_img += 5 + 15 * len(imgs)
    t_voice = (4 + 2.5 * len(voices)) if voices else 0
    t_render, total_dur = 0.0, 0.0
    for s in sc:
        dur = scene_dur(s) if not (s in voices) else max(len(s["text"]) / 14 + PAD, MIN_DUR)
        total_dur += dur
        m = s["motion"]
        per = 9.0 if m.startswith("layers") else 2.5 if m.startswith("parallax") else 1.2
        if s.get("video"):
            per = 0.8
        per += 1.5 if s.get("particles", "none") != "none" else 0
        t_render += dur * per * scale * qf + (15 if m.startswith(("parallax", "layers")) else 0)
    trans = any(catalog.TRANSITIONS.get(s.get("transition"), (0, 0, None))[2] for s in sc[:-1])
    t_join = total_dur * (0.8 * scale * qf if trans else 0.05) + (total_dur * 0.1 if music_path(p) else 0)
    return {"scenes": len(sc), "missing_images": len(imgs), "voices_todo": len(voices),
            "characters": len(p["characters"]), "consistent_characters": len([c for c in p["characters"] if c["description"].strip()]),
            "video_seconds": round(total_dur, 1),
            "estimate_seconds": round(t_img + t_voice + t_render + t_join),
            "parts": {"images": round(t_img), "voices": round(t_voice), "render": round(t_render), "join": round(t_join)},
            "images_available": images.available()}


@router.get("/projects/{pid}/plan")
def get_plan(pid: str):
    return plan(load(pid))


class Build(BaseModel):
    images: bool = True        # generar imágenes faltantes con IA
    voices: bool = True        # generar voces faltantes o desactualizadas


@router.post("/projects/{pid}/build")
def build(pid: str, req: Build):
    """'Crear video': imágenes faltantes → voces → clips por escena → transiciones → música → exportación."""
    p = load(pid)
    _check_renderable(p, need_images=False)
    imgs = [s for s in p["scenes"] if not s.get("image") and not s.get("video")]
    if imgs and not (req.images and images.available()):
        raise HTTPException(400, f"Faltan imágenes en las escenas: {[p['scenes'].index(s) + 1 for s in imgs]}")
    voices = [s for s in p["scenes"] if req.voices and voice_stale(p, s)]

    def task(progress):
        if imgs:
            _images_task(pid, p, imgs, progress, 0.0, 0.55)
        stage(pid, "images", 1)
        if voices:
            _voices_task(pid, load(pid), voices, progress, 0.55, 0.62)
        stage(pid, "voices", 1)
        _clips_task(pid, load(pid), progress, 0.62, 1.0)

    return start_job(pid, "build", task, stages=["images", "voices", "render", "export"])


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
