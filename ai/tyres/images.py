"""Abrir fotos de la app y del iPhone (HEIC) con la rotación EXIF aplicada."""

from pathlib import Path


def open_pil(image_path: str | Path):
    """Imagen PIL RGB con la rotación EXIF aplicada; acepta HEIC del iPhone."""
    from PIL import Image, ImageOps

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    return ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")


def load_image(image_path: str | Path):
    """BGR numpy (formato de OpenCV) con la rotación EXIF aplicada."""
    import numpy as np

    return np.ascontiguousarray(np.asarray(open_pil(image_path))[:, :, ::-1])
