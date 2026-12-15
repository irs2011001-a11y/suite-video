"""Voz en off local y gratuita.

Motores:
- Piper (neuronal, data/piper/venv + data/piper/voices): varias voces es/en, estilos, velocidad.
- Windows SAPI (respaldo, siempre disponible): Sabina (es) y Zira (en).

Id de voz: "piper:<modelo>[#<speaker>]" o "sapi:<es|en>".
Estilo: ajusta ritmo/variación de Piper + posproceso FFmpeg (tono, compresión, eco).
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import wave
from pathlib import Path

from core import common

PS1 = Path(__file__).with_name("sapi.ps1")
WORKER = Path(__file__).with_name("ttsworker.py")
PIPER_PY = Path(os.environ.get("SUITE_PIPER_PY", common.DATA / "piper" / "venv" / "Scripts" / "python.exe"))
VOICES_DIR = common.DATA / "piper" / "voices"
CULTURE = {"es": "es-MX", "en": "en-US"}

# Nombres amables para las voces conocidas (las demás se muestran por su id)
KNOWN = {
    "es_MX-claude-high": ("Claude (México)", "F"), "es_MX-ald-medium": ("Aldo (México)", "M"),
    "es_AR-daniela-high": ("Daniela (Argentina)", "F"), "es_ES-davefx-medium": ("Dave (España)", "M"),
    "en_US-amy-medium": ("Amy (US)", "F"), "en_US-ryan-medium": ("Ryan (US)", "M"),
    "en_US-kristin-medium": ("Kristin (US)", "F"), "en_US-lessac-medium": ("Lessac (US)", "F"),
}
SPEAKERS = {"es_ES-sharvard-medium": [("Sharvard M (España)", "M"), ("Sharvard F (España)", "F")]}
# libritts_r tiene 900+ hablantes; exponemos una selección variada
LIBRITTS_PICK = [(0, "F"), (14, "M"), (27, "F"), (51, "M"), (90, "F"), (123, "M")]

# estilo → (length_scale, noise_scale, noise_w, silencio entre frases, filtro FFmpeg con {pitch})
STYLES = {
    "standard":     (1.00, 0.667, 0.8, 0.25, ""),
    "friendly":     (0.98, 0.75, 0.9, 0.25, "{pitch:1.03},equalizer=f=3000:t=q:w=1:g=2"),
    "professional": (1.03, 0.5, 0.6, 0.3, "acompressor=threshold=0.1:ratio=3:attack=10:release=200"),
    "energetic":    (0.86, 0.8, 0.9, 0.15, "{pitch:1.05},volume=1.15"),
    "calm":         (1.18, 0.5, 0.6, 0.45, "{pitch:0.98},volume=0.9"),
    "dramatic":     (1.15, 0.85, 1.0, 0.5, "{pitch:0.96},aecho=0.8:0.6:60|120:0.25|0.15"),
    "educational":  (1.08, 0.6, 0.7, 0.4, ""),
    "podcast":      (1.00, 0.6, 0.7, 0.3, "equalizer=f=120:t=q:w=1:g=3,acompressor=threshold=0.08:ratio=4:attack=5:release=150"),
}


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, check=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def piper_available() -> bool:
    return PIPER_PY.exists() and any(VOICES_DIR.glob("*.onnx"))


def catalog() -> list[dict]:
    """Voces disponibles: [{id, lang, name, gender, engine}]."""
    out = [{"id": "sapi:es", "lang": "es", "name": "Sabina (Windows)", "gender": "F", "engine": "sapi"},
           {"id": "sapi:en", "lang": "en", "name": "Zira (Windows)", "gender": "F", "engine": "sapi"}]
    if not PIPER_PY.exists():
        return out
    for cfg in sorted(VOICES_DIR.glob("*.onnx.json")):
        model = cfg.name[:-len(".onnx.json")]
        lang = model[:2]
        if model in SPEAKERS:
            out += [{"id": f"piper:{model}#{i}", "lang": lang, "name": n, "gender": g, "engine": "piper"}
                    for i, (n, g) in enumerate(SPEAKERS[model])]
        elif "libritts" in model:
            out += [{"id": f"piper:{model}#{i}", "lang": lang, "name": f"LibriTTS #{i} (US)", "gender": g, "engine": "piper"}
                    for i, g in LIBRITTS_PICK]
        else:
            n, g = KNOWN.get(model, (model, ""))
            out.append({"id": f"piper:{model}", "lang": lang, "name": n, "gender": g, "engine": "piper"})
    return out


def default_voice(lang: str) -> str:
    pref = {"es": "piper:es_MX-claude-high", "en": "piper:en_US-amy-medium"}.get(lang, "")
    ids = {v["id"] for v in catalog()}
    if pref in ids:
        return pref
    return next((v["id"] for v in catalog() if v["lang"] == lang and v["engine"] == "piper"), f"sapi:{lang}")


def _post_filter(style: str, speed: float, volume: float, rate: int) -> str:
    f = STYLES.get(style, STYLES["standard"])[4]
    if "{pitch:" in f:  # {pitch:1.03} → cambia el tono sin cambiar la duración
        a, b = f.index("{pitch:"), f.index("}")
        k = float(f[a + 7:b])
        f = f[:a] + f"asetrate={int(rate * k)},aresample={rate},atempo={1 / k:.4f}" + f[b + 1:]
    parts = [x for x in [f, f"atempo={speed:.3f}" if abs(speed - 1) > 0.01 else "",
                         f"volume={volume:.2f}" if abs(volume - 1) > 0.01 else ""] if x]
    return ",".join(parts)


def _finish(raw: Path, out: Path, style: str, speed: float, volume: float) -> None:
    with wave.open(str(raw)) as w:
        rate = w.getframerate()
    af = _post_filter(style, speed, volume, rate)
    if not af:
        raw.replace(out)
        return
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", af, str(out)], capture_output=True, text=True)
    raw.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError(f"Posproceso de voz falló: {r.stderr[-300:]}")


def _sapi(text: str, lang: str, out: Path) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
        tmp = f.name
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PS1),
                            "-TextFile", tmp, "-Out", str(out), "-Culture", CULTURE.get(lang, "es-MX"), "-Rate", "0"],
                           capture_output=True, text=True)
        if r.returncode != 0 or not out.exists():
            raise RuntimeError(f"Voz falló: {(r.stderr or r.stdout)[-400:]}")
    finally:
        Path(tmp).unlink(missing_ok=True)


def synth_batch(items: list[dict], progress=None) -> list[float]:
    """items: [{text, voice, style, speed, volume, out}] → duraciones. Las de Piper van en un solo proceso."""
    raws: list[Path] = []
    piper_jobs = []
    for it in items:
        out = Path(it["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        raw = out.with_name(out.stem + "_raw.wav")
        raws.append(raw)
        vid = it.get("voice") or "sapi:es"
        if vid.startswith("piper:") and PIPER_PY.exists():
            model, _, spk = vid[6:].partition("#")
            onnx = VOICES_DIR / f"{model}.onnx"
            if not onnx.exists():
                raise RuntimeError(f"Voz Piper no instalada: {model}")
            ls, ns, nw, sil, _ = STYLES.get(it.get("style") or "standard", STYLES["standard"])
            sp = max(0.5, min(float(it.get("speed") or 1), 2.0))
            it["_piper_speed"] = True       # la velocidad va en length_scale (mejor calidad que atempo)
            piper_jobs.append({"model": str(onnx), "text": it["text"], "out": str(raw), "speaker": int(spk) if spk else None,
                               "length_scale": ls / sp, "noise_scale": ns, "noise_w": nw, "silence": sil})
    total, done = len(items), 0
    if piper_jobs:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(piper_jobs, f, ensure_ascii=False)
            jf = f.name
        try:
            p = subprocess.Popen([str(PIPER_PY), str(WORKER), jf], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, errors="replace")
            tail: list[str] = []
            for line in p.stdout:  # type: ignore[union-attr]
                line = line.strip()
                if line.startswith("DONE "):
                    done += 1
                    if progress:
                        progress(done, total)
                elif line:
                    tail = (tail + [line])[-8:]
            if p.wait() != 0:
                raise RuntimeError("Piper falló: " + " | ".join(tail[-3:]))
        finally:
            Path(jf).unlink(missing_ok=True)
    durs = []
    for it, raw in zip(items, raws):
        vid = it.get("voice") or "sapi:es"
        if not raw.exists():  # SAPI (o Piper no instalado → respaldo SAPI en el idioma de la voz)
            lang = vid[5:] if vid.startswith("sapi:") else vid[6:8]
            _sapi(it["text"], lang, raw)
            done += 1
            if progress:
                progress(done, total)
        out = Path(it["out"])
        speed = 1.0 if it.get("_piper_speed") else max(0.5, min(float(it.get("speed") or 1), 2.0))
        _finish(raw, out, it.get("style") or "standard", speed, float(it.get("volume") or 1))
        durs.append(duration(out))
    return durs


def synth(text: str, lang: str, out: Path, rate: int = 0) -> float:
    """Compatibilidad: voz SAPI simple."""
    return synth_batch([{"text": text, "voice": f"sapi:{lang}", "out": str(out)}])[0]
