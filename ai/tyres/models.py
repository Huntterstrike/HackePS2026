"""Tipos compartidos del servicio de neumáticos (contrato en rodi-vision-contexto.md, TyreSpec)."""

from typing import Literal

from pydantic import BaseModel, Field


class DotDate(BaseModel):
    week: int | None = None
    year: int | None = None
    age_years: float | None = None


class TyreSpec(BaseModel):
    raw_text: str | None = None
    width_mm: int | None = None
    aspect_ratio: int | None = None
    construction: str | None = None
    rim_in: float | None = None
    load_index: int | None = None
    load_index_dual: int | None = Field(default=None, description="Segundo índice en ruedas C (109/107)")
    load_kg: int | None = None
    speed_rating: str | None = None
    speed_kmh: int | None = None
    dot: DotDate | None = None
    flags: list[str] = Field(default_factory=list, description="XL, M+S, 3PMSF, RUN_FLAT, C...")
    confidence: float = 0.0
    source: Literal["auto", "manual"] = "auto"
    warnings: list[str] = Field(default_factory=list)

    def grade_row(self, item_id: str) -> dict:
        """Fila plana para el script de corrección (un objeto por elemento)."""
        return {
            "id": item_id,
            "raw_text": self.raw_text,
            "width_mm": self.width_mm,
            "aspect_ratio": self.aspect_ratio,
            "construction": self.construction,
            "rim_in": self.rim_in,
            "load_index": self.load_index,
            "load_kg": self.load_kg,
            "speed_rating": self.speed_rating,
            "speed_kmh": self.speed_kmh,
            "dot_week": self.dot.week if self.dot else None,
            "dot_year": self.dot.year if self.dot else None,
            "dot_age_years": self.dot.age_years if self.dot else None,
            "confidence": self.confidence,
            "warnings": self.warnings,
        }
