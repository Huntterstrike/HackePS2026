import argparse
import hashlib
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen


DEFAULT_MODELS = Path("data/raw/vehicle360/models")
REVISION = "50bcc7ecc01ae2a572a85b8f62c13844e9ff64d1"
MODEL_SOURCE = f"https://huggingface.co/tommy33355/damagelens-onnx/resolve/{REVISION}"
MODEL_HASHES = {
    "car_damage_seg.onnx": "74d589b389abea1d78d5243a01b9e3acef8c599099c9e02f321b81c000372034",
    "car_parts_seg.onnx": "aea07464e059d820b2a459ef0a4289bdbaf3ef7eb8da6d3af3a5fe3fda6fb1ad",
}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch_models(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for filename, expected_digest in MODEL_HASHES.items():
        target = directory / filename
        if target.is_file() and sha256(target) == expected_digest:
            print(f"{filename}: verificat.")
            continue
        print(f"{filename}: descarregant...", flush=True)
        with tempfile.TemporaryDirectory(dir=directory) as temporary:
            download = Path(temporary) / filename
            with urlopen(f"{MODEL_SOURCE}/{filename}", timeout=60) as response, download.open("wb") as stream:
                shutil.copyfileobj(response, stream)
            if sha256(download) != expected_digest:
                raise ValueError(f"El SHA-256 de {filename} no coincideix.")
            download.replace(target)
        print(f"{filename}: verificat.")


def main():
    parser = argparse.ArgumentParser(description="Descarrega i verifica els models ONNX del detector 360°.")
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    args = parser.parse_args()
    try:
        fetch_models(args.models)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
