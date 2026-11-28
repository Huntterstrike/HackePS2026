"""Nivel 1: texto del flanco ("205/55 R16 91V 3423") a campos de TyreSpec.

Nunca lanza excepciones con texto raro: devuelve los campos que entiende, el resto a None,
y explica lo que falta en `warnings`. El nivel 2 reutiliza `parse_code` y `validity`
para validar y puntuar las lecturas del OCR/VLM.
"""

import re
from datetime import date

from .models import DotDate, TyreSpec
from .tables import (
    CONSTRUCTION_SPEED,
    CONSTRUCTIONS,
    FLAG_PATTERNS,
    LOAD_INDEX_KG,
    SPEED_KMH,
    VALID_ASPECTS,
    VALID_RIMS,
    VALID_WIDTHS,
)

SIZE_RE = re.compile(
    r"""
    (?<![\dA-Z])
    (?P<prefix>LT|ST|P|T)?\s*
    (?P<width>\d{3})\s*
    (?:(?:[/\\]|\s)\s*(?P<aspect>\d{2})\s*)?
    (?P<cons>ZR|VR|HR|WR|YR|RF|R|D|B|-)\s*
    (?P<rim>\d{2}(?:[.,]5)?)
    (?P<commercial>C)?
    """,
    re.X,
)

SPEED_LETTERS = "".join(SPEED_KMH)
SERVICE_RE = re.compile(
    rf"""
    (?<!\d)\(?\s*
    (?P<li>\d{{2,3}})(?:\s*/\s*(?P<li2>\d{{2,3}}))?\s*
    (?:\((?P<sp_paren>Y)\)|(?P<sp>[{SPEED_LETTERS}]))
    (?![A-Z0-9])
    \s*\)?
    """,
    re.X,
)

DOT_RE = re.compile(r"\bDOT\b")
DIGIT_RUN_RE = re.compile(r"\d+")
STANDALONE_DATE_RE = re.compile(r"(?<![\d/.])(\d{4})(?![\d/.])")


def normalize(text: str) -> str:
    text = (text or "").upper()
    text = text.replace("⁄", "/").replace("∕", "/").replace("–", "-").replace("—", "-")
    text = re.sub(r"[\r\n\t]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _number(value: str) -> int | float:
    number = float(value.replace(",", "."))
    return int(number) if number.is_integer() else number


def _dot_age(week: int, year: int, today: date) -> float | None:
    for candidate in (week, 52):
        try:
            made = date.fromisocalendar(year, candidate, 1)
            break
        except ValueError:
            continue
    else:
        return None
    return round(max((today - made).days, 0) / 365.25, 1)


def parse_dot(code: str, today: date, warnings: list[str]) -> DotDate | None:
    """'3423' -> semana 34 de 2023. Tres dígitos = anterior al 2000 (década ambigua)."""
    if len(code) == 4:
        week, yy = int(code[:2]), int(code[2:])
        year = 2000 + yy
        if not 1 <= week <= 53:
            warnings.append("dot_invalid_week")
            return None
        if year > today.year or (year == today.year and week > today.isocalendar().week + 1):
            warnings.append("dot_in_future")
            return None
        return DotDate(week=week, year=year, age_years=_dot_age(week, year, today))
    if len(code) == 3:
        week = int(code[:2])
        if not 1 <= week <= 53:
            warnings.append("dot_invalid_week")
            return None
        warnings.append("dot_pre2000_ambiguous")
        year = 1990 + int(code[2])
        return DotDate(week=week, year=year, age_years=_dot_age(week, year, today))
    return None


DOT_WINDOW = 30  # caracteres tras "DOT" donde buscar la fecha (planta + tamaño + fecha)


def dot_candidates(text: str, skip: list[tuple[int, int]]) -> list[str]:
    """Códigos de fecha posibles, del más probable al menos probable.

    Con 'DOT': grupos de 4 cifras (o más, nos quedamos con las 4 últimas) justo detrás,
    del último al primero; después, grupos de 3 cifras (anteriores al 2000).
    Sin 'DOT': números sueltos de 4 cifras fuera de la medida, del último al primero."""
    match = DOT_RE.search(text)
    if match:
        window = text[match.end(): match.end() + DOT_WINDOW]
        runs = [run.group() for run in DIGIT_RUN_RE.finditer(window)]
        four = [run[-4:] for run in runs if len(run) >= 4]
        three = [run for run in runs if len(run) == 3]
        return four[::-1] + three[::-1]

    def outside(span):
        return all(span[1] <= start or span[0] >= end for start, end in skip)

    found = [m.group(1) for m in STANDALONE_DATE_RE.finditer(text) if outside(m.span())]
    return found[::-1]


def find_dot(text: str, skip: list[tuple[int, int]], today: date, warnings: list[str]) -> DotDate | None:
    candidates = dot_candidates(text, skip)
    if not candidates:
        warnings.append("dot_not_found")
        return None
    first_warnings: list[str] | None = None
    for code in candidates:
        attempt: list[str] = []
        dot = parse_dot(code, today, attempt)
        if dot:
            warnings.extend(attempt)
            return dot
        first_warnings = first_warnings if first_warnings is not None else attempt
    warnings.extend(first_warnings or ["dot_not_found"])
    return None


def parse_code(text: str, today: date | None = None) -> TyreSpec:
    today = today or date.today()
    raw = normalize(text)
    warnings: list[str] = []
    spec = TyreSpec(raw_text=raw or None)
    if not raw:
        spec.warnings = ["empty_text"]
        return spec

    used_spans: list[tuple[int, int]] = []
    flags: list[str] = []

    sizes = list(SIZE_RE.finditer(raw))
    size = sizes[0] if sizes else None
    service_from = 0
    if size:
        used_spans.append(size.span())
        service_from = size.end()
        spec.width_mm = int(size["width"])
        spec.aspect_ratio = int(size["aspect"]) if size["aspect"] else None
        cons = size["cons"]
        spec.construction = CONSTRUCTIONS.get(cons, "D" if cons == "-" else cons)
        if cons not in ("R", "-"):
            flags.append(cons)
        spec.rim_in = _number(size["rim"])
        if size["commercial"]:
            flags.append("C")
        if size["prefix"]:
            flags.append(size["prefix"])
        if spec.aspect_ratio is None:
            warnings.append("aspect_implicit")
        if spec.width_mm not in VALID_WIDTHS:
            warnings.append("width_out_of_range")
        if spec.aspect_ratio is not None and spec.aspect_ratio not in VALID_ASPECTS:
            warnings.append("aspect_out_of_range")
        if float(spec.rim_in) not in VALID_RIMS:
            warnings.append("rim_out_of_range")
        if len({m.group().replace(" ", "") for m in sizes}) > 1:
            warnings.append("multiple_sizes")
    else:
        warnings.append("size_not_found")

    # Se busca en el resto del texto (no con pos=) para que el lookbehind no vea la llanta
    # cuando el OCR pega "R1691V".
    # Primero un índice que exista en la tabla; si no hay ninguno, el primero que aparezca.
    services = list(SERVICE_RE.finditer(raw[service_from:]))
    service = next((m for m in services if int(m["li"]) in LOAD_INDEX_KG), services[0] if services else None)
    if service:
        used_spans.append((service.start() + service_from, service.end() + service_from))
        spec.load_index = int(service["li"])
        spec.load_index_dual = int(service["li2"]) if service["li2"] else None
        spec.load_kg = LOAD_INDEX_KG.get(spec.load_index)
        if spec.load_kg is None:
            warnings.append("load_index_unknown")
        if service["sp_paren"]:
            spec.speed_rating = "(Y)"
            spec.speed_kmh = 300
            flags.append(">300KMH")
        else:
            spec.speed_rating = service["sp"]
            spec.speed_kmh = SPEED_KMH[service["sp"]]
    elif size and size["cons"] in CONSTRUCTION_SPEED:
        spec.speed_rating = CONSTRUCTION_SPEED[size["cons"]]
        spec.speed_kmh = SPEED_KMH[spec.speed_rating]
        warnings.append("speed_from_construction")
        warnings.append("load_index_not_found")
    else:
        warnings.append("service_description_not_found")

    spec.dot = find_dot(raw, used_spans, today, warnings)

    for flag, pattern in FLAG_PATTERNS.items():
        if flag == "C":
            continue  # la C comercial ya sale de la medida
        if re.search(pattern, raw) and flag not in flags:
            flags.append(flag)

    spec.flags = flags
    spec.warnings = warnings
    spec.confidence = validity(spec)
    return spec


def validity(spec: TyreSpec) -> float:
    """0–1: lo completa y coherente que es una lectura. Sirve de confidence en el nivel 1
    y para elegir entre candidatos del OCR en el nivel 2."""
    if spec.width_mm is None or spec.rim_in is None:
        return 0.0
    score = 1.0
    penalties = {
        "aspect_implicit": 0.05,
        "width_out_of_range": 0.4,
        "aspect_out_of_range": 0.3,
        "rim_out_of_range": 0.3,
        "multiple_sizes": 0.1,
        "service_description_not_found": 0.25,
        "load_index_not_found": 0.15,
        "load_index_unknown": 0.15,
        "speed_from_construction": 0.05,
        "dot_not_found": 0.1,
        "dot_invalid_week": 0.2,
        "dot_in_future": 0.2,
        "dot_pre2000_ambiguous": 0.05,
    }
    for warning in spec.warnings:
        score -= penalties.get(warning, 0.0)
    return round(max(score, 0.0), 2)
