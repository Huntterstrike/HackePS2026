"""Nivel 3: 1–3 fotos de la banda a profundidad (mm) en zona interior, centro y exterior.

Iteración 1: todavía sin medida. Devuelve los campos a None con el warning `not_implemented`.
"""

from pathlib import Path

from pydantic import BaseModel, Field


class TreadDepth(BaseModel):
    inner_mm: float | None = None
    center_mm: float | None = None
    outer_mm: float | None = None
    min_mm: float | None = None
    status: str | None = None
    wear_pattern: str | None = None
    confidence: float = 0.0
    method: str | None = None
    source: str = "auto"
    wear_map: dict | None = None
    warnings: list[str] = Field(default_factory=list)

    def grade_row(self, item_id: str) -> dict:
        return {
            "id": item_id,
            "inner_mm": self.inner_mm,
            "center_mm": self.center_mm,
            "outer_mm": self.outer_mm,
            "confidence": self.confidence,
            "warnings": self.warnings,
        }


def tread_status(min_mm: float | None) -> str | None:
    """Semáforo de RODI: < 1,6 ilegal · 1,6–3 cambiar · 3–4 planificar · ≥ 4 correcto."""
    if min_mm is None:
        return None
    for threshold, label in ((1.6, "illegal"), (3.0, "replace"), (4.0, "plan")):
        if min_mm < threshold:
            return label
    return "ok"


def measure_tread(image_paths: list[str | Path]) -> TreadDepth:
    return TreadDepth(warnings=["not_implemented"])
