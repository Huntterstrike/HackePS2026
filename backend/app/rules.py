"""Reglas de negocio: semáforo de profundidad del dibujo y resumen del informe."""

# Umbrales de la profundidad mínima (mm): < 1.6 ilegal, < 3 cambiar, < 4 planificar, resto ok.
THRESHOLDS = [(1.6, "illegal"), (3, "replace"), (4, "plan")]
ZONES = ("inner_mm", "center_mm", "outer_mm")


def tread_result(measurements: dict, source: str) -> dict:
    values = {zone: float(measurements[zone]) for zone in ZONES}
    minimum = min(values.values())
    status = next((label for threshold, label in THRESHOLDS if minimum < threshold), "ok")
    return {**values, "min_mm": minimum, "status": status, "source": source}


def with_wear_map(depth: dict | None, photo_map: dict | None) -> dict | None:
    """Añade a la profundidad el mapa de calor de la banda y el patrón de desgaste.

    Los valores salen de los mm (dictados con el pie de rey o escritos); de la foto de banda solo
    se toman la caja donde pintarlo, el testigo a ras y el nivel general como segunda opinión
    (ai/tyres/tread_ai.py, `anchor_wear_map`). Si ai/tyres no está en la imagen desplegada, la
    profundidad sale igual, sin mapa."""
    if not depth or any(depth.get(zone) is None for zone in ZONES):
        return depth
    try:
        from ai.tyres.tread_ai import anchor_wear_map
    except ImportError:
        return depth
    # Del vídeo sí vale la variación a lo largo de la banda (se mide); de la foto de Gemini era ruido.
    video = bool(photo_map) and photo_map.get("source") == "video"
    wear_map = anchor_wear_map(photo_map, depth["inner_mm"], depth["center_mm"], depth["outer_mm"],
                               keep_photo_variation=video)
    return {**depth, "wear_map": wear_map, "wear_pattern": wear_map["wear_pattern"]}


# De peor a mejor. "unknown" = rueda sin profundidad: cuenta como peor que "ok" para que una
# revisión incompleta no salga como "Neumáticos en buen estado".
SEVERITY = ["illegal", "replace", "plan", "unknown", "ok"]
AXLES = {"front": ("dd", "di"), "rear": ("td", "ti")}
AXLE_NAMES = {"front": "delantero", "rear": "trasero"}
TYRE_NAMES = {"dd": "delantera derecha", "di": "delantera izquierda", "td": "trasera derecha", "ti": "trasera izquierda"}


def worst(statuses) -> str:
    return min(statuses, key=SEVERITY.index, default="unknown")


def below_threshold(depth: dict | None, threshold_mm: float) -> bool | None:
    """Si la rueda queda por debajo del umbral de cambio del cliente. No cambia el semáforo."""
    if not depth or depth.get("min_mm") is None:
        return None
    return depth["min_mm"] < threshold_mm


def customer_notice(tyres: list[dict], threshold_mm: float | None) -> dict | None:
    """Aviso aparte del semáforo: ruedas por debajo del umbral que el cliente pidió en su ficha.

    `threshold_mm` es el de la ficha (`vehicles.threshold_mm`); sin preferencia no hay aviso.
    """
    if threshold_mm is None:
        return None
    codes = [tyre["code"] for tyre in tyres if below_threshold(tyre.get("depth"), threshold_mm)]
    mm = f"{threshold_mm:g}".replace(".", ",")
    if not codes:
        message = f"Ninguna rueda está por debajo de tu preferencia de cambio ({mm} mm)."
    else:
        names = [TYRE_NAMES.get(code, code) for code in codes]
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " y " + names[-1]
        message = f"Según tu preferencia de cambio a {mm} mm, conviene cambiar: {listed}."
    return {"threshold_mm": threshold_mm, "tyres": codes, "message": message}


def report_summary(tyres: list[dict], damages: list[dict], threshold_mm: float | None = None) -> dict:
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
        # Preferencia del cliente: aviso aparte, el semáforo y el titular no cambian.
        "customer_threshold": customer_notice(tyres, threshold_mm),
    }
