"""Render: cada escena = imagen con zoom/paneo (Ken Burns) + voz, con fundido; luego se concatenan."""
from __future__ import annotations

import subprocess
from pathlib import Path

FPS = 30
SIZES = {"16:9": (1280, 720), "9:16": (720, 1280)}
MOTIONS = ["zoom_in", "zoom_out", "pan_right", "pan_left"]
FADE = 0.3


def _zoompan(motion: str, frames: int, w: int, h: int) -> str:
    n = max(frames, 2)
    cy = "y='ih/2-(ih/zoom/2)'"
    if motion == "zoom_out":
        z, x, y = f"z='1.15-0.15*on/{n}'", "x='iw/2-(iw/zoom/2)'", cy
    elif motion == "pan_right":
        z, x, y = "z='1.12'", f"x='(iw-iw/zoom)*on/{n}'", cy
    elif motion == "pan_left":
        z, x, y = "z='1.12'", f"x='(iw-iw/zoom)*(1-on/{n})'", cy
    else:  # zoom_in
        z, x, y = f"z='1+0.15*on/{n}'", "x='iw/2-(iw/zoom/2)'", cy
    return f"zoompan={z}:{x}:{y}:d={n}:s={w}x{h}:fps={FPS}"


def run(args: list[str]) -> None:
    r = subprocess.run(args, capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-1500:])


def render_clip(image: Path, voice: Path | None, dur: float, motion: str, aspect: str, out: Path) -> None:
    w, h = SIZES.get(aspect, SIZES["16:9"])
    frames = round(dur * FPS)
    vf = (f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},"
          f"{_zoompan(motion, frames, w, h)},"
          f"fade=t=in:st=0:d={FADE},fade=t=out:st={max(dur - FADE, 0):.3f}:d={FADE},format=yuv420p")
    args = ["ffmpeg", "-y", "-nostdin", "-loop", "1", "-framerate", str(FPS), "-i", str(image)]
    if voice and voice.exists():
        args += ["-i", str(voice)]
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono"]
    # apad rellena de silencio; -t limita la duración total de la escena
    args += ["-t", f"{dur:.3f}", "-vf", vf, "-af", "apad,aresample=44100", "-ac", "2",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", str(out)]
    run(args)


def concat(clips: list[Path], out: Path) -> None:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    try:
        run(["ffmpeg", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", str(lst),
             "-c", "copy", "-movflags", "+faststart", str(out)])
    finally:
        lst.unlink(missing_ok=True)
