"""Cliente del servicio Mi Voz (Cloudflare Worker), que guarda la API key de OpenRouter."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

URL = os.environ.get("MIVOZ_URL", "https://mi-voz.mi-voz.workers.dev").rstrip("/")
TIMEOUT = 300


class CloudError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def post(path: str, pin: str, body: dict) -> tuple[bytes, str]:
    """Devuelve (contenido, formato de audio). Lanza CloudError con un mensaje para el usuario."""
    req = urllib.request.Request(
        URL + path, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "suite-video",
                 "X-App-Pin": urllib.parse.quote(pin, safe="")})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.read(), r.headers.get("X-Audio-Format", "")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read())["error"]
        except (ValueError, KeyError, TypeError):
            msg = "El servicio de voz falló. Intenta de nuevo."
        raise CloudError(e.code, msg) from e
    except OSError as e:  # sin red, DNS o tiempo agotado
        raise CloudError(502, "No hay conexión con el servicio de voz. Revisa tu internet.") from e
