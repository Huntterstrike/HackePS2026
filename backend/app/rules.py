"""Reglas de negocio: semáforo de profundidad del dibujo y resumen del informe."""

# Umbrales de la profundidad mínima (mm): < 1.6 ilegal, < 3 cambiar, < 4 planificar, resto ok.
THRESHOLDS = [(1.6, "illegal"), (3, "replace"), (4, "plan")]
ZONES = ("inner_mm", "center_mm", "outer_mm")


def tread_result(measurements: dict, source: str) -> dict:
    values = {zone: float(measurements[zone]) for zone in ZONES}
    minimum = min(values.values())
    status = next((label for threshold, label in THRESHOLDS if minimum < threshold), "ok")
    return {**values, "min_mm": minimum, "status": status, "source": source}


# De peor a mejor. "unknown" = rueda sin profundidad: cuenta como peor que "ok" para que una
# revisión incompleta no salga como "Neumáticos en buen estado".
SEVERITY = ["illegal", "replace", "plan", "unknown", "ok"]
AXLES = {"front": ("dd", "di"), "rear": ("td", "ti")}
AXLE_NAMES = {"front": "delantero", "rear": "trasero"}


def worst(statuses) -> str:
    return min(statuses, key=SEVERITY.index, default="unknown")


def report_summary(tyres: list[dict], damages: list[dict]) -> dict:
    """Resumen para el correo: peor rueda, número de daños y una frase con la recomendación por eje."""
    status = {tyre["code"]: (tyre["depth"] or {}).get("status", "unknown") for tyre in tyres}
    by_axle = {axle: worst(status.get(code, "unknown") for code in codes) for axle, codes in AXLES.items()}
    change = [axle for axle, value in by_axle.items() if value in ("illegal", "replace")]
    plan = [axle for axle, value in by_axle.items() if value == "plan"]

    if len(change) == 2:
        headline = "Cambiar los cuatro neumáticos"
    elif change:
        headline = f"Cambiar el eje {AXLE_NAMES[change[0]]}"
    elif plan:
        headline = "Planificar el cambio " + (
            "de los cuatro neumáticos" if len(plan) == 2 else f"del eje {AXLE_NAMES[plan[0]]}"
        )
    elif all(value == "ok" for value in by_axle.values()):
        headline = "Neumáticos en buen estado"
    else:
        headline = "Revisión de neumáticos incompleta"
    if "illegal" in by_axle.values():
        headline += " (por debajo del mínimo legal)"

    return {
        "worst_tyre_status": worst(status.values()),
        "damages_count": len(damages),
        "headline": headline,
    }
