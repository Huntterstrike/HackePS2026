"""Nivel 3: profundidad del dibujo (mm) en zona interior, centro y exterior.

En la app la mide el operario con el profundímetro (dictada o escrita). Desde fotos todavía no hay
método: `measure_tread` (el script de corrección) devuelve los mm a null con un aviso, nunca un número
inventado.

Además calcula el semáforo de RODI, el patrón de desgaste y el `wear_map` del contrato.
"""

from pathlib import Path

from pydantic import BaseModel, Field

NEW_DEPTH_MM = 8.0     # dibujo nuevo típico de turismo
LEGAL_MIN_MM = 1.6
PATTERN_DELTA_MM = 0.8  # diferencia entre zonas a partir de la cual hay patrón
WEAR_MAP_ROWS, WEAR_MAP_COLS = 4, 6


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
    for threshold, label in ((LEGAL_MIN_MM, "illegal"), (3.0, "replace"), (4.0, "plan")):
        if min_mm < threshold:
            return label
    return "ok"


def wear_pattern(inner: float, center: float, outer: float) -> str:
    """Patrón de desgaste a partir de las tres zonas (menos mm = más gastado).
    center: presión alta · both_edges: presión baja · inner/outer_edge: alineación."""
    d = PATTERN_DELTA_MM
    if max(inner, center, outer) - min(inner, center, outer) < d:
        return "uniform"
    if center <= min(inner, outer) - d:
        return "center"
    if max(inner, outer) <= center - d:
        return "both_edges"
    if inner <= outer - d:
        return "inner_edge"
    if outer <= inner - d:
        return "outer_edge"
    return "patchy"


def wear_map(inner: float, center: float, outer: float, photo_id: str | None = None) -> dict:
    """Rejilla filas × columnas (columnas de interior a exterior) con desgaste 0 (nuevo) – 1
    (en el mínimo legal), interpolando las tres zonas. Sin información a lo largo de la banda,
    todas las filas son iguales."""
    anchors = ((0.0, inner), (0.5, center), (1.0, outer))
    row = []
    for col in range(WEAR_MAP_COLS):
        t = col / (WEAR_MAP_COLS - 1)
        (t0, v0), (t1, v1) = (anchors[0], anchors[1]) if t <= 0.5 else (anchors[1], anchors[2])
        depth = v0 + (v1 - v0) * (t - t0) / (t1 - t0)
        wear = (NEW_DEPTH_MM - depth) / (NEW_DEPTH_MM - LEGAL_MIN_MM)
        row.append(round(min(max(wear, 0.0), 1.0), 2))
    return {
        "photo_id": photo_id,
        "tyre_bbox": [0.0, 0.0, 1.0, 1.0],
        "rows": WEAR_MAP_ROWS,
        "cols": WEAR_MAP_COLS,
        "values": [list(row) for _ in range(WEAR_MAP_ROWS)],
    }


def build_depth(inner: float, center: float, outer: float, *, confidence: float, method: str,
                photo_id: str | None = None, warnings: list[str] | None = None) -> TreadDepth:
    minimum = min(inner, center, outer)
    return TreadDepth(
        inner_mm=inner, center_mm=center, outer_mm=outer, min_mm=minimum,
        status=tread_status(minimum), wear_pattern=wear_pattern(inner, center, outer),
        confidence=confidence, method=method,
        wear_map=wear_map(inner, center, outer, photo_id), warnings=warnings or [],
    )


def measure_tread(image_paths: list[str | Path]) -> TreadDepth:
    """Script de corrección del nivel 3 (1–3 fotos por rueda). Sin método desde fotos: mm a null y el
    aviso `depth_from_photo_not_available`, nunca un número inventado."""
    if not [Path(p) for p in image_paths]:
        return TreadDepth(warnings=["no_images"])
    return TreadDepth(warnings=["depth_from_photo_not_available"])
