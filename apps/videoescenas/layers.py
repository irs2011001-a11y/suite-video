"""Animación por capas: separa al personaje (sujeto central) del fondo con el mapa de profundidad,
rellena el fondo tras el personaje y anima cada capa por separado (solo numpy)."""
from __future__ import annotations

from collections import deque

import numpy as np

FPS = 30


def _box_blur(a: np.ndarray, r: int) -> np.ndarray:
    k = 2 * r + 1

    def one(x: np.ndarray, axis: int) -> np.ndarray:
        pad = [(0, 0)] * x.ndim
        pad[axis] = (r + 1, r)
        c = np.cumsum(np.pad(x, pad, mode="edge"), axis=axis, dtype=np.float64)
        n = x.shape[axis]
        hi = np.take(c, np.arange(k, n + k), axis=axis)
        lo = np.take(c, np.arange(0, n), axis=axis)
        return ((hi - lo) / k).astype(np.float32)

    return one(one(a.astype(np.float32), 0), 1)


def _otsu(v: np.ndarray) -> float:
    hist, edges = np.histogram(v, bins=64, range=(0, 1))
    p = hist / max(hist.sum(), 1)
    w = np.cumsum(p)
    m = np.cumsum(p * (edges[:-1] + edges[1:]) / 2)
    mt = m[-1]
    s = (mt * w - m) ** 2 / np.maximum(w * (1 - w), 1e-9)
    return float(edges[int(np.argmax(s)) + 1])


def subject_alpha(d: np.ndarray, f: int = 8) -> np.ndarray:
    """Máscara suave (0..1) del sujeto: componente conexa de lo 'cercano' más próxima al centro."""
    h, w = d.shape
    hh, ww = h // f, w // f
    ds = d[:hh * f, :ww * f].reshape(hh, f, ww, f).mean((1, 3))
    ds = _box_blur(ds, 1)
    b = ds > _otsu(ds)
    yy, xx = np.mgrid[:hh, :ww]
    centre = np.exp(-(((xx - ww / 2) / (0.30 * ww)) ** 2 + ((yy - hh * 0.55) / (0.40 * hh)) ** 2))
    score = np.where(b, ds * centre, -1.0)
    sy, sx = np.unravel_index(int(np.argmax(score)), score.shape)
    comp = np.zeros_like(b)
    if b[sy, sx]:
        q = deque([(sy, sx)])
        comp[sy, sx] = True
        while q:
            y, x = q.popleft()
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= ny < hh and 0 <= nx < ww and b[ny, nx] and not comp[ny, nx]:
                    comp[ny, nx] = True
                    q.append((ny, nx))
    full = np.kron(comp.astype(np.float32), np.ones((f, f), np.float32))
    out = np.zeros((h, w), np.float32)
    out[:full.shape[0], :full.shape[1]] = full
    return np.clip(_box_blur(out, f // 2) * 1.8 - 0.1, 0, 1)


def inpaint(img: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Relleno push-pull: estima el fondo bajo la zona no válida a partir de los píxeles válidos."""
    a = [img.astype(np.float32) * valid[..., None]]
    wt = [valid.astype(np.float32)]
    while min(a[-1].shape[:2]) > 8:
        A, Wt = a[-1], wt[-1]
        h2, w2 = (A.shape[0] + 1) // 2, (A.shape[1] + 1) // 2
        A = np.pad(A, ((0, h2 * 2 - A.shape[0]), (0, w2 * 2 - A.shape[1]), (0, 0)))
        Wt = np.pad(Wt, ((0, h2 * 2 - Wt.shape[0]), (0, w2 * 2 - Wt.shape[1])))
        a.append(A.reshape(h2, 2, w2, 2, 3).sum((1, 3)))
        wt.append(Wt.reshape(h2, 2, w2, 2).sum((1, 3)))
    est = a[-1] / np.maximum(wt[-1], 1e-6)[..., None]
    for lv in range(len(a) - 2, -1, -1):
        h, w = a[lv].shape[:2]
        up = np.repeat(np.repeat(est, 2, 0), 2, 1)[:h, :w]
        est = np.where(wt[lv][..., None] > 0, a[lv] / np.maximum(wt[lv], 1e-6)[..., None], up)
    return est


def layer_frames(img: np.ndarray, depth: np.ndarray, n_frames: int, style: str):
    """img: HxWx3 uint8, depth: HxW float 0..1 (ya en el tamaño de salida). style: hop | idle."""
    H, W = depth.shape
    alpha = subject_alpha(depth)
    imgf = img.astype(np.float32)
    ys, xs = np.nonzero(alpha > 0.05)
    if len(ys) < 50:
        raise RuntimeError("No se detectó un personaje claro en la imagen para animar por capas")
    # fondo: se quita el sujeto (con margen) y se rellena
    hole = _box_blur(alpha, 10) > 0.02
    filled = _box_blur(inpaint(imgf, ~hole), 4)
    bg = np.where(hole[..., None], filled, imgf)
    # caja del sujeto con margen para el movimiento
    mx, my = int(0.12 * W), int(0.15 * H)
    x0, x1 = max(xs.min() - mx, 0), min(xs.max() + mx, W)
    y0, y1 = max(ys.min() - my, 0), min(ys.max() + my, H)
    px, py = float((xs.min() + xs.max()) / 2), float(ys.max())      # pivote: pies
    Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    GY, GX = np.mgrid[:H, :W]
    far = (1 - _box_blur(depth, 6)).astype(np.float32)               # el fondo lejano ondula más
    amp = 0.0035 * W
    for i in range(n_frames):
        t = i / FPS
        if style == "hop":
            s = np.sin(np.pi * 1.6 * t)
            dy, ang, sy = -0.028 * H * abs(s), 0.045 * np.sin(np.pi * 1.6 * t + 0.6), 1 + 0.025 * np.cos(2 * np.pi * 1.6 * t)
        else:  # idle: respiración y leve balanceo
            dy, ang, sy = 0.0, 0.025 * np.sin(2 * np.pi * t / 3.6), 1 + 0.014 * np.sin(2 * np.pi * t / 2.8)
        # fondo con ondulación suave (viento)
        row = np.sin(2 * np.pi * (np.arange(H) / (0.22 * H)) + 2 * np.pi * 0.45 * t)[:, None]
        off = (row * far * amp).astype(np.int32)
        frame = bg[GY, np.clip(GX + off, 0, W - 1)]
        # personaje: escala vertical + rotación con pivote en los pies + salto
        u, v = X - px, (Y - dy) - py
        v = v / sy
        c, s_ = np.cos(ang), np.sin(ang)
        sx_ = np.clip((px + c * u + s_ * v).astype(np.int32), 0, W - 1)
        sy_ = np.clip((py - s_ * u + c * v).astype(np.int32), 0, H - 1)
        a = alpha[sy_, sx_][..., None]
        frame[y0:y1, x0:x1] = frame[y0:y1, x0:x1] * (1 - a) + imgf[sy_, sx_] * a
        yield np.clip(frame, 0, 255).astype(np.uint8)
