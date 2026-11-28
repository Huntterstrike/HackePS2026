"""Contenido del informe para el cliente (docs/INFORME-PDF.md): textos en castellano a partir de los códigos.

Lo usan el informe congelado al confirmar (`inspections.confirm`) y el PDF (`report_pdf`).
"""

from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo

    LOCAL_TZ = ZoneInfo("Europe/Madrid")
except Exception:  # noqa: BLE001 — sin base de datos de zonas: hora peninsular de invierno
    LOCAL_TZ = timezone(timedelta(hours=1))

PART_ES = {
    "front_bumper": "Paragolpes delantero",
    "rear_bumper": "Paragolpes trasero",
    "hood": "Capó",
    "roof": "Techo",
    "trunk": "Portón trasero",
    "windshield": "Parabrisas",
    "rear_window": "Luneta trasera",
    "front_left_fender": "Aleta delantera izquierda",
    "front_right_fender": "Aleta delantera derecha",
    "front_left_door": "Puerta delantera izquierda",
    "front_right_door": "Puerta delantera derecha",
    "rear_left_door": "Puerta trasera izquierda",
    "rear_right_door": "Puerta trasera derecha",
    "rear_left_quarter": "Aleta trasera izquierda",
    "rear_right_quarter": "Aleta trasera derecha",
    "left_mirror": "Retrovisor izquierdo",
    "right_mirror": "Retrovisor derecho",
    "front_left_wheel": "Llanta delantera izquierda",
    "front_right_wheel": "Llanta delantera derecha",
    "rear_left_wheel": "Llanta trasera izquierda",
    "rear_right_wheel": "Llanta trasera derecha",
    "headlight_left": "Faro izquierdo",
    "headlight_right": "Faro derecho",
    "taillight_left": "Piloto trasero izquierdo",
    "taillight_right": "Piloto trasero derecho",
}
TYPE_ES = {
    "scratch": "Rozadura",
    "dent": "Abolladura",
    "crack": "Grieta",
    "rim_scuff": "Roce en la llanta",
    "broken_part": "Posible rotura",
    "paint_chip": "Desconchón en la pintura",
    "other": "Marca",
    "unknown": "Marca",
}
LOCATION_ES = {
    "near_wheel_arch": "junto al paso de rueda",
    "near_panel_edge": "junto al borde de la pieza",
    "lower_area": "en la parte baja",
    "upper_area": "en la parte alta",
    "center": "en la zona central",
}
# Grupos de piezas para "Sin daños apreciables en: …", en el orden del informe de ejemplo.
GROUPS = [
    ("laterales", {"front_left_door", "front_right_door", "rear_left_door", "rear_right_door",
                   "front_left_fender", "front_right_fender", "rear_left_quarter", "rear_right_quarter",
                   "left_mirror", "right_mirror"}),
    ("techo", {"roof"}),
    ("capó", {"hood"}),
    ("lunas", {"windshield", "rear_window"}),
    ("llantas", {"front_left_wheel", "front_right_wheel", "rear_left_wheel", "rear_right_wheel"}),
    ("ópticas", {"headlight_left", "headlight_right", "taillight_left", "taillight_right"}),
    ("paragolpes", {"front_bumper", "rear_bumper"}),
    ("portón trasero", {"trunk"}),
]
# Códigos de color de la ficha (inspections.COLORS) en castellano, como los traduce el front.
COLOR_ES = {
    "white": "Blanco", "black": "Negro", "grey": "Gris", "silver": "Plata", "blue": "Azul", "red": "Rojo",
    "green": "Verde", "yellow": "Amarillo", "orange": "Naranja", "brown": "Marrón", "beige": "Beige", "other": "Otro",
}
STATUS_ES = {"confirmed": "Confirmado", "pending": "Pendiente de verificar"}
TYRE_NAMES = {"dd": "Delantera derecha", "di": "Delantera izquierda", "td": "Trasera derecha", "ti": "Trasera izquierda"}
DEPTH_ES = {
    "ok": "Bien",
    "plan": "Planificar cambio",
    "replace": "Cambiar",
    "illegal": "Por debajo del mínimo legal",
    "unknown": "Sin medir",
}
SIDEWALL_ES = {
    "ok": "Flanco sin daños",
    "warning": "Flanco: revisar",
    "damaged": "Flanco dañado",
    "unknown": "Flanco no visible en la foto",
}
FINDING_ES = {
    "crack": "grieta", "cut": "corte", "bulge": "bulto", "puncture": "pinchazo", "abrasion": "roce", "other": "marca",
}


def local_date(value: str | None) -> str | None:
    """Fecha local (AAAA-MM-DD) de un instante ISO en UTC."""
    if not value:
        return None
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment.astimezone(LOCAL_TZ).date().isoformat()


def damage_status(damage: dict) -> str | None:
    """confirmed, pending o None (descartado o aviso secundario sin confirmar: no va al informe)."""
    review = damage.get("review_status")
    if damage.get("confirmed") or review == "confirmed":
        return "confirmed"
    if review == "discarded" or damage.get("review_only"):
        return None
    if (damage.get("gemini_review") or {}).get("decision") == "discarded":  # Gemini lo descartó (360)
        return None
    return "pending"


def damage_zone(part: str | None, location: str | None) -> str:
    zone = PART_ES.get(part or "", "Zona sin identificar")
    detail = LOCATION_ES.get(location or "")
    return f"{zone}, {detail}" if detail else zone


def damage_description(damage: dict, part: str | None, location: str | None) -> str:
    text = (damage.get("description") or "").strip()
    if text:
        return text if text.endswith(".") else text + "."
    kind = TYPE_ES.get(damage.get("type") or "", "Marca")
    where = f" en {PART_ES[part].lower()}" if part in PART_ES else ""
    detail = LOCATION_ES.get(location or "")
    return f"{kind}{where}{', ' + detail if detail else ''}."


def report_damages(damages: list[dict]) -> list[dict]:
    """Daños del informe: confirmados y pendientes principales, numerados, con zona y texto en castellano."""
    result = []
    for damage in damages or []:
        status = damage_status(damage)
        if not status:
            continue
        review = damage.get("gemini_review") or {}
        part = damage.get("part") or review.get("part")
        if part == "unknown":
            part = None
        location = damage.get("location") or review.get("location")
        view = next((item for item in damage.get("evidence_views") or [] if item.get("storage_path")), None)
        description_fields = {}
        if damage.get("description_generated"):
            for key in ("description_generated", "description_type", "description_location"):
                if damage.get(key):
                    description_fields[key] = damage[key]
        result.append({
            "n": len(result) + 1,
            "id": damage.get("id"),
            "part": part,
            "type": damage.get("type"),
            "severity": damage.get("severity"),
            "location": location,
            "zone": damage_zone(part, location),
            "description": damage_description(damage, part, location),
            **description_fields,
            "status": status,
            # Primera captura del 360 (bucket walkaround-media): el informe web la firma al abrirlo.
            "evidence": {"storage_path": view["storage_path"], "bbox": view.get("bbox")} if view else None,
        })
    return result


def undamaged_groups(damages: list[dict]) -> list[str]:
    damaged = {damage["part"] for damage in damages if damage.get("part")}
    return [name for name, parts in GROUPS if not parts & damaged]


def plural(count: int, singular: str, plural_form: str) -> str:
    return singular if count == 1 else plural_form


def bodywork_text(damages: list[dict], wet: bool = False, video_status: str | None = "done") -> str:
    """Resumen de la carrocería con el tono del informe de ejemplo de RODI."""
    if video_status != "done":
        return "No se ha podido analizar el vídeo 360°: la carrocería se revisará junto al cliente antes de firmar."
    confirmed = sum(1 for damage in damages if damage["status"] == "confirmed")
    pending = sum(1 for damage in damages if damage["status"] == "pending")
    if confirmed:
        text = f"Se {plural(confirmed, 'ha', 'han')} detectado {confirmed} {plural(confirmed, 'desperfecto', 'desperfectos')} en la carrocería."
    else:
        text = "No se han detectado golpes ni piezas dañadas."
    if pending:
        text += (
            f" Se {plural(pending, 'ha', 'han')} anotado {pending} {plural(pending, 'punto menor', 'puntos menores')}"
            f" que se {plural(pending, 'revisará', 'revisarán')} junto al cliente"
            f"{', con el vehículo seco,' if wet else ''} antes de firmar."
        )
    return text


def join_es(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]
