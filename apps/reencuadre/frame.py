"""Reencuadre con FFmpeg: crop (con desplazamiento), pad y blur."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # cwd de ffmpeg → rutas relativas
SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
MODES = ("crop", "pad", "blur")


def probe(path: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    st = d["streams"][0]
    return {"width": st["width"], "height": st["height"], "duration": float(d["format"]["duration"])}


def out_size(ratio: str, w: int, h: int) -> tuple[int, int]:
    if ratio in SIZES:
        return SIZES[ratio]
    return w - w % 2, h - h % 2  # original


def vfilter(ratio: str, mode: str, w: int, h: int, x: float = 0.5, y: float = 0.5) -> str:
    if mode not in MODES:
        raise ValueError("modo inválido")
    W, H = out_size(ratio, w, h)
    x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
    if mode == "crop":
        return (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H}:(iw-ow)*{x:.3f}:(ih-oh)*{y:.3f},setsar=1[v]")
    if mode == "pad":
        return (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[v]")
    return (f"[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:5[bg];"
            f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[v]")


def _run(args: list[str]) -> None:
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def _input(d: Path) -> Path:
    return next(d.glob("input.*"))


def render_video(d: Path, filt: str) -> None:
    _run(["ffmpeg", "-y", "-i", _rel(_input(d)), "-filter_complex", filt,
          "-map", "[v]", "-map", "0:a?",
          "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", _rel(d / "output.mp4")])


def render_frame(d: Path, filt: str, t: float) -> Path:
    out = d / "preview.png"
    _run(["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", _rel(_input(d)), "-filter_complex", filt,
          "-map", "[v]", "-frames:v", "1", _rel(out)])
    return out
