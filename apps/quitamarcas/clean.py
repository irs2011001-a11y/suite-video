"""Quitar marcas de agua: delogo (FFmpeg), relleno inteligente (OpenCV inpaint) y desenfoque.

Una zona = rectángulo en píxeles del video original + rango de tiempo opcional:
    {"x": int, "y": int, "w": int, "h": int, "start": float, "end": float | None}
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
METHODS = ("delogo", "inpaint", "blur")
Progress = Callable[[float], None]


# ---------------------------------------------------------------- utilidades

def probe(path: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,width,height,r_frame_rate:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    num, den = (v.get("r_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den or 1) or 30.0
    return {"width": v["width"], "height": v["height"], "fps": round(fps, 3),
            "duration": float(d["format"]["duration"]),
            "audio": any(s["codec_type"] == "audio" for s in d["streams"])}


def _input(d: Path) -> Path:
    return next(d.glob("input.*"))


def _run(args: list[str]) -> None:
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


def norm_zones(zones: list[dict], W: int, H: int) -> list[dict]:
    """Recorta las zonas al cuadro. delogo exige no tocar los bordes (margen de 1 px)."""
    out = []
    for z in zones:
        x = int(max(1, min(z["x"], W - 4)))
        y = int(max(1, min(z["y"], H - 4)))
        w = int(max(3, min(z["w"], W - 1 - x)))
        h = int(max(3, min(z["h"], H - 1 - y)))
        end = z.get("end")
        out.append({"x": x, "y": y, "w": w, "h": h, "start": float(z.get("start") or 0),
                    "end": float(end) if end not in (None, "") else None})
    if not out:
        raise ValueError("Marca al menos una zona")
    return out


def _enable(z: dict) -> str:
    if z["start"] <= 0 and z["end"] is None:
        return ""
    end = z["end"] if z["end"] is not None else 1e9
    return f":enable='between(t,{z['start']:.3f},{end:.3f})'"


def _active(z: dict, t: float) -> bool:
    return t >= z["start"] - 1e-6 and (z["end"] is None or t <= z["end"] + 1e-6)


# ------------------------------------------------------- filtros FFmpeg (rápidos)

def ffmpeg_filter(method: str, zones: list[dict]) -> str:
    """filter_complex con salida [v] para delogo / blur."""
    if method == "delogo":
        chain = ",".join(f"delogo=x={z['x']}:y={z['y']}:w={z['w']}:h={z['h']}{_enable(z)}" for z in zones)
        return f"[0:v]{chain},setsar=1[v]"
    parts, last = [], "0:v"
    for i, z in enumerate(zones):
        r = max(2, min(z["w"], z["h"]) // 4)
        parts.append(f"[{last}]split[m{i}][c{i}];"
                     f"[c{i}]crop={z['w']}:{z['h']}:{z['x']}:{z['y']},boxblur={r}:3[b{i}];"
                     f"[m{i}][b{i}]overlay={z['x']}:{z['y']}{_enable(z)}[o{i}]")
        last = f"o{i}"
    return ";".join(parts) + f";[{last}]setsar=1[v]"


def _ffmpeg_render(src: Path, out: Path, filt: str, duration: float, progress: Progress) -> None:
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-i", str(src), "-filter_complex", filt, "-map", "[v]", "-map", "0:a?",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
         "-c:a", "copy", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(out)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    err: list[str] = []
    import threading
    threading.Thread(target=lambda: err.extend(p.stderr), daemon=True).start()
    for line in p.stdout:
        m = re.match(r"out_time_us=(\d+)", line)
        if m and duration > 0:
            progress(min(0.99, int(m.group(1)) / 1e6 / duration))
    if p.wait() != 0:
        raise RuntimeError("".join(err)[-1500:])


# ------------------------------------------------ relleno inteligente (OpenCV)

def _gray_samples(src: Path, info: dict, n: int = 40) -> np.ndarray:
    """n fotogramas en gris repartidos por el video → array (n, H, W)."""
    W, H = info["width"], info["height"]
    fps = max(0.2, n / max(info["duration"], 0.1))
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vf", f"fps={fps:.4f},format=gray",
                        "-frames:v", str(n), "-f", "rawvideo", "-"], capture_output=True, check=True)
    k = len(p.stdout) // (W * H)
    return np.frombuffer(p.stdout[:k * W * H], np.uint8).reshape(k, H, W)


def build_masks(src: Path, info: dict, zones: list[dict], precise: bool) -> list[np.ndarray]:
    """Máscara por zona (tamaño de la zona). precise=True: solo los píxeles de la marca
    (estables y destacados en el tiempo); si no se detecta nada, la zona entera."""
    import cv2
    full = [np.full((z["h"], z["w"]), 255, np.uint8) for z in zones]
    if not precise:
        return full
    g = _gray_samples(src, info)
    if len(g) < 5:
        return full
    masks = []
    for z, fb in zip(zones, full):
        roi = g[:, z["y"]:z["y"] + z["h"], z["x"]:z["x"] + z["w"]].astype(np.int16)
        med = np.median(roi, axis=0)
        std = roi.std(axis=0)
        # fondo estimado: mediana de la zona agrandada (desenfoque grande de la mediana)
        bg = cv2.blur(med.astype(np.float32), (max(3, z["w"] // 3) | 1, max(3, z["h"] // 3) | 1))
        diff = np.abs(med - bg)
        m = ((diff > 18) & (std < 22)).astype(np.uint8) * 255
        m = cv2.dilate(m, np.ones((5, 5), np.uint8), iterations=1)
        masks.append(m if m.mean() > 1.5 else fb)
    return masks


def _inpaint_frame(frame: np.ndarray, t: float, zones: list[dict], masks: list[np.ndarray]) -> np.ndarray:
    import cv2
    H, W = frame.shape[:2]
    for z, m in zip(zones, masks):
        if not _active(z, t):
            continue
        pad = max(8, min(z["w"], z["h"]) // 3)
        x0, y0 = max(0, z["x"] - pad), max(0, z["y"] - pad)
        x1, y1 = min(W, z["x"] + z["w"] + pad), min(H, z["y"] + z["h"] + pad)
        roi = frame[y0:y1, x0:x1]
        mk = np.zeros(roi.shape[:2], np.uint8)
        mk[z["y"] - y0:z["y"] - y0 + z["h"], z["x"] - x0:z["x"] - x0 + z["w"]] = m
        frame[y0:y1, x0:x1] = cv2.inpaint(roi, mk, 5, cv2.INPAINT_TELEA)
    return frame


def _inpaint_render(src: Path, out: Path, info: dict, zones: list[dict], masks: list[np.ndarray],
                    progress: Progress) -> None:
    W, H, fps = info["width"], info["height"], info["fps"]
    total = max(1, int(info["duration"] * fps))
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(src), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    log = out.with_suffix(".log")
    with open(log, "wb") as lf:
        enc = subprocess.Popen(
            ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
             "-i", str(src), "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(out)],
            stdin=subprocess.PIPE, stderr=lf)
        size, i = W * H * 3, 0
        try:
            while True:
                buf = dec.stdout.read(size)
                if len(buf) < size:
                    break
                f = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
                enc.stdin.write(_inpaint_frame(f, i / fps, zones, masks).tobytes())
                i += 1
                if i % 10 == 0:
                    progress(min(0.99, i / total))
        finally:
            enc.stdin.close()
            dec.stdout.close()
            dec.wait()
        if enc.wait() != 0:
            raise RuntimeError(log.read_text(errors="replace")[-1500:])


# ----------------------------------------------------------------- API pública

def grab_frame(src: Path, t: float, out: Path) -> Path:
    _run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(src), "-frames:v", "1", str(out)])
    return out


def render_frame(d: Path, info: dict, method: str, zones: list[dict], t: float, precise: bool) -> Path:
    src, out = _input(d), d / "preview.png"
    if method == "inpaint":
        import cv2
        grab_frame(src, t, d / "frame.png")
        img = cv2.imread(str(d / "frame.png"))
        masks = build_masks(src, info, zones, precise)
        cv2.imwrite(str(out), _inpaint_frame(img, t, zones, masks))
        return out
    _run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(src),
          "-filter_complex", ffmpeg_filter(method, [dict(z, start=0, end=None) if _active(z, t) else dict(z, start=-2, end=-1) for z in zones]),
          "-map", "[v]", "-frames:v", "1", str(out)])
    return out


def render_video(d: Path, info: dict, method: str, zones: list[dict], precise: bool, progress: Progress) -> Path:
    src, out = _input(d), d / "output.mp4"
    if method not in METHODS:
        raise ValueError("método inválido")
    if method == "inpaint":
        progress(0.01)
        _inpaint_render(src, out, info, zones, build_masks(src, info, zones, precise), progress)
    else:
        _ffmpeg_render(src, out, ffmpeg_filter(method, zones), info["duration"], progress)
    return out


def detect(d: Path, info: dict, limit: int = 3) -> list[dict]:
    """Sugiere zonas: elementos fijos con bordes (texto/logo) que no se mueven en todo el video.
    Funciona bien si la cámara o la escena se mueven; con fondo estático puede fallar."""
    import cv2
    g = _gray_samples(_input(d), info)
    if len(g) < 5:
        return []
    W, H = info["width"], info["height"]
    med = np.median(g, axis=0).astype(np.uint8)
    std = g.astype(np.float32).std(axis=0)
    edges = cv2.Canny(med, 60, 160) > 0
    cand = (edges & (std < 8)).astype(np.uint8) * 255
    k = max(9, W // 60)
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(cand)
    found = []
    for x, y, w, h, area in stats[1:]:
        if w * h < 0.0008 * W * H or w * h > 0.15 * W * H or area < 40:
            continue
        cx, cy = x + w / 2, y + h / 2
        border = min(cx, W - cx) / W < 0.3 or min(cy, H - cy) / H < 0.3
        found.append((border, int(area), int(x), int(y), int(w), int(h)))
    found.sort(reverse=True)
    pad = max(6, W // 150)
    return [{"x": max(1, x - pad), "y": max(1, y - pad), "w": w + 2 * pad, "h": h + 2 * pad, "start": 0, "end": None}
            for _, _, x, y, w, h in found[:limit]]
