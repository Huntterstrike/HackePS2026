import argparse
import ast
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


COLCAR_SOURCE = "https://huggingface.co/beaunix/colcar-vision/resolve/e7339008e63e60891ad7d030735561072439a362"
DETECTORS = {"cardd": "car_damage_seg.onnx", "colcar": "car_defects_model.onnx"}
COLCAR_HASH = "8cd9bd96c22491ce5f09b7f5124259e11dd53cf52f8e8665f50d53584578042a"
# The scan only reads boxes from the damage detectors. A copy without the mask branch
# returns the same boxes in about a third less time.
BOXES = {"cardd": "car_damage_boxes.onnx", "colcar": "car_defects_boxes.onnx"}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def detector_weights(directory, detector):
    boxes = directory / BOXES[detector]
    return boxes if boxes.is_file() else directory / DETECTORS[detector]


def detection_only(source, target):
    """Writes a copy of a YOLO segmentation export that stops at boxes and class scores."""
    import numpy as np
    import onnx
    import onnxruntime as ort

    model = onnx.load(str(source))
    graph = model.graph
    head = next(node for node in graph.node if graph.output[0].name in node.output)
    if head.op_type != "Concat" or len(head.input) != 3 or len(graph.output) != 2:
        raise ValueError(f"{source.name} no té la sortida esperada d'un model de segmentació.")
    del head.input[2]  # mask coefficients; boxes and class scores come first
    del graph.output[1]  # mask prototypes

    needed = {graph.output[0].name}
    kept = []
    for node in reversed(graph.node):
        if needed.intersection(node.output):
            kept.append(node)
            needed.update(node.input)
    kept.reverse()
    weights = [item for item in graph.initializer if item.name in needed]
    del graph.node[:], graph.initializer[:], graph.value_info[:]
    graph.node.extend(kept)
    graph.initializer.extend(weights)

    labels = ast.literal_eval(next(item.value for item in model.metadata_props if item.key == "names"))
    channels = graph.output[0].type.tensor_type.shape.dim[1]
    channels.Clear()
    channels.dim_value = 4 + len(labels)

    with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
        draft = Path(temporary) / target.name
        onnx.save(model, str(draft))
        sample = np.random.default_rng(0).random((1, 3, 640, 640), dtype=np.float32)
        full, reduced = (
            ort.InferenceSession(str(path), providers=["CPUExecutionProvider"]).run(None, {graph.input[0].name: sample})[0]
            for path in (source, draft)
        )
        if not np.allclose(full[:, :4 + len(labels)], reduced, atol=1e-4):
            raise ValueError(f"La còpia reduïda de {source.name} no dona les mateixes deteccions.")
        draft.replace(target)


def fetch_models(directory, detector="cardd", slim=False):
    directory.mkdir(parents=True, exist_ok=True)
    boxes = directory / BOXES[detector]
    filenames = ("car_parts_seg.onnx", DETECTORS[detector])
    for filename in filenames:
        url, expected_digest = (COLCAR_SOURCE, COLCAR_HASH) if filename == DETECTORS["colcar"] else (
            MODEL_SOURCE, MODEL_HASHES[filename]
        )
        target = directory / filename
        if target.is_file() and sha256(target) == expected_digest:
            print(f"{filename}: verificat.")
            continue
        if filename == DETECTORS[detector]:
            if boxes.is_file() and not target.exists():
                continue  # a slim folder keeps only the reduced copy
            boxes.unlink(missing_ok=True)
        print(f"{filename}: descarregant...", flush=True)
        with tempfile.TemporaryDirectory(dir=directory) as temporary:
            download = Path(temporary) / filename
            with urlopen(f"{url}/{filename}", timeout=60) as response, download.open("wb") as stream:
                shutil.copyfileobj(response, stream)
            if sha256(download) != expected_digest:
                raise ValueError(f"El SHA-256 de {filename} no coincideix.")
            download.replace(target)
        print(f"{filename}: verificat.")

    source = directory / DETECTORS[detector]
    if not boxes.is_file():
        try:
            detection_only(source, boxes)
        except Exception as error:  # The full model gives the same detections, only slower.
            print(f"{boxes.name}: no s'ha pogut crear ({error}). Es farà servir {source.name}.")
            return
    print(f"{boxes.name}: a punt.")
    if slim:
        source.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="Descarrega i verifica els models ONNX del detector 360°.")
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    parser.add_argument("--detector", choices=DETECTORS, default="cardd")
    parser.add_argument("--slim", action="store_true",
                        help="Esborra el model complet un cop creada la còpia reduïda (imatges de desplegament).")
    args = parser.parse_args()
    try:
        fetch_models(args.models, args.detector, args.slim)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
