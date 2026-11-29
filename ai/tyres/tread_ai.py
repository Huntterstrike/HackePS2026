"""Mapa de calor del desgaste desde la foto de banda (Gemini) y ajuste con los mm dictados.

1. `analyze_tread(foto, posición)`: Gemini localiza la banda y estima una rejilla de 4 × 6 de
   desgaste relativo (0 = dibujo profundo, 1 = liso) y si algún testigo de 1,6 mm está a ras.
   Las columnas se devuelven de INTERIOR a EXTERIOR según la rueda, suponiendo la foto hecha
   desde delante de la rueda (protocolo): en las izquierdas la derecha de la foto es el exterior,
   en las derechas al revés.
2. `anchor_wear_map(mapa, inner, center, outer)`: cuando llegan los mm del pie de rey, la media
   de cada columna pasa a ser la de los mm reales y se conserva la variación a lo largo de la
   banda que se ve en la foto. Es una función pura para que la llame el backend.

Probado con fotos reales (28/11): el detalle celda a celda de la foto es ruido. Gemini casi siempre
dice "uniforme", confunde la perspectiva (lo cercano parece más gastado) y en fotos oblicuas la caja
incluye la llanta. En R1 (2,0 / 3,0 / 2,0 mm, bordes gastados) solo apunta la dirección (0,47 / 0,38
/ 0,47). Por eso:
- Los valores del mapa que se enseñan salen de los mm dictados (`anchor_wear_map`).
- De la foto se usa: dónde está la banda (`tyre_bbox`), la alarma del testigo a ras, el nivel
  general de desgaste (`photo_level`) como segunda opinión y el patrón solo como pista
  (`photo_wear_pattern`, baja fiabilidad).
"""

from .tread import LEGAL_MIN_MM, NEW_DEPTH_MM, WEAR_MAP_COLS, WEAR_MAP_ROWS, wear_pattern

LEFT_POSITIONS = {"front_left", "rear_left", "di", "ti"}
TWI_STATES = ["yes", "no", "unknown"]
SIDES = ["left", "right", "unknown"]  # lado de la imagen donde queda el interior de la banda

PROMPT = f"""Eres un mecánico revisando la foto de la banda de rodadura de un neumático (la superficie
que pisa el suelo, con las ranuras).

1. visible: true si la banda se ve con claridad; false si la foto no la muestra (p. ej. es del flanco).
2. tread_box_2d: [ymin, xmin, ymax, xmax] en escala 0-1000 de la zona de banda que se ve. Solo goma de
   la banda con su dibujo: deja fuera la llanta, el flanco liso, el paso de rueda, la carrocería y el
   suelo, aunque la caja quede más pequeña. Vacía si no se ve.
3. wear: matriz de {WEAR_MAP_ROWS} filas × {WEAR_MAP_COLS} columnas que cubre esa zona. Columnas de izquierda
   a derecha de la imagen, filas de arriba abajo. Cada valor va de 0 (dibujo profundo, como nuevo) a 1
   (liso, sin dibujo). Fíjate en lo profundas que parecen las ranuras, si las laminillas han
   desaparecido y si los testigos de desgaste quedan cerca de la superficie. Compara zonas entre sí:
   importa más dónde se gasta más que el valor exacto.
4. twi_at_surface: "yes" si algún testigo de desgaste (resalte de 1,6 mm dentro de la ranura) está a ras
   de la banda, "no" si se ven por debajo, "unknown" si no se ven.
5. inner_side: lado de la imagen donde queda el borde INTERIOR de la banda, el que mira hacia el coche
   (paso de rueda, bajos, suspensión). El flanco con letras y la llanta que se ven en la foto son siempre
   los de fuera, así que el interior es el lado contrario. "left" o "right" si la banda va de arriba abajo
   en la foto y se distingue; "unknown" si la banda va de lado a lado, si es un primer plano sin flanco,
   llanta ni coche, o si no se puede saber.
6. notes: una frase corta en español sobre el desgaste que ves.
No supongas nada que no se vea en la foto."""

SCHEMA = {
    "type": "object",
    "properties": {
        "visible": {"type": "boolean"},
        "tread_box_2d": {"type": "array", "items": {"type": "number"}},
        "wear": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
        "twi_at_surface": {"type": "string", "enum": TWI_STATES},
        "inner_side": {"type": "string", "enum": SIDES},
        "notes": {"type": "string"},
    },
    "required": ["visible", "tread_box_2d", "wear", "twi_at_surface", "inner_side", "notes"],
}


def _clip(value) -> float:
    try:
        return round(min(max(float(value), 0.0), 1.0), 2)
    except (TypeError, ValueError):
        return 0.0


def normalize_grid(wear) -> list[list[float]] | None:
    """Rejilla de Gemini a exactamente ROWS × COLS con valores en 0–1, o None si no sirve."""
    if not isinstance(wear, list) or len(wear) < 1:
        return None
    rows = [r for r in wear if isinstance(r, list) and len(r) >= 2]
    if not rows:
        return None
    grid = []
    for i in range(WEAR_MAP_ROWS):
        row = rows[min(i * len(rows) // WEAR_MAP_ROWS, len(rows) - 1)]
        grid.append([_clip(row[min(j * len(row) // WEAR_MAP_COLS, len(row) - 1)]) for j in range(WEAR_MAP_COLS)])
    return grid


def orient(grid: list[list[float]], position: str | None,
           inner_side: str | None = None) -> tuple[list[list[float]], str]:
    """Columnas de interior a exterior.

    Si la foto dice dónde está el interior (`inner_side`: el lado contrario al flanco y la llanta que se
    ven), manda la foto. Si no, la regla del protocolo, foto desde delante de la rueda: en las ruedas
    izquierdas el interior queda a la izquierda de la imagen; en las derechas, a la derecha. Esa regla
    falla si la foto se hace desde el otro lado (p. ej. una trasera desde detrás del coche)."""
    if inner_side not in ("left", "right"):
        if position is None:
            return grid, "unknown_side"
        inner_side = "left" if position in LEFT_POSITIONS else "right"
    if inner_side == "left":
        return grid, "image_left_is_inner"
    return [list(reversed(row)) for row in grid], "image_right_is_inner"


def zone_means(grid: list[list[float]]) -> tuple[float, float, float]:
    """Desgaste medio en interior (columnas 0–1), centro (2–3) y exterior (4–5)."""
    third = WEAR_MAP_COLS // 3
    cols = [sum(row[j] for row in grid) / len(grid) for j in range(WEAR_MAP_COLS)]
    inner = sum(cols[:third]) / third
    center = sum(cols[third:2 * third]) / third
    outer = sum(cols[2 * third:]) / (WEAR_MAP_COLS - 2 * third)
    return inner, center, outer


def wear_to_mm(wear: float) -> float:
    return NEW_DEPTH_MM - wear * (NEW_DEPTH_MM - LEGAL_MIN_MM)


def mm_to_wear(mm: float) -> float:
    return _clip((NEW_DEPTH_MM - mm) / (NEW_DEPTH_MM - LEGAL_MIN_MM))


def pattern_from_grid(grid: list[list[float]], position: str | None) -> str | None:
    if position is None:
        return None  # sin saber qué lado es el interior, el patrón de un lado no tiene sentido
    inner, center, outer = (wear_to_mm(w) for w in zone_means(grid))
    return wear_pattern(inner, center, outer)


def wear_map_from_reply(reply: dict, position: str | None, photo_id: str | None) -> tuple[dict | None, list[str]]:
    warnings = []
    if not reply.get("visible"):
        return None, ["tread_not_visible"]
    grid = normalize_grid(reply.get("wear"))
    if grid is None:
        return None, ["wear_map_unavailable"]
    from .sidewall_ai import box_to_bbox

    photo_side = reply.get("inner_side") if reply.get("inner_side") in ("left", "right") else None
    grid, orientation = orient(grid, position, photo_side)
    if orientation == "unknown_side":
        warnings.append("tread_side_unknown")
    # Lado de la imagen con el interior, para pintar el mapa sobre la foto (el front da la vuelta si es "right").
    inner_side = {"image_left_is_inner": "left", "image_right_is_inner": "right"}.get(orientation)
    twi = reply.get("twi_at_surface") if reply.get("twi_at_surface") in TWI_STATES else "unknown"
    if twi == "yes":
        warnings.append("twi_at_surface")  # alarma: posible rueda por debajo de 1,6 mm
    level = sum(sum(row) for row in grid) / (WEAR_MAP_ROWS * WEAR_MAP_COLS)
    wear_map = {
        "photo_id": photo_id,
        "tyre_bbox": box_to_bbox(reply.get("tread_box_2d")) or [0.0, 0.0, 1.0, 1.0],
        "rows": WEAR_MAP_ROWS,
        "cols": WEAR_MAP_COLS,
        "values": grid,
        "source": "photo",
        "confidence": "low",  # ver docstring: hasta ajustarlo con los mm dictados es orientativo
        "orientation": orientation,
        "inner_side": inner_side,
        "inner_side_source": "photo" if photo_side else ("position" if inner_side else None),
        "photo_level": round(level, 2),
        "photo_level_mm": round(wear_to_mm(level), 1),
        # Con el lado conocido (por la foto o por la posición) el patrón tiene sentido.
        "photo_wear_pattern": pattern_from_grid(grid, None if inner_side is None else "known"),
        "twi_at_surface": twi,
        "notes": str(reply.get("notes") or "")[:200],
    }
    return wear_map, warnings


def analyze_tread(image, position: str | None = None, photo_id: str | None = None) -> tuple[dict | None, list[str]]:
    from . import gemini

    reply = gemini.ask([{"text": PROMPT}, gemini.jpeg_part(image, max_side=2048)], SCHEMA, model=gemini.tyre_model())
    return wear_map_from_reply(reply, position, photo_id)


MISMATCH_MM = 2.0  # diferencia foto–pie de rey a partir de la cual se avisa


def anchor_wear_map(wear_map: dict | None, inner_mm: float, center_mm: float, outer_mm: float,
                    keep_photo_variation: bool = False) -> dict:
    """Mapa de calor final con los mm dictados con el pie de rey. Para que lo llame el backend
    cuando llegan las medidas.

    Cada columna toma el desgaste que corresponde a los mm reales, interpolando entre interior,
    centro y exterior. Del mapa de la foto se conservan la caja, el testigo y el nivel general; la
    variación entre filas de la foto solo con `keep_photo_variation` (en las pruebas era ruido).
    Si el nivel de la foto y los mm dictados difieren mucho, añade el aviso `photo_caliper_mismatch`."""
    anchors = ((0.0, inner_mm), (0.5, center_mm), (1.0, outer_mm))
    target = []
    for col in range(WEAR_MAP_COLS):
        t = col / (WEAR_MAP_COLS - 1)
        (t0, v0), (t1, v1) = (anchors[0], anchors[1]) if t <= 0.5 else (anchors[1], anchors[2])
        target.append(mm_to_wear(v0 + (v1 - v0) * (t - t0) / (t1 - t0)))

    base = dict(wear_map or {})
    grid = base.get("values")
    warnings = []
    if grid and keep_photo_variation:
        col_means = [sum(row[j] for row in grid) / len(grid) for j in range(WEAR_MAP_COLS)]
        values = [[_clip(target[j] + row[j] - col_means[j]) for j in range(WEAR_MAP_COLS)] for row in grid]
        source = "video" if base.get("source") == "video" else "photo+caliper"
    else:
        values = [list(target) for _ in range(WEAR_MAP_ROWS)]
        source = "caliper"
    caliper_mean = (inner_mm + center_mm + outer_mm) / 3
    if base.get("photo_level_mm") is not None and abs(base["photo_level_mm"] - caliper_mean) >= MISMATCH_MM:
        warnings.append("photo_caliper_mismatch")
    return {
        **base,
        "rows": WEAR_MAP_ROWS, "cols": WEAR_MAP_COLS, "values": values, "source": source,
        "confidence": "high",
        "tyre_bbox": base.get("tyre_bbox") or [0.0, 0.0, 1.0, 1.0],
        "wear_pattern": wear_pattern(inner_mm, center_mm, outer_mm),
        "warnings": warnings,
    }
