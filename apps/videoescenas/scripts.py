"""Guion/idea → escenas. Motores: reglas (sin IA, siempre disponible) y Ollama local (opcional)."""
from __future__ import annotations

import json
import re
import urllib.request

OLLAMA = "http://localhost:11434"


def split_rules(text: str, max_chars: int = 220) -> list[str]:
    """Separa por párrafos; los largos se parten por oraciones y se agrupan hasta max_chars."""
    out: list[str] = []
    for para in re.split(r"\n\s*\n", text.strip()):
        para = " ".join(para.split())
        if not para:
            continue
        if len(para) <= max_chars:
            out.append(para)
            continue
        cur = ""
        for s in re.split(r"(?<=[.!?¡¿…])\s+", para):
            if cur and len(cur) + 1 + len(s) > max_chars:
                out.append(cur)
                cur = s
            else:
                cur = f"{cur} {s}".strip()
        if cur:
            out.append(cur)
    return out


def to_english(text: str, lang: str) -> str:
    """Prompt de imagen en inglés. Solo traduce si el modelo Argos ya está instalado (sin descargas)."""
    if lang == "en":
        return text
    try:
        import argostranslate.translate as tr

        from apps.subtitulos.translate import _patch_sentence_splitter

        codes = {l.code: l for l in tr.get_installed_languages()}
        if lang in codes and "en" in codes and codes[lang].get_translation(codes["en"]):
            _patch_sentence_splitter()
            sents = re.split(r"(?<=[.!?¡¿…])\s+", text.strip())
            return " ".join(tr.translate(x, lang, "en") for x in sents if x)
    except Exception:  # noqa: BLE001
        pass
    return text


def ollama_models() -> list[str] | None:
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=1.5) as r:
            return [m["name"] for m in json.load(r).get("models", [])]
    except Exception:  # noqa: BLE001
        return None


def llm_scenes(mode: str, text: str, lang: str, count: int, model: str) -> list[dict]:
    """mode: 'idea' (crea guion desde una idea) | 'script' (divide un guion). Devuelve [{text, image_prompt}]."""
    name = "Spanish" if lang == "es" else "English"
    if mode == "idea":
        task = f"Write a short story/video script about this idea, in {name}, split into about {count} scenes."
    else:
        task = f"Split this script into about {count} scenes, keeping the original wording, in {name}."
    prompt = (
        f"{task}\nFor each scene give: 'text' (narration, 1-3 short sentences, in {name}) and "
        "'image_prompt' (a vivid visual description in English, no character names beyond what is needed, "
        "max 25 words). Reply ONLY with JSON: {\"scenes\":[{\"text\":\"...\",\"image_prompt\":\"...\"}]}\n\n"
        f"INPUT:\n{text}"
    )
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json"}).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        raw = json.load(r)["response"]
    scenes = json.loads(raw).get("scenes", [])
    out = [{"text": str(s.get("text", "")).strip(), "image_prompt": str(s.get("image_prompt", "")).strip()}
           for s in scenes if str(s.get("text", "")).strip()]
    if not out:
        raise RuntimeError("El modelo no devolvió escenas")
    return out
