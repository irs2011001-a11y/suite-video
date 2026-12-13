"""Transcripción local con faster-whisper (gratis, offline tras la primera descarga del modelo)."""
from __future__ import annotations

_models: dict = {}


def get_model(name: str):
    if name not in _models:
        from faster_whisper import WhisperModel
        _models[name] = WhisperModel(name, device="cpu", compute_type="int8")
    return _models[name]


def transcribe(path: str, language: str | None, model_name: str, progress) -> tuple[list[dict], str]:
    progress("Cargando modelo (la primera vez se descarga)…", 0.02)
    model = get_model(model_name)
    segs, info = model.transcribe(
        path,
        language=language or None,
        word_timestamps=True,
        vad_filter=True,
    )
    total = max(info.duration, 0.1)
    out = []
    for s in segs:
        words = [
            {"word": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)}
            for w in (s.words or [])
            if w.word.strip()
        ]
        out.append({
            "start": round(s.start, 3),
            "end": round(s.end, 3),
            "text": s.text.strip(),
            "words": words,
        })
        progress("Transcribiendo…", min(0.98, 0.05 + 0.93 * s.end / total))
    return out, info.language
