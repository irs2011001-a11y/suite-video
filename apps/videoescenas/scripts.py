"""Guion/idea → escenas. Motores: reglas (sin IA, siempre disponible) y Ollama local (opcional)."""
from __future__ import annotations

import json
import re
import urllib.request

OLLAMA = "http://127.0.0.1:11434"   # 127.0.0.1: el rechazo es inmediato (localhost tarda ~2 s en Windows)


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
        "'image_prompt' (a vivid visual description ALWAYS written in ENGLISH, even when the narration is in another "
        "language; describe the characters' look instead of their names, max 25 words). Reply ONLY with JSON: {\"scenes\":[{\"text\":\"...\",\"image_prompt\":\"...\"}]}\n\n"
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
    bad = [i for i, s in enumerate(out) if not s["image_prompt"] or not looks_english(s["image_prompt"])]
    if bad:   # los modelos pequeños a veces escriben el prompt en el idioma del guion
        fixed = llm_translate_prompts([out[i]["image_prompt"] or out[i]["text"] for i in bad], model)
        for i, t in zip(bad, fixed):
            out[i]["image_prompt"] = t
    return out


_ES = {"el", "la", "los", "las", "de", "del", "con", "por", "una", "un", "que", "en", "su", "sus", "y", "se", "al", "sobre"}
_EN = {"the", "a", "an", "of", "with", "on", "in", "and", "at", "its", "his", "her", "under", "over", "by"}


def looks_english(t: str) -> bool:
    w = re.findall(r"[a-záéíóúñü]+", t.lower())
    return sum(x in _EN for x in w) >= sum(x in _ES for x in w) and not re.search(r"[áéíóúñ¿¡]", t.lower())


def llm_translate_prompts(prompts: list[str], model: str) -> list[str]:
    prompt = ("Translate each image description to English (visual description, max 25 words each, keep the order). "
              'Reply ONLY JSON: {"prompts":["..."]}\n\n' + json.dumps(prompts, ensure_ascii=False))
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json",
                       "options": {"temperature": 0.2}}).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/generate", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            got = [str(x).strip() for x in json.loads(json.load(r)["response"]).get("prompts", [])]
    except Exception:  # noqa: BLE001
        got = []
    return [g if g else p for g, p in zip(got + [""] * len(prompts), prompts)]


def split_count(text: str, n: int) -> list[str]:
    """Divide en ~n escenas: oraciones repartidas en n grupos de longitud parecida (n=0 → por reglas)."""
    if n <= 0:
        return split_rules(text)
    sents = [s for p in re.split(r"\n\s*\n", text.strip())
             for s in re.split(r"(?<=[.!?…])\s+", " ".join(p.split())) if s]
    if not sents:
        return []
    n = min(n, len(sents))
    total = sum(len(s) for s in sents)
    out, cur, acc = [], [], 0
    for i, s in enumerate(sents):
        cur.append(s)
        acc += len(s)
        left_sents, left_groups = len(sents) - i - 1, n - len(out) - 1
        if left_groups > 0 and (acc >= total * (len(out) + 1) / n or left_sents == left_groups):
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


_STOP = {"El", "La", "Los", "Las", "Un", "Una", "Y", "Pero", "Cuando", "Entonces", "De", "En", "Al", "Del", "Por", "Con",
         "Era", "Había", "Un", "Ese", "Esa", "Este", "Esta", "Fin", "The", "A", "An", "And", "But", "When", "Then", "Once",
         "One", "There", "It", "He", "She", "They", "In", "On", "At", "Of", "His", "Her", "Their", "End", "Si", "No", "Sí",
         "Yo", "Tú", "Él", "Ella", "Ellos", "Mi", "Su", "Sus", "Que", "Qué", "Como", "Cómo", "Hoy", "Ahora", "Luego"}


def find_names(text: str, limit: int = 6) -> list[str]:
    """Sin IA: palabras con mayúscula que se repiten y no van al inicio típico de frase → posibles personajes."""
    words = re.findall(r"\b[A-ZÁÉÍÓÚÑ][a-záéíóúñü]{2,}\b", text)
    counts: dict[str, int] = {}
    for w in words:
        if w not in _STOP:
            counts[w] = counts.get(w, 0) + 1
    return [w for w, c in sorted(counts.items(), key=lambda x: -x[1]) if c >= 2][:limit]


def llm_characters(text: str, model: str) -> list[dict]:
    prompt = ("List the main characters of this story. For each give 'name' and 'description' (English, visual only: "
              "species/age, colors, clothing; max 20 words). Reply ONLY JSON: {\"characters\":[{\"name\":\"\",\"description\":\"\"}]}"
              f"\n\nSTORY:\n{text}")
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json"}).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        raw = json.load(r)["response"]
    return [{"name": str(c.get("name", "")).strip(), "description": str(c.get("description", "")).strip()}
            for c in json.loads(raw).get("characters", []) if str(c.get("name", "")).strip()]


def llm_image_prompt(text: str, current: str, characters: list[str], model: str) -> str:
    """Prompt de imagen en inglés para una escena (para SD-Turbo: concreto, visual, sin texto escrito)."""
    who = "; ".join(c for c in characters if c) or "none"
    prompt = ("Write ONE image prompt in English for an illustration of this video scene. Describe only what is visible: "
              "subject, action, setting, lighting, camera framing. Max 30 words, no names, no text or letters in the image. "
              f"Characters present (keep their look): {who}.\n"
              f"Scene narration: {text.strip() or '(none)'}\nCurrent prompt (improve it if useful): {current.strip() or '(none)'}\n"
              'Reply ONLY JSON: {"image_prompt":"..."}')
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json",
                       "options": {"temperature": 0.4}}).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        raw = json.load(r)["response"]
    out = " ".join(str(json.loads(raw).get("image_prompt", "")).split())
    if not out:
        raise RuntimeError("El modelo no devolvió un prompt")
    if not looks_english(out):
        out = llm_translate_prompts([out], model)[0]
    return out[:400]
