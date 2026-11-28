"""Evalúa la salida de grade.py contra la verdad.

    # Nivel 3: error medio por zona (lo que decide el desempate)
    python -m ai.tyres.eval --level 3 --pred out_l3.json --truth ai/tyres/data/depth_gt.csv
    # Niveles 1–2: acierto por campo (la verdad es el texto del flanco, columna raw_text)
    python -m ai.tyres.eval --level 2 --pred out_l2.json --truth ai/tyres/data/labels_parking.csv

Nivel 3: el id de la predicción es el nombre de la carpeta del neumático (= columna `tyre`).
Zonas: interior → inner_mm, centro → center_mm, exterior → outer_mm. Filas con zona "?" o sin
profundidad se ignoran. Un null en la predicción cuenta como fallo (cobertura).
"""

import argparse
import csv
import json
from pathlib import Path

from .code_parser import parse_code

ZONES = {"interior": "inner_mm", "centro": "center_mm", "exterior": "outer_mm"}
FIELDS = ("width_mm", "aspect_ratio", "rim_in", "load_index", "speed_rating", "dot_week", "dot_year")


def _rows(path: Path) -> list[dict]:
    return list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))


def eval_depth(pred: list[dict], truth: list[dict]) -> dict:
    by_id = {str(p["id"]): p for p in pred}
    errors: dict[str, list[float]] = {zone: [] for zone in ZONES}
    missing = 0
    for row in truth:
        zone, value = row.get("zone", ""), row.get("depth_mm", "")
        if zone not in ZONES or not value:
            continue
        guess = by_id.get(row["tyre"], {}).get(ZONES[zone])
        if guess is None:
            missing += 1
            continue
        errors[zone].append(abs(float(guess) - float(value)))
    flat = [e for zone_errors in errors.values() for e in zone_errors]
    total = len(flat) + missing
    report = {
        "n": total,
        "covered": len(flat),
        "mae_mm": round(sum(flat) / len(flat), 2) if flat else None,
        "mae_by_zone": {z: round(sum(e) / len(e), 2) if e else None for z, e in errors.items()},
        "within_0_5": round(sum(e <= 0.5 for e in flat) / total, 2) if total else None,
        "within_1_0": round(sum(e <= 1.0 for e in flat) / total, 2) if total else None,
    }
    mae = report["mae_mm"]
    report["rodi_score"] = None if mae is None else "full" if mae <= 0.5 else "partial" if mae <= 1 else "none"
    return report


def eval_spec(pred: list[dict], truth: list[dict]) -> dict:
    by_id = {str(p["id"]): p for p in pred}
    hits = {field: 0 for field in FIELDS}
    counted = {field: 0 for field in FIELDS}
    for row in truth:
        item_id = row.get("id") or row.get("file")
        if not row.get("raw_text") or item_id not in by_id:
            continue
        expected = parse_code(row["raw_text"]).grade_row(item_id)
        got = by_id[item_id]
        for field in FIELDS:
            if expected[field] is None:
                continue
            counted[field] += 1
            hits[field] += got.get(field) == expected[field]
    return {field: f"{hits[field]}/{counted[field]}" for field in FIELDS if counted[field]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluación de los niveles 1–3")
    parser.add_argument("--level", type=int, choices=(1, 2, 3), required=True)
    parser.add_argument("--pred", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    args = parser.parse_args(argv)
    pred = json.loads(args.pred.read_text(encoding="utf-8"))
    truth = _rows(args.truth)
    report = eval_depth(pred, truth) if args.level == 3 else eval_spec(pred, truth)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
