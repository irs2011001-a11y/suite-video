"""Reencuadre (16:9 / 9:16 / 1:1) y quemado de subtítulos con FFmpeg."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}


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


def out_size(aspect: str, src_w: int, src_h: int) -> tuple[int, int]:
    if aspect == "original":
        return src_w - src_w % 2, src_h - src_h % 2
    return SIZES[aspect]


def vfilter(w: int, h: int, mode: str, ass_rel: str) -> str:
    ass = f"ass={ass_rel}:fontsdir=fonts"
    if mode == "crop":
        return f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,{ass}[v]"
    if mode == "pad":
        return (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,{ass}[v]")
    # blur: fondo desenfocado + video completo al centro
    return (f"[0:v]split[a][b];[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
            f"boxblur=30:5[bg];[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,{ass}[v]")


def run(args: list[str]) -> None:
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


def render_video(job_dir: Path, ass_name: str, w: int, h: int, mode: str, out_name: str) -> None:
    rel = job_dir.relative_to(ROOT).as_posix()
    run([
        "ffmpeg", "-y", "-i", f"{rel}/input{_ext(job_dir)}",
        "-filter_complex", vfilter(w, h, mode, f"{rel}/{ass_name}"),
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        f"{rel}/{out_name}",
    ])


def render_frame(job_dir: Path, ass_name: str, w: int, h: int, mode: str, t: float) -> Path:
    rel = job_dir.relative_to(ROOT).as_posix()
    out = job_dir / "preview.png"
    run([
        "ffmpeg", "-y", "-i", f"{rel}/input{_ext(job_dir)}", "-ss", f"{t:.2f}",
        "-filter_complex", vfilter(w, h, mode, f"{rel}/{ass_name}"),
        "-map", "[v]", "-frames:v", "1", f"{rel}/preview.png",
    ])
    return out


def _ext(job_dir: Path) -> str:
    for p in job_dir.glob("input.*"):
        return p.suffix
    raise FileNotFoundError("input")
