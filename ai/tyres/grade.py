"""Script de corrección de los niveles 1–3: recibe entradas y escribe un JSON por elemento.

    python -m ai.tyres.grade --level 1 --input codes.txt --output out_l1.json
    python -m ai.tyres.grade --level 2 --input sidewalls/ --output out_l2.json
    python -m ai.tyres.grade --level 3 --input treads/    --output out_l3.json

Nivel 1, formatos de entrada:
  .txt  una línea por código; opcionalmente "id<TAB>código" o "id;código"
  .json lista de textos, lista de {"id", "text"} o diccionario {id: texto}
  .csv  columnas id,text (o code)
Nivel 2: carpeta de imágenes (un elemento por imagen) o una sola imagen. Lee con Gemini y confirma
  el DOT con PaddleOCR (`--reader paddleocr` para usar solo PaddleOCR). Gemini necesita
  GEMINI_API_KEY en el entorno o en el .env local; sin ella, PaddleOCR completo.
Nivel 3: carpeta con subcarpetas (un neumático por subcarpeta, 1–3 fotos) o imágenes sueltas.

Nunca aborta: si un elemento falla, sale con los campos a null y el error en `warnings`.
"""

import argparse
import csv
import json
import sys
import traceback
from pathlib import Path

from .code_parser import parse_code
from .models import TyreSpec
from .tread import TreadDepth, measure_tread

READERS = ("auto", "paddleocr")


def read_level2(image: Path, reader: str = "auto") -> TyreSpec:
    """Nivel 2 con la misma lectura que el worker.

    auto: Gemini lee la medida (~3 s) y PaddleOCR confirma el DOT en su recorte; si Gemini no
    responde o no hay clave, PaddleOCR completo. paddleocr: solo PaddleOCR (~2 min por foto)."""
    if reader == "paddleocr":
        from .sidewall import read_sidewall

        return read_sidewall(image)
    from .sidewall_ai import analyze_sidewall

    return analyze_sidewall(image).spec

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}


def load_codes(path: Path) -> list[tuple[str, str]]:
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8-sig")
    if suffix == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            return [(str(key), str(value)) for key, value in data.items()]
        items = []
        for index, item in enumerate(data, 1):
            if isinstance(item, dict):
                code = item.get("text") or item.get("code") or item.get("raw_text") or ""
                items.append((str(item.get("id", index)), str(code)))
            else:
                items.append((str(index), str(item)))
        return items
    if suffix == ".csv":
        rows = list(csv.DictReader(text.splitlines()))
        return [
            (str(row.get("id") or index), row.get("text") or row.get("code") or "")
            for index, row in enumerate(rows, 1)
        ]
    items = []
    for index, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        for separator in ("\t", ";"):
            if separator in line:
                item_id, code = line.split(separator, 1)
                items.append((item_id.strip(), code.strip()))
                break
        else:
            items.append((str(index), line.strip()))
    return items


def images_in(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(p for p in path.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS)


def tread_items(path: Path) -> list[tuple[str, list[Path]]]:
    if path.is_file():
        return [(path.name, [path])]
    folders = sorted(p for p in path.iterdir() if p.is_dir())
    if folders:
        return [(folder.name, images_in(folder)) for folder in folders]
    return [(image.name, [image]) for image in images_in(path)]


def safe(make_row, item_id: str, empty_row):
    try:
        return make_row()
    except Exception as exc:  # noqa: BLE001 — un elemento roto no puede tumbar la corrección
        traceback.print_exc(file=sys.stderr)
        row = empty_row(item_id)
        row["warnings"] = [f"error: {type(exc).__name__}: {exc}"]
        return row


def grade(level: int, input_path: Path, reader: str = "auto") -> list[dict]:
    if level == 1:
        return [
            safe(lambda c=code, i=item_id: parse_code(c).grade_row(i), item_id, TyreSpec().grade_row)
            for item_id, code in load_codes(input_path)
        ]
    if level == 2:
        return [
            safe(lambda p=image: read_level2(p, reader).grade_row(p.name), image.name, TyreSpec().grade_row)
            for image in images_in(input_path)
        ]
    if level == 3:
        return [
            safe(lambda p=paths, i=item_id: measure_tread(p).grade_row(i), item_id, TreadDepth().grade_row)
            for item_id, paths in tread_items(input_path)
        ]
    raise ValueError(f"Nivel no válido: {level}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Script de corrección Rodi Vision (niveles 1–3)")
    parser.add_argument("--level", type=int, choices=(1, 2, 3), required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="fichero JSON; si se omite, se imprime")
    parser.add_argument("--reader", choices=READERS, default="auto",
                        help="nivel 2: auto (Gemini + PaddleOCR para el DOT) o solo paddleocr")
    args = parser.parse_args(argv)

    if not args.input.exists():
        parser.error(f"No existe la entrada: {args.input}")
    results = grade(args.level, args.input, args.reader)
    payload = json.dumps(results, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
        print(f"{len(results)} elementos -> {args.output}", file=sys.stderr)
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
