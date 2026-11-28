"""Convierte las fotos HEIC del iPhone a JPG a resolución completa (con la rotación EXIF aplicada).

    .venv\\Scripts\\python.exe -m ai.tyres.tools.heic_to_jpg <carpeta_heic> data/raw/tyres/parking

Las fotos van a data/raw/ (ignorado por git): son de coches ajenos y no se publican.
"""

import sys
from pathlib import Path

import pillow_heif
from PIL import Image, ImageOps


def main(src: Path, dst: Path) -> None:
    pillow_heif.register_heif_opener()
    dst.mkdir(parents=True, exist_ok=True)
    for path in sorted(src.iterdir()):
        if path.suffix.lower() not in (".heic", ".heif"):
            continue
        image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        image.save(dst / f"{path.stem}.jpg", quality=92)
        print(f"{path.name} -> {image.size[0]}x{image.size[1]}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
