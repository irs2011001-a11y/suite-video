"""Quemado de subtítulos ASS con FFmpeg (tamaño y proporción originales)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # raíz de Suite-Video (cwd de ffmpeg → rutas relativas)


def probe(path: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    d = json.loads(r.stdout)
    st = d["streams"][0]
    return {"width": st["width"], "height": st["height"], "duration": float(d["format"]["duration"])}


def even(n: int) -> int:
    return n - n % 2


def vfilter(ass_rel: str) -> str:
    # dimensiones pares para libx264; fontsdir compartido de la suite
    return f"[0:v]scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1,ass={ass_rel}:fontsdir=fonts[v]"


def run(args: list[str]) -> None:
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def _input(job_dir: Path) -> Path:
    for p in job_dir.glob("input.*"):
        return p
    raise FileNotFoundError("input")


def render_video(job_dir: Path, ass_name: str, out_name: str, duration: float = 0.0, progress=None) -> None:
    """Renderiza y reporta avance real leyendo `-progress` de FFmpeg (progress(msg, 0..1))."""
    args = [
        "ffmpeg", "-y", "-nostdin", "-progress", "pipe:1", "-nostats", "-i", _rel(_input(job_dir)),
        "-filter_complex", vfilter(_rel(job_dir / ass_name)),
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        _rel(job_dir / out_name),
    ]
    p = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    tail: list[str] = []
    for line in p.stdout:  # type: ignore[union-attr]
        line = line.strip()
        if line.startswith("out_time_us=") and duration > 0 and progress:
            try:
                frac = min(int(line.split("=")[1]) / 1e6 / duration, 1.0)
            except ValueError:
                continue
            progress(f"Renderizando video… {frac * 100:.0f}%", 0.02 + 0.96 * frac)
        elif "=" not in line.split(" ")[0]:
            tail = (tail + [line])[-15:]  # líneas de error de ffmpeg
    if p.wait() != 0:
        raise RuntimeError("\n".join(tail)[-1500:])


def render_frame(job_dir: Path, ass_name: str, t: float) -> Path:
    out = job_dir / "preview.png"
    run([
        "ffmpeg", "-y", "-i", _rel(_input(job_dir)), "-ss", f"{t:.2f}",
        "-filter_complex", vfilter(_rel(job_dir / ass_name)),
        "-map", "[v]", "-frames:v", "1", _rel(out),
    ])
    return out
