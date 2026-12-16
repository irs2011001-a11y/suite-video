"""Render: cada escena = imagen animada (cámara + efecto + partículas, o paralaje 2.5D) + voz, con fundido; luego concat.

Animaciones (todas locales y gratuitas, solo FFmpeg + numpy):
- motion:    still | zoom_in | zoom_out | pan_right | pan_left | slide_up | slide_down | ken_burns | drift | tilt |
             rotate3d | pulse | vortex | bounce | parallax_h | parallax_v | layers_hop | layers_idle
             (parallax_* y layers_* requieren mapa de profundidad). Todas aceptan intensidad 0–2.
- effect:    none | breathe | sway | float | shake   (se suma al movimiento de cámara)
- particles: none | snow | rain | stars | bubbles | fireflies   (capa superpuesta con mezcla "screen")
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np

FPS = 30                      # se ajusta por render con configure(); solo corre un trabajo a la vez
SIZES = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (720, 720)}
X264 = ("veryfast", 20)        # (preset, crf) del clip; configure() lo cambia según la calidad
MOTIONS = ["zoom_in", "zoom_out", "pan_right", "pan_left"]          # ciclo por defecto al crear escenas
ALL_MOTIONS = (["still"] + MOTIONS + ["slide_up", "slide_down", "ken_burns", "drift", "tilt", "rotate3d", "pulse",
                                      "vortex", "bounce", "parallax_h", "parallax_v", "layers_hop", "layers_idle"])
EFFECTS = ["none", "breathe", "sway", "float", "shake"]
PARTICLES = ["none", "snow", "rain", "stars", "bubbles", "fireflies"]
FADE = 0.3


def size_for(aspect: str, res: int = 720) -> tuple[int, int]:
    """Tamaño de salida: res es el lado corto (720, 1080, 1440)."""
    if aspect == "9:16":
        return res, res * 16 // 9 // 2 * 2
    if aspect == "1:1":
        return res, res
    return res * 16 // 9 // 2 * 2, res


def configure(aspect: str, res: int, fps: int, preset: str, crf: int) -> None:
    global FPS, X264
    FPS = fps
    X264 = (preset, crf)
    SIZES[aspect] = size_for(aspect, res)


def run(args: list[str], cwd: Path | None = None) -> None:
    r = subprocess.run(args, capture_output=True, text=True, errors="replace", cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


# ------------------------------------------------------------------ cámara + efecto (zoompan)
def _camera(motion: str, n: int, k: float = 1.0) -> tuple[str, str, str]:
    """(zoom, x, y) de zoompan. k = intensidad (0 = quieto, 1 = normal, 2 = el doble)."""
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    f, p = FPS, f"(on/{n})"
    if motion == "zoom_out":
        return f"1+{0.15 * k:.4f}*(1-{p})", cx, cy
    if motion in ("pan_right", "pan_left", "slide_up", "slide_down"):
        z = f"{1 + 0.12 * k:.4f}"
        prog = p if motion in ("pan_right", "slide_down") else f"(1-{p})"
        return (z, f"(iw-iw/zoom)*{prog}", cy) if motion.startswith("pan") else (z, cx, f"(ih-ih/zoom)*{prog}")
    if motion == "ken_burns":   # acercamiento hacia un punto descentrado con leve paneo
        return f"1+{0.2 * k:.4f}*{p}", f"(iw-iw/zoom)*(0.25+0.5*{p})", f"(ih-ih/zoom)*(0.7-0.4*{p})"
    if motion == "drift":       # deriva lenta tipo Lissajous
        return (f"{1 + 0.08 * k:.4f}", f"(iw-iw/zoom)*(0.5+0.45*sin(2*PI*on/{f * 9}))",
                f"(ih-ih/zoom)*(0.5+0.45*sin(2*PI*on/{f * 13}+1))")
    if motion == "pulse":       # latido
        return f"1.01+{0.05 * k:.4f}*pow(abs(sin(PI*on/{f * 0.9})),3)", cx, cy
    if motion == "bounce":      # rebote
        return (f"{1 + 0.1 * k:.4f}", cx, f"{cy}+(ih-ih/zoom)/2*0.9*(2*abs(sin(PI*on/{f}))-1)")
    if motion == "vortex":      # acerca mientras gira (el giro va en _post)
        return f"1+{0.2 * k:.4f}*{p}", cx, cy
    if motion in ("still", "tilt", "rotate3d"):
        return "1", cx, cy
    return f"1+{0.15 * k:.4f}*{p}", cx, cy  # zoom_in


def _effect(effect: str, k: float = 1.0) -> tuple[str, str, str]:
    """Términos (zoom, x, y) que se suman a la cámara."""
    f = FPS
    if effect == "breathe":
        return f"{0.022 * k:.4f}*sin(2*PI*on/{f * 3})", "0", "0"
    if effect == "float":
        return "0", "0", f"ih*{0.014 * k:.4f}*sin(2*PI*on/{f * 3.5})"
    if effect == "sway":
        return "0", f"iw*{0.010 * k:.4f}*sin(2*PI*on/{f * 4})", "0"
    if effect == "shake":
        a = 0.004 * k
        return ("0", f"iw*{a:.4f}*(sin(2*PI*on/{f}*5.3)+0.6*sin(2*PI*on/{f}*9.1))",
                f"ih*{a:.4f}*(sin(2*PI*on/{f}*6.7)+0.6*sin(2*PI*on/{f}*10.3))")
    return "0", "0", "0"


def _zoompan(motion: str, effect: str, frames: int, w: int, h: int, k: float = 1.0) -> str:
    n = max(frames, 2)
    z0, x0, y0 = _camera(motion, n, k)
    ze, xe, ye = _effect(effect, k)
    bump = round(0.07 * min(k, 1.5), 3) if effect != "none" else 0     # margen para que el efecto no muestre bordes
    return f"zoompan=z='({z0})+{bump}+({ze})':x='({x0})+({xe})':y='({y0})+({ye})':d={n}:s={w}x{h}:fps={FPS}"


def _cover(theta: float, w: int, h: int) -> float:
    """Escala necesaria para que un cuadro girado theta radianes cubra el encuadre sin esquinas negras."""
    r = max(w / h, h / w)
    return math.cos(theta) + r * math.sin(theta) + 0.01


def _rot_chain(motion: str, effect: str, k: float, dur: float, w: int, h: int) -> tuple[float, str]:
    """Giros que zoompan no puede hacer. Devuelve (escala del zoompan, filtros a aplicar después)."""
    parts, theta = [], 0.0
    if motion == "tilt":
        theta = 0.06 * k
        parts.append(f"rotate=a='{theta:.4f}*sin(2*PI*t/5)':c=black")
    elif motion == "vortex":
        theta = 0.18 * k
        parts.append(f"rotate=a='{theta:.4f}*t/{max(dur, 0.1):.3f}':c=black")
    elif effect == "sway":
        theta = 0.02 * k
        parts.append(f"rotate=a='{theta:.4f}*sin(2*PI*t/4)':c=black")
    if motion == "rotate3d":    # giro en Y simulado: un lado se acerca y el otro se aleja
        d = h * 0.07 * k
        s = f"sin(2*PI*on/{FPS * 6})"
        parts.append(f"perspective=x0=0:y0='{d:.1f}*(1+{s})/2':x1=W:y1='{d:.1f}*(1-{s})/2':"
                     f"x2=0:y2='H-{d:.1f}*(1+{s})/2':x3=W:y3='H-{d:.1f}*(1-{s})/2':eval=frame")
    if theta <= 0 or not parts:
        return 1.0, ",".join(parts)
    S = _cover(theta, w, h)
    return S, ",".join(parts) + f",crop={w}:{h}"


# ------------------------------------------------------------------ subtítulos (ASS quemados con libass)
def _ass_time(t: float) -> str:
    t = max(t, 0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def chunk_caption(text: str, max_chars: int) -> list[str]:
    """Parte el texto en frases cortas para subtítulos (por puntuación y luego por palabras)."""
    import re
    out: list[str] = []
    for part in re.split(r"(?<=[.!?¡¿;:,])\s+", " ".join(text.split())):
        words, cur = part.split(), ""
        for wd in words:
            if cur and len(cur) + 1 + len(wd) > max_chars:
                out.append(cur)
                cur = wd
            else:
                cur = f"{cur} {wd}".strip()
        if cur:
            out.append(cur)
    # une trozos muy cortos con el siguiente
    merged: list[str] = []
    for c in out:
        if merged and len(merged[-1]) < max_chars * 0.35 and len(merged[-1]) + 1 + len(c) <= max_chars:
            merged[-1] += " " + c
        else:
            merged.append(c)
    return merged


FONTS = ["Arial", "Segoe UI", "Verdana", "Trebuchet MS", "Georgia", "Impact", "Comic Sans MS", "Courier New"]
LAYER_ANIMS_IN = ["none", "fade", "slide_up", "slide_down", "slide_left", "slide_right", "zoom", "pop", "typewriter"]
LAYER_ANIMS_OUT = ["none", "fade", "zoom"]
ANIM_MS = 400


def _ass_color(hexs: str, default: str = "#ffffff") -> str:
    """'#rrggbb' → '&HBBGGRR&' (colores ASS van en BGR)."""
    s = (hexs or default).lstrip("#")
    if len(s) != 6 or any(c not in "0123456789abcdefABCDEF" for c in s):
        s = default.lstrip("#")
    return f"&H{s[4:6]}{s[2:4]}{s[0:2]}&".upper()


def _ass_text(s: str) -> str:
    return s.replace("{", "(").replace("}", ")").replace("\\", "/").replace("\r", "").replace("\n", "\\N")


def layer_span(L: dict, dur: float) -> tuple[float, float]:
    s = max(0.0, min(float(L.get("start") or 0), dur))
    e = float(L.get("end") or 0)
    e = dur if e <= 0 or e > dur else e
    return s, e


def _text_layer_events(L: dict, w: int, h: int, dur: float) -> list[str]:
    s, e = layer_span(L, dur)
    text = str(L.get("text") or "").strip()
    if not text or e - s < 0.1:
        return []
    D = int((e - s) * 1000)
    fs = max(round(float(L.get("size", 0.08)) * min(w, h)), 8)
    px, py = round(float(L.get("x", 0.5)) * w), round(float(L.get("y", 0.5)) * h)
    font = L.get("font") if L.get("font") in FONTS else "Arial"
    op = max(0.0, min(float(L.get("opacity", 1)), 1.0))
    a_main = f"&H{int((1 - op) * 255):02X}&"
    look = L.get("look", "outline")
    style = "LB" if look == "box" else "L"
    tags = f"\\an5\\fn{font}\\fs{fs}\\c{_ass_color(L.get('color'))}\\b{1 if L.get('bold') else 0}\\alpha{a_main}"
    if look == "box":
        bc = _ass_color(L.get("box_color"), "#000000")
        tags += f"\\3c{bc}\\4c{bc}\\bord{max(fs // 5, 2)}\\shad0"
    elif look == "outline":
        tags += f"\\3c{_ass_color(L.get('box_color'), '#000000')}\\bord{max(fs // 14, 1)}\\shad{max(fs // 24, 1)}"
    else:
        tags += "\\bord0\\shad0"
    ain, aout = L.get("anim_in", "fade"), L.get("anim_out", "fade")
    T = min(ANIM_MS, D // 2)
    dx, dy = round(0.15 * w), round(0.08 * h)
    starts = {"slide_up": (px, py + dy), "slide_down": (px, py - dy), "slide_left": (px + dx, py), "slide_right": (px - dx, py)}
    if ain in starts:
        x0, y0 = starts[ain]
        tags += f"\\move({x0},{y0},{px},{py},0,{T})"
    else:
        tags += f"\\pos({px},{py})"
    fin = T if ain == "fade" else (T // 2 if ain in starts else 0)
    fout = min(350, D // 2) if aout == "fade" else 0
    if fin or fout:
        tags += f"\\fad({fin},{fout})"
    if ain == "zoom":
        tags += f"\\fscx0\\fscy0\\t(0,{T},\\fscx100\\fscy100)"
    elif ain == "pop":
        tags += f"\\fscx0\\fscy0\\t(0,{int(T * 0.6)},\\fscx118\\fscy118)\\t({int(T * 0.6)},{T},\\fscx100\\fscy100)"
    if aout == "zoom":
        tags += f"\\t({max(D - 300, 0)},{D},\\fscx0\\fscy0)"
    if ain != "typewriter":
        return [f"Dialogue: 5,{_ass_time(s)},{_ass_time(e)},{style},,0,0,0,,{{{tags}}}{_ass_text(text)}"]
    # máquina de escribir: el texto completo ocupa su sitio y los caracteres pendientes van transparentes
    n = len(text)
    tw = min(0.05 * n, 0.6 * (e - s))
    steps = min(n, 60)
    out = []
    for k in range(1, steps + 1):
        cut = round(n * k / steps)
        t0 = s + tw * (k - 1) / steps
        t1 = s + tw * k / steps if k < steps else e
        body = _ass_text(text[:cut]) + (f"{{\\alpha&HFF&}}{_ass_text(text[cut:])}" if cut < n else "")
        tg = tags if k == steps else tags.replace(f"\\fad(0,{fout})", "")
        out.append(f"Dialogue: 5,{_ass_time(t0)},{_ass_time(t1)},{style},,0,0,0,,{{{tg}}}{body}")
    return out


def _sub_events(subs: dict, w: int, h: int, dur: float) -> list[str]:
    st = subs.get("style", {})
    start, end = subs.get("start", 0), min(subs.get("end", dur), dur - 0.05)
    max_chars = 30 if w < h else 42
    chunks = chunk_caption(subs["text"], max_chars * 2 if w >= h else max_chars + 10)
    total = sum(len(c) for c in chunks) or 1
    lines, t = [], start
    for c in chunks:
        d = (end - start) * len(c) / total
        lines.append(f"Dialogue: 0,{_ass_time(t)},{_ass_time(t + d)},Default,,0,0,0,,{_ass_text(c)}")
        t += d
    return lines


def write_ass(path: Path, w: int, h: int, dur: float, subs: dict | None = None, layers: list | None = None) -> bool:
    """Subtítulos (subs = {text,start,end,style{position,size,look}}) + capas de texto. Devuelve False si no hay nada."""
    events: list[str] = []
    if subs and subs.get("text", "").strip():
        events += _sub_events(subs, w, h, dur)
    for L in layers or []:
        if L.get("type") == "text":
            events += _text_layer_events(L, w, h, dur)
    if not events:
        return False
    style = (subs or {}).get("style", {})
    fs = round(min(w, h) * {"s": 0.050, "m": 0.062, "l": 0.078}.get(style.get("size", "m"), 0.062))
    align = {"top": 8, "middle": 5}.get(style.get("position", "bottom"), 2)
    box = style.get("look") == "box"
    border, outline, shadow = (3, max(fs // 6, 2), 0) if box else (1, max(fs // 12, 2), 1)
    fmt = ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
           "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
           "MarginR, MarginV, Encoding\n")
    path.write_text(
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {w}\nPlayResY: {h}\n\n[V4+ Styles]\n" + fmt +
        f"Style: Default,Arial,{fs},&H00FFFFFF,&H00FFFFFF,{'&H60000000' if box else '&H00000000'},"
        f"{'&H60000000' if box else '&H80000000'},1,0,0,0,100,100,0,0,"
        f"{border},{outline},{shadow},{align},{int(w * 0.06)},{int(w * 0.06)},{int(h * 0.07)},1\n"
        "Style: L,Arial,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,1,5,0,0,0,1\n"
        "Style: LB,Arial,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,3,6,0,5,0,0,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events) + "\n", encoding="utf-8")
    return True


def image_layer_filters(layers: list, w: int, h: int, dur: float, first_idx: int, src_label: str):
    """Capas de imagen con overlay. Devuelve (args de entrada, filtros, etiqueta final, nº de entradas)."""
    args: list[str] = []
    parts: list[str] = []
    label, k = src_label, 0
    for L in layers or []:
        if L.get("type") != "image" or not L.get("src") or not Path(L["src"]).exists():
            continue
        s, e = layer_span(L, dur)
        if e - s < 0.1:
            continue
        i = first_idx + k
        lw = max(int(float(L.get("size", 0.3)) * w) // 2 * 2, 2)
        op = max(0.0, min(float(L.get("opacity", 1)), 1.0))
        args += ["-loop", "1", "-framerate", str(FPS), "-i", str(L["src"])]
        f = f"[{i}:v]scale={lw}:-2,format=rgba"
        if op < 0.99:
            f += f",colorchannelmixer=aa={op:.2f}"
        ain, aout = L.get("anim_in", "fade"), L.get("anim_out", "fade")
        T = min(ANIM_MS / 1000, (e - s) / 2)
        if ain in ("fade", "zoom", "pop", "typewriter", "slide_up", "slide_down", "slide_left", "slide_right"):
            f += f",fade=t=in:st={s:.3f}:d={T if ain in ('fade', 'zoom', 'pop', 'typewriter') else T / 2:.3f}:alpha=1"
        if aout in ("fade", "zoom"):
            f += f",fade=t=out:st={max(e - 0.35, s):.3f}:d=0.35:alpha=1"
        parts.append(f + f"[li{k}]")
        X = f"{float(L.get('x', 0.5)) * w:.1f}-overlay_w/2"
        Y = f"{float(L.get('y', 0.5)) * h:.1f}-overlay_h/2"
        prog = f"max(0,1-(t-{s:.3f})/{T:.3f})"
        if ain == "slide_left":
            X += f"+{0.15 * w:.0f}*{prog}"
        elif ain == "slide_right":
            X += f"-{0.15 * w:.0f}*{prog}"
        elif ain == "slide_up":
            Y += f"+{0.08 * h:.0f}*{prog}"
        elif ain == "slide_down":
            Y += f"-{0.08 * h:.0f}*{prog}"
        if L.get("float"):
            Y += f"+{0.012 * h:.1f}*sin(2*PI*t/2.5)"
        parts.append(f"[{label}][li{k}]overlay=x='{X}':y='{Y}':enable='between(t,{s:.3f},{e:.3f})':format=auto[ov{k}]")
        label = f"ov{k}"
        k += 1
    return args, parts, label, k


# ------------------------------------------------------------------ utilidades raw
def _raw(args: list[str], w: int, h: int, ch: int) -> np.ndarray:
    r = subprocess.run(args, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError(r.stderr.decode(errors="replace")[-800:])
    return np.frombuffer(r.stdout, np.uint8).reshape(h, w, ch)


def _load(path: Path, w: int, h: int, gray: bool = False, extra: str = "") -> np.ndarray:
    vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}{extra}"
    return _raw(["ffmpeg", "-v", "error", "-i", str(path), "-vf", vf, "-frames:v", "1", "-f", "rawvideo",
                 "-pix_fmt", "gray" if gray else "rgb24", "-"], w, h, 1 if gray else 3)


def _encode(frames, w: int, h: int, out: Path, crf: int = 16) -> None:  # intermedio casi sin pérdida
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
                          "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for fr in frames:
            p.stdin.write(np.ascontiguousarray(fr).tobytes())  # type: ignore[union-attr]
    finally:
        p.stdin.close()  # type: ignore[union-attr]
    err = p.stderr.read().decode(errors="replace")  # type: ignore[union-attr]
    if p.wait() != 0:
        raise RuntimeError(err[-800:])


# ------------------------------------------------------------------ partículas
def _sprite(r: float, ring: bool = False) -> np.ndarray:
    n = int(r * 2 + 3)
    y, x = np.mgrid[:n, :n] - (n - 1) / 2
    d = np.sqrt(x * x + y * y)
    if ring:
        a = np.clip(1 - np.abs(d - r * 0.85) / max(r * 0.18, 1.0), 0, 1) * 0.9 + (d < r) * 0.07
    else:
        a = np.clip(1 - d / r, 0, 1) ** 1.5
    return a.astype(np.float32)


def _stamp(frame: np.ndarray, spr: np.ndarray, x: float, y: float, color, alpha: float = 1.0) -> None:
    n = spr.shape[0]
    h, w = frame.shape[:2]
    x0, y0 = int(x - n / 2), int(y - n / 2)
    dx0, dy0, dx1, dy1 = max(x0, 0), max(y0, 0), min(x0 + n, w), min(y0 + n, h)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    sub = spr[dy0 - y0:dy1 - y0, dx0 - x0:dx1 - x0]
    frame[dy0:dy1, dx0:dx1] += sub[..., None] * (np.asarray(color, np.float32) * alpha)


def particle_frames(kind: str, w: int, h: int, n_frames: int, seed: int = 1):
    """Genera fotogramas RGB uint8 sobre negro (se mezclan con 'screen')."""
    rng = np.random.default_rng(seed)
    s = min(w, h) / 720
    cache: dict = {}

    def spr(r: float, ring: bool = False) -> np.ndarray:
        k = (int(r * 2), ring)
        if k not in cache:
            cache[k] = _sprite(max(r, 1.2), ring)
        return cache[k]

    N = {"snow": 90, "rain": 160, "stars": 60, "bubbles": 25, "fireflies": 30}[kind]
    x0 = rng.uniform(0, w, N)
    y0 = rng.uniform(0, h * (0.75 if kind == "stars" else 1.0), N)
    ph = rng.uniform(0, 6.28, (3, N))
    r = {"snow": rng.uniform(2, 5, N), "stars": rng.uniform(2, 4.5, N), "bubbles": rng.uniform(8, 30, N),
         "fireflies": rng.uniform(6, 11, N), "rain": np.full(N, 1.3)}[kind] * s
    vy = {"snow": rng.uniform(40, 110, N), "rain": rng.uniform(700, 1000, N),
          "bubbles": -rng.uniform(30, 90, N)}.get(kind, np.zeros(N)) * s
    for i in range(n_frames):
        t = i / FPS
        fr = np.zeros((h, w, 3), np.float32)
        for k in range(N):
            if kind == "snow":
                _stamp(fr, spr(r[k]), (x0[k] + 25 * s * np.sin(t * 0.8 + ph[0, k])) % w, (y0[k] + vy[k] * t) % h, (1, 1, 1), 0.9)
            elif kind == "rain":
                x, y = (x0[k] - 120 * s * t) % w, (y0[k] + vy[k] * t) % h
                for j in range(0, int(22 * s), 2):
                    _stamp(fr, spr(r[k]), x + 0.17 * j, y - j, (0.7, 0.8, 1.0), 0.55 * (1 - j / (22 * s)))
            elif kind == "stars":
                a = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(t * (1.5 + ph[1, k] / 3) + ph[0, k]))
                _stamp(fr, spr(r[k]), x0[k], y0[k], (1, 1, 0.8), a)
            elif kind == "bubbles":
                _stamp(fr, spr(r[k], True), x0[k] + 20 * s * np.sin(t * 1.2 + ph[0, k]), (y0[k] + vy[k] * t) % h,
                       (0.7, 0.9, 1.0), 0.8)
            else:  # fireflies
                x = x0[k] + 60 * s * np.sin(t * 0.5 + ph[0, k]) + 30 * s * np.sin(t * 1.3 + ph[1, k])
                y = y0[k] + 40 * s * np.sin(t * 0.6 + ph[1, k]) + 25 * s * np.sin(t * 1.1 + ph[2, k])
                _stamp(fr, spr(r[k]), x, y, (1, 0.95, 0.4), 0.2 + 0.8 * (0.5 + 0.5 * np.sin(t * 1.5 + ph[2, k])))
        yield np.clip(fr * 255, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ paralaje 2.5D
def parallax_frames(image: Path, depth: Path, w: int, h: int, n_frames: int, vertical: bool):
    """Desplaza cada píxel según su profundidad (cerca se mueve más) con una órbita suave de cámara."""
    z = 1.10
    W, H = int(w * z) // 2 * 2, int(h * z) // 2 * 2
    img = _load(image, W, H)
    d = _load(depth, W, H, gray=True, extra=",gblur=sigma=3")[..., 0].astype(np.float32)
    d = (d - d.min()) / max(float(d.max() - d.min()), 1.0)
    k = (d - 0.35)                                   # plano de referencia ≈ fondo lejano
    amp = (0.030 * (h if vertical else w))           # píxeles de desplazamiento máximo (cerca)
    X, Y = np.meshgrid(np.arange(W), np.arange(H))
    ox, oy = (W - w) // 2, (H - h) // 2
    for i in range(n_frames):
        off = amp * np.sin(2 * np.pi * (i / FPS) / 5.0) * k
        if vertical:
            fr = img[np.clip((Y + off).astype(np.int32), 0, H - 1), X]
        else:
            fr = img[Y, np.clip((X + off).astype(np.int32), 0, W - 1)]
        yield fr[oy:oy + h, ox:ox + w]


def layers_clip_frames(image: Path, depth: Path, w: int, h: int, n_frames: int, style: str):
    from . import layers
    img = _load(image, w, h)
    d = _load(depth, w, h, gray=True, extra=",gblur=sigma=2")[..., 0].astype(np.float32)
    d = (d - d.min()) / max(float(d.max() - d.min()), 1.0)
    return layers.layer_frames(img, d, n_frames, style)


# ------------------------------------------------------------------ clip
def render_clip(image: Path, voice: Path | None, dur: float, motion: str, aspect: str, out: Path,
                effect: str = "none", particles: str = "none", depth: Path | None = None,
                video: Path | None = None, fade_in: bool = True, fade_out: bool = True, voice_delay: float = 0,
                intensity: float = 1.0, voice_gain: float = 1.0, subs: dict | None = None,
                layers: list | None = None) -> None:
    """video: clip propio que reemplaza la imagen animada (se recorta/repite a la duración).
    subs: {text, start, end, style} subtítulos quemados en el clip.
    layers: capas de texto/imagen [{type, text|src, x, y, size, start, end, anim_in, anim_out, ...}]."""
    w, h = SIZES.get(aspect, SIZES["16:9"])
    k = max(0.0, min(float(intensity), 2.0))
    out = Path(out).resolve()   # ffmpeg corre con cwd = carpeta del clip (subtítulos)
    image, voice, video, depth = (Path(x).resolve() if x else None for x in (image, voice, video, depth))
    frames = round(dur * FPS)
    tmp: list[Path] = []
    args = ["ffmpeg", "-y", "-nostdin"]
    if video and video.exists():
        args += ["-stream_loop", "-1", "-i", str(video)]
        chain = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={FPS}[m]")
    elif motion.startswith(("parallax", "layers")):
        if not depth or not depth.exists():
            raise RuntimeError("Falta el mapa de profundidad para esta animación")
        base = out.with_name("base.mp4")
        gen = (layers_clip_frames(image, depth, w, h, frames, motion.split("_")[1]) if motion.startswith("layers")
               else parallax_frames(image, depth, w, h, frames, motion == "parallax_v"))
        _encode(gen, w, h, base)
        tmp.append(base)
        args += ["-i", str(base)]
        chain = "[0:v]null[m]"
    else:
        args += ["-loop", "1", "-framerate", str(FPS), "-i", str(image)]
        S, post = _rot_chain(motion, effect, k, dur, w, h)
        zw, zh = int(w * S) // 2 * 2, int(h * S) // 2 * 2   # cuadro más grande si luego se gira y recorta
        chain = (f"[0:v]scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},"
                 f"{_zoompan(motion, effect, frames, zw, zh, k)}")
        if post:
            chain += "," + post
        chain += "[m]"
    idx = 1
    if particles != "none":
        pv = out.with_name("particles.mp4")
        _encode(particle_frames(particles, w, h, frames, seed=7), w, h, pv, crf=14)
        tmp.append(pv)
        args += ["-i", str(pv)]
        chain += f";[m]format=gbrp[m1];[{idx}:v]format=gbrp[pp];[m1][pp]blend=all_mode=screen:shortest=1[m2]"
        idx += 1
    else:
        chain += ";[m]null[m2]"
    l_args, l_parts, last, n_img = image_layer_filters(layers or [], w, h, dur, idx, "m2")
    if n_img:
        args += l_args
        chain += ";" + ";".join(l_parts)
        idx += n_img
    fades = ([f"fade=t=in:st=0:d={FADE}"] if fade_in else []) + \
            ([f"fade=t=out:st={max(dur - FADE, 0):.3f}:d={FADE}"] if fade_out else [])
    ass = out.with_name("subs.ass")
    if write_ass(ass, w, h, dur, subs, layers):
        tmp.append(ass)
        fades = ["subtitles=subs.ass"] + fades     # ruta relativa: ffmpeg corre con cwd = carpeta del clip
    chain += f";[{last}]{','.join(fades + ['format=yuv420p'])}[v]"
    if voice and voice.exists():
        args += ["-i", str(voice)]
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono"]
    delay = f"adelay={int(voice_delay * 1000)}:all=1," if voice_delay > 0 else ""
    gain = f"volume={voice_gain:.2f}," if abs(voice_gain - 1) > 0.01 else ""
    # apad rellena de silencio; -t limita la duración total de la escena
    args += ["-t", f"{dur:.3f}", "-filter_complex", chain + f";[{idx}:a]{gain}{delay}apad,aresample=44100[a]",
             "-map", "[v]", "-map", "[a]", "-ac", "2", "-r", str(FPS), "-c:v", "libx264", "-preset", X264[0],
             "-crf", str(X264[1]), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out)]
    try:
        run(args, cwd=out.parent)
    finally:
        for t in tmp:
            t.unlink(missing_ok=True)


def concat(clips: list[Path], out: Path) -> None:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    try:
        run(["ffmpeg", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", str(lst),
             "-c", "copy", "-movflags", "+faststart", str(out)])
    finally:
        lst.unlink(missing_ok=True)


def probe_dur(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def assemble(clips: list[Path], transitions: list[str | None], out: Path, tsec: float = 0.5) -> None:
    """Une clips con transiciones xfade (transitions[i] = transición entre clip i e i+1; None = corte)."""
    if len(clips) == 1 or not any(transitions):
        concat(clips, out)
        return
    durs = [probe_dur(c) for c in clips]
    args = ["ffmpeg", "-y", "-nostdin"]
    for c in clips:
        args += ["-i", str(c)]
    vf, af = [], []
    vprev, aprev, length = "[0:v]", "[0:a]", durs[0]
    for i in range(1, len(clips)):
        tr = transitions[i - 1]
        d = min(tsec, durs[i - 1] / 2, durs[i] / 2) if tr else 1 / FPS
        off = max(length - d, 0)
        vf.append(f"{vprev}[{i}:v]xfade=transition={tr or 'fade'}:duration={d:.3f}:offset={off:.3f}[v{i}]")
        af.append(f"{aprev}[{i}:a]acrossfade=d={d:.3f}:c1=tri:c2=tri[a{i}]")
        vprev, aprev, length = f"[v{i}]", f"[a{i}]", length + durs[i] - d
    n = len(clips) - 1
    args += ["-filter_complex", ";".join(vf + af), "-map", f"[v{n}]", "-map", f"[a{n}]", "-r", str(FPS),
             "-c:v", "libx264", "-preset", X264[0], "-crf", str(X264[1]), "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    run(args)


def add_music(video: Path, music: Path, out: Path, volume: float = 0.25, duck: bool = True) -> None:
    """Mezcla música de fondo en bucle; baja sola cuando hay voz (sidechain) y se desvanece al final."""
    total = probe_dur(video)
    fo = max(total - 2.0, 0)
    mus = f"[1:a]volume={volume:.2f},afade=t=out:st={fo:.2f}:d=2,aresample=44100[m]"
    if duck:
        mix = (f"[0:a]asplit=2[v1][v2];{mus};[m][v1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[md];"
               f"[v2][md]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        mix = f"{mus};[0:a][m]amix=inputs=2:duration=first:normalize=0[a]"
    run(["ffmpeg", "-y", "-nostdin", "-i", str(video), "-stream_loop", "-1", "-i", str(music), "-filter_complex", mix,
         "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}",
         "-movflags", "+faststart", str(out)])
