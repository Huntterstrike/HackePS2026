"""Nivel 3: 1–3 fotos de la banda a profundidad (mm) en zona interior, centro y exterior.

Métodos, por orden:
1. `coin_1eur`: si hay una moneda de 1 € de cara metida en la ranura (coin.py). Protocolo:
   una foto por zona, en orden exterior → centro → interior. Con 1 foto, la misma medida
   para las tres zonas; con 2, exterior e interior y el centro como media.
2. Sin moneda: pendiente de calibrar con medidas reales. Devuelve null + warning, nunca un
   número inventado (el mecánico lo introduce a mano en la revisión).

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


def zones_from_measures(values: list[float]) -> tuple[float, float, float, list[str]]:
    """Medidas en orden de foto (exterior → centro → interior) a (inner, center, outer)."""
    if len(values) == 1:
        return values[0], values[0], values[0], ["single_measure_all_zones"]
    if len(values) == 2:
        outer, inner = values
        return inner, round((inner + outer) / 2, 2), outer, ["center_interpolated"]
    outer, center, inner = values[:3]
    return inner, center, outer, []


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
    from .coin import measure_coin
    from .sidewall import load_image

    paths = [Path(p) for p in image_paths][:3]
    if not paths:
        return TreadDepth(warnings=["no_images"])
    measures, warnings = [], []
    for path in paths:
        result = measure_coin(load_image(path))
        if result.depth_mm is not None:
            measures.append((result.depth_mm, result.confidence))
        elif result.warning not in (None, "coin_not_found", "coin_low_confidence"):
            warnings.append(f"{path.name}: {result.warning}")
    if measures:
        inner, center, outer, zone_warnings = zones_from_measures([m for m, _ in measures])
        confidence = round(sum(c for _, c in measures) / len(measures), 2)
        if len(measures) < len(paths):
            warnings.append("some_photos_without_coin")
        return build_depth(inner, center, outer, confidence=confidence, method="coin_1eur",
                           photo_id=paths[0].stem, warnings=zone_warnings + warnings)
    return TreadDepth(warnings=["no_coin_found", "no_coin_method_not_calibrated", *warnings])
