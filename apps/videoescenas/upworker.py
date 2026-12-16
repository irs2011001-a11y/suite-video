"""Ampliador ×4 (Real-ESRGAN realesr-general-x4v3, arquitectura SRVGGNetCompact) en CPU.
Se ejecuta con el Python del entorno de IA (torch). Uso: python upworker.py <jobs.json> <modelo.pth>
jobs.json: [{"in": ruta, "out": ruta, "max_w": 2560, "skip_w": 1280}]. Imprime 'DONE <i>' por imagen."""
import json
import sys

import torch
from PIL import Image
from torch import nn
from torch.nn import functional as F


class SRVGGNetCompact(nn.Module):
    def __init__(self, num_feat=64, num_conv=32, upscale=4):
        super().__init__()
        self.upscale = upscale
        body = [nn.Conv2d(3, num_feat, 3, 1, 1), nn.PReLU(num_parameters=num_feat)]
        for _ in range(num_conv):
            body += [nn.Conv2d(num_feat, num_feat, 3, 1, 1), nn.PReLU(num_parameters=num_feat)]
        body += [nn.Conv2d(num_feat, 3 * upscale * upscale, 3, 1, 1)]
        self.body = nn.ModuleList(body)
        self.upsampler = nn.PixelShuffle(upscale)

    def forward(self, x):
        out = x
        for m in self.body:
            out = m(out)
        return self.upsampler(out) + F.interpolate(x, scale_factor=self.upscale, mode="nearest")


TILE, PAD = 256, 10


def upscale(model, img: Image.Image) -> Image.Image:
    x = torch.from_numpy(__import__("numpy").asarray(img, dtype="float32") / 255.0).permute(2, 0, 1)[None]
    _, _, h, w = x.shape
    out = torch.zeros(1, 3, h * 4, w * 4)
    with torch.inference_mode():   # por mosaicos: memoria acotada con imágenes grandes
        for y0 in range(0, h, TILE):
            for x0 in range(0, w, TILE):
                y1, x1 = min(y0 + TILE, h), min(x0 + TILE, w)
                py0, px0, py1, px1 = max(y0 - PAD, 0), max(x0 - PAD, 0), min(y1 + PAD, h), min(x1 + PAD, w)
                o = model(x[:, :, py0:py1, px0:px1])
                out[:, :, y0 * 4:y1 * 4, x0 * 4:x1 * 4] = \
                    o[:, :, (y0 - py0) * 4:(y0 - py0 + y1 - y0) * 4, (x0 - px0) * 4:(x0 - px0 + x1 - x0) * 4]
    arr = (out[0].clamp(0, 1).permute(1, 2, 0).numpy() * 255.0).round().astype("uint8")
    return Image.fromarray(arr)


def main():
    jobs = json.load(open(sys.argv[1], encoding="utf-8"))
    torch.set_num_threads(4)
    sd = torch.load(sys.argv[2], map_location="cpu", weights_only=True)
    sd = sd.get("params_ema") or sd.get("params") or sd
    model = SRVGGNetCompact()
    model.load_state_dict(sd, strict=True)
    model.eval()
    print("LOADED", flush=True)
    for i, j in enumerate(jobs):
        img = Image.open(j["in"])
        if img.width >= int(j.get("skip_w") or 10**9):   # ya es grande: no se toca
            print(f"DONE {i}", flush=True)
            continue
        alpha = img.getchannel("A") if img.mode in ("RGBA", "LA") else None
        big = upscale(model, img.convert("RGB"))
        if alpha is not None:
            big.putalpha(alpha.resize(big.size, Image.LANCZOS))
        mw = int(j.get("max_w") or 0)
        if mw and big.width > mw:
            big = big.resize((mw, round(big.height * mw / big.width)), Image.LANCZOS)
        big.save(j["out"])
        print(f"DONE {i}", flush=True)


if __name__ == "__main__":
    main()
