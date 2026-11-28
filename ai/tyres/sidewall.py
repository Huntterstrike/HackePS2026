"""Nivel 2: foto del flanco a TyreSpec.

Iteración 1: todavía sin lector. Devuelve un TyreSpec vacío con el warning `not_implemented`
para que la CLI y el worker funcionen de punta a punta. El lector (VLM + validación con
`parse_code`) se enchufa en `read_sidewall` sin cambiar la firma.
"""

from pathlib import Path

from .models import TyreSpec


def read_sidewall(image_path: str | Path) -> TyreSpec:
    return TyreSpec(warnings=["not_implemented"])
