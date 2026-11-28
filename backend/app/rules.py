"""Reglas de negocio: semáforo de profundidad del dibujo."""

# Umbrales de la profundidad mínima (mm): < 1.6 ilegal, < 3 cambiar, < 4 planificar, resto ok.
THRESHOLDS = [(1.6, "illegal"), (3, "replace"), (4, "plan")]
ZONES = ("inner_mm", "center_mm", "outer_mm")


def tread_result(measurements: dict, source: str) -> dict:
    values = {zone: float(measurements[zone]) for zone in ZONES}
    minimum = min(values.values())
    status = next((label for threshold, label in THRESHOLDS if minimum < threshold), "ok")
    return {**values, "min_mm": minimum, "status": status, "source": source}
