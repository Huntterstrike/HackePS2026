"""Caché de URLs firmadas de Storage.

El front pide la inspección cada 2 s y cada GET firmaba de nuevo las mismas capturas. Aquí cada URL se
guarda hasta 5 min antes de caducar y solo se firma, en lote, lo que falta. Caché en memoria del proceso
(en Cloud Run, por instancia): si se pierde, se vuelve a firmar.
"""

import logging
import time
from threading import Lock

from backend.app import config
from backend.app.common import db

log = logging.getLogger("rodi.signing")
MARGIN_S = 300  # una URL se deja de servir 5 min antes de caducar
MAX_ENTRIES = 5000

_cache: dict[tuple[str, str, int], tuple[str, float]] = {}
_lock = Lock()


def _url(item: dict) -> str | None:
    return item.get("signedURL") or item.get("signedUrl")


def sign_many(bucket: str, paths, ttl: int | None = None) -> dict[str, str | None]:
    """{ruta: URL firmada} de las rutas pedidas; firma en una sola llamada las que no están en caché.

    Si Storage falla, lanza la excepción (cada llamador decide si sigue sin fotos)."""
    ttl = ttl or config.SIGNED_URL_TTL
    now = time.monotonic()
    wanted = sorted({path for path in paths if path})
    result, missing = {}, []
    with _lock:
        for path in wanted:
            hit = _cache.get((bucket, path, ttl))
            if hit and hit[1] > now:
                result[path] = hit[0]
            else:
                missing.append(path)
    if missing:
        storage = db().storage.from_(bucket)
        if len(missing) == 1:
            signed = [{"path": missing[0], **storage.create_signed_url(missing[0], ttl)}]
        else:
            signed = storage.create_signed_urls(missing, ttl)
        valid_until = now + max(ttl - MARGIN_S, ttl / 2)
        with _lock:
            if len(_cache) > MAX_ENTRIES:
                _cache.clear()
            for item in signed:
                url = _url(item)
                result[item["path"]] = url
                if url:
                    _cache[(bucket, item["path"], ttl)] = (url, valid_until)
    return result


def sign(bucket: str, path: str | None, ttl: int | None = None) -> str | None:
    if not path:
        return None
    return sign_many(bucket, [path], ttl).get(path)


def clear() -> None:
    with _lock:
        _cache.clear()
