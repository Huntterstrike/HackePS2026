"""Informe PDF de Rodi Vision (docs/INFORME-PDF.md): la maqueta del informe de ejemplo de RODI
más la página de neumáticos y el QR al informe interactivo.

- `build_pdf(row)` monta el PDF de una inspección confirmada (descarga las fotos de los buckets).
- `ensure_pdf(row)` lo genera una vez, lo guarda en el bucket `reports` y apunta la ruta en `report.pdf_path`.
- `render_pdf(context, images)` solo dibuja: sirve para probar sin red.

ReportLab + Pillow, sin dependencias del sistema: funciona igual en Windows y en Cloud Run.
"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import reportlab
from PIL import Image, ImageDraw, ImageFont, ImageOps
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, CondPageBreak, Flowable, Frame, Image as PdfImage, KeepTogether, PageBreak, PageTemplate,
    Paragraph, Spacer, Table, TableStyle,
)

from backend.app import config
from backend.app.common import db, first
from backend.app.signing import sign
from backend.app.report_content import (
    COLOR_ES, DEPTH_ES, FINDING_ES, SIDEWALL_ES, STATUS_ES, TYRE_NAMES, bodywork_text, join_es, local_date, report_damages,
    undamaged_groups,
)

log = logging.getLogger("rodi.report_pdf")

PAGE_W, PAGE_H = A4
MARGIN_X = 20 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X

TEXT = colors.HexColor("#23282d")
MUTED = colors.HexColor("#6b7378")
FAINT = colors.HexColor("#b4bac0")
LINE = colors.HexColor("#d9dee2")
HEAD_BG = colors.HexColor("#f1f3f5")
OCHRE = colors.HexColor("#9a7400")
RED = colors.HexColor("#c0262d")
RODI_YELLOW = colors.HexColor("#f5c400")
TRAFFIC = {
    "ok": colors.HexColor("#1d9e75"),
    "plan": colors.HexColor("#ba7517"),
    "replace": colors.HexColor("#d85a30"),
    "illegal": colors.HexColor("#a32d2d"),
    "unknown": colors.HexColor("#5f5e5a"),
}
STATUS_COLOR = {"confirmed": RED, "pending": OCHRE}
ESTIMATED_ES = {  # depth.estimate.method: mm sin pie de rey
    "twi_photo": "Profundidad estimada por foto, sin medir con el pie de rey.",
    "parallax": "Profundidad estimada por vídeo, sin medir con el pie de rey.",
}
MARK_RGB = (200, 30, 40)
BLANK = "_" * 26
FOOTER = "Documento generado por Rodi Vision a partir del vídeo 360° y de la revisión de neumáticos."
CONFORMITY = (
    "El cliente declara haber revisado el vehículo junto al personal de Rodi Motor Services y está conforme "
    "con el estado descrito en este informe a la entrada en taller. Cualquier desperfecto no recogido aquí "
    "deberá indicarse en el apartado de observaciones antes de firmar."
)

# --- Tipografía ----------------------------------------------------------------------------
# Fira Sans (la del informe de ejemplo y la app) si está en backend/assets/fonts; si no, Vera,
# que viene con ReportLab.
FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
VERA_DIR = Path(reportlab.__file__).resolve().parent / "fonts"
FONT_FILES = [
    (FONT_DIR, "FiraSans-Regular.ttf", "FiraSans-SemiBold.ttf", "FiraSans-Italic.ttf"),
    (VERA_DIR, "Vera.ttf", "VeraBd.ttf", "VeraIt.ttf"),
]
FONT, FONT_BOLD, FONT_ITALIC = "RV", "RV-Bold", "RV-Italic"
_bold_font_path: Path | None = None


def register_fonts() -> None:
    global _bold_font_path
    if _bold_font_path:
        return
    for folder, regular, bold, italic in FONT_FILES:
        if all((folder / name).exists() for name in (regular, bold, italic)):
            pdfmetrics.registerFont(TTFont(FONT, str(folder / regular)))
            pdfmetrics.registerFont(TTFont(FONT_BOLD, str(folder / bold)))
            pdfmetrics.registerFont(TTFont(FONT_ITALIC, str(folder / italic)))
            pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD, italic=FONT_ITALIC, boldItalic=FONT_BOLD)
            _bold_font_path = folder / bold
            return
    raise RuntimeError("No hay ninguna fuente TTF disponible para el informe.")


def style(name: str, **kwargs) -> ParagraphStyle:
    base = {"fontName": FONT, "fontSize": 10.5, "leading": 14.5, "textColor": TEXT}
    return ParagraphStyle(name, **{**base, **kwargs})


def styles() -> dict:
    return {
        "title": style("title", fontName=FONT_BOLD, fontSize=23, leading=28),
        "subtitle": style("subtitle", fontSize=12.5, leading=16, textColor=MUTED),
        "h2": style("h2", fontName=FONT_BOLD, fontSize=13.5, leading=18, spaceAfter=4),
        "h1": style("h1", fontName=FONT_BOLD, fontSize=15, leading=20),
        "body": style("body"),
        "small": style("small", fontSize=8.5, leading=11.5, textColor=MUTED),
        "tiny": style("tiny", fontSize=7, leading=9, textColor=MUTED),
        "label": style("label", fontName=FONT_BOLD, fontSize=8.5, leading=11, textColor=MUTED),
        "value": style("value", fontSize=10.5, leading=13),
        "cell": style("cell", fontSize=10, leading=13),
        "cell_bold": style("cell_bold", fontName=FONT_BOLD, fontSize=10, leading=13),
        "head": style("head", fontName=FONT_BOLD, fontSize=9.5, leading=12),
        "damage_title": style("damage_title", fontName=FONT_BOLD, fontSize=13, leading=16.5),
        "headline": style("headline", fontName=FONT_BOLD, fontSize=13, leading=17),
        "card_title": style("card_title", fontName=FONT_BOLD, fontSize=11, leading=14),
        "card": style("card", fontSize=9, leading=12),
        "card_big": style("card_big", fontName=FONT_BOLD, fontSize=15, leading=18),
    }


def esc(value) -> str:
    return (str(value) if value is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def nice_plate(plate: str) -> str:
    """1543LBN → 1543 LBN, como en el informe de ejemplo."""
    return re.sub(r"^(\d{4})([A-Z]{3})$", r"\1 \2", plate or "")


def nice_date(iso: str | None) -> str | None:
    if not iso:
        return None
    year, month, day = iso.split("-")
    return f"{day}/{month}/{year}"


def mm_es(value) -> str:
    return f"{float(value):.1f}".replace(".", ",")


def km_es(value) -> str | None:
    return f"{int(value):,} km".replace(",", ".") if value is not None else None


# --- Imágenes ------------------------------------------------------------------------------

MAX_SOURCE_PX = 2400  # el PDF pinta a 1200 px como mucho; la ampliación del daño recorta de aquí


def open_image(data: bytes) -> Image.Image:
    """Abre la foto ya reducida: los flancos llegan a 24 MP y decodificarlos enteros tardaba ~0,3 s cada uno.
    Con `draft`, el JPEG se decodifica directamente a 1/2, 1/4 u 1/8 (las bbox son relativas, no cambian)."""
    with Image.open(BytesIO(data)) as source:
        source.draft("RGB", (MAX_SOURCE_PX, MAX_SOURCE_PX))
        image = ImageOps.exif_transpose(source).convert("RGB")
    image.thumbnail((MAX_SOURCE_PX, MAX_SOURCE_PX))
    return image


def pil_font(size: int):
    try:
        return ImageFont.truetype(str(_bold_font_path), size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def ellipse_box(bbox, width: int, height: int, pad: float):
    x, y, w, h = bbox
    cx, cy = (x + w / 2) * width, (y + h / 2) * height
    rx = max(w * width * 0.68, pad) + pad * 0.5
    ry = max(h * height * 0.68, pad) + pad * 0.5
    return cx, cy, rx, ry


def draw_mark(image: Image.Image, cx: float, cy: float, rx: float, ry: float, number: int) -> None:
    """Elipse roja y marcador numerado, como en el informe de ejemplo."""
    draw = ImageDraw.Draw(image)
    side = min(image.size)
    stroke = max(3, round(side * 0.009))
    draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], outline=MARK_RGB, width=stroke)
    radius = max(12, round(side * 0.034))
    mx, my = cx + rx * 0.72, cy - ry * 0.72
    draw.ellipse([mx - radius, my - radius, mx + radius, my + radius], fill=MARK_RGB, outline="white",
                 width=max(2, stroke // 2))
    font = pil_font(round(radius * 1.25))
    draw.text((mx, my), str(number), fill="white", font=font, anchor="mm")


def overview_image(image: Image.Image, bbox, number: int) -> Image.Image:
    marked = image.copy()
    width, height = marked.size
    draw_mark(marked, *ellipse_box(bbox, width, height, min(width, height) * 0.03), number)
    return marked


def zoom_image(image: Image.Image, bbox, number: int) -> Image.Image:
    """Ampliación 4:3 alrededor del daño, con la misma elipse."""
    width, height = image.size
    x, y, w, h = bbox
    cx, cy = (x + w / 2) * width, (y + h / 2) * height
    crop_h = min(height, max(h * height * 2.4, w * width * 1.8 / (4 / 3), min(width, height) * 0.3))
    crop_w = min(width, crop_h * 4 / 3)
    crop_h = min(crop_h, crop_w * 3 / 4)
    left = min(max(cx - crop_w / 2, 0), width - crop_w)
    top = min(max(cy - crop_h / 2, 0), height - crop_h)
    zoom = image.crop((round(left), round(top), round(left + crop_w), round(top + crop_h)))
    scale = 1000 / zoom.width
    zoom = zoom.resize((1000, max(1, round(zoom.height * scale))), Image.LANCZOS)
    local = [(x * width - left) * scale / zoom.width, (y * height - top) * scale / zoom.height,
             w * width * scale / zoom.width, h * height * scale / zoom.height]
    draw_mark(zoom, *ellipse_box(local, zoom.width, zoom.height, min(zoom.size) * 0.04), number)
    return zoom


def pdf_image(image: Image.Image, max_w: float, max_h: float, max_px: int = 1200) -> PdfImage:
    """Imagen reescalada a JPEG para que el PDF pese poco, encajada en max_w × max_h."""
    image = image.copy()
    image.thumbnail((max_px, max_px))
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=80, optimize=True)
    buffer.seek(0)
    ratio = min(max_w / image.width, max_h / image.height)
    return PdfImage(buffer, width=image.width * ratio, height=image.height * ratio)


class Placeholder(Flowable):
    def __init__(self, width, height, text):
        super().__init__()
        self.width, self.height, self.text = width, height, text

    def draw(self):
        self.canv.setStrokeColor(LINE)
        self.canv.setFillColor(HEAD_BG)
        self.canv.rect(0, 0, self.width, self.height, fill=1)
        self.canv.setFillColor(MUTED)
        self.canv.setFont(FONT, 8)
        self.canv.drawCentredString(self.width / 2, self.height / 2, self.text)


class Rule(Flowable):
    """Barra amarilla de RODI bajo el título."""

    def __init__(self, width, height, color):
        super().__init__()
        self.width, self.height, self.color = width, height, color

    def draw(self):
        self.canv.setFillColor(self.color)
        self.canv.rect(0, 0, self.width, self.height, stroke=0, fill=1)


def checkbox(size=4.2 * mm) -> Drawing:
    drawing = Drawing(size, size)
    drawing.add(Rect(0, 0, size, size, strokeColor=TEXT, strokeWidth=0.8, fillColor=None))
    return drawing


def qr_code(url: str, size: float) -> Drawing:
    widget = QrCodeWidget(url, barLevel="M")
    x1, y1, x2, y2 = widget.getBounds()
    drawing = Drawing(size, size, transform=[size / (x2 - x1), 0, 0, size / (y2 - y1), 0, 0])
    drawing.add(widget)
    return drawing


# --- Datos ---------------------------------------------------------------------------------

def pdf_context(row: dict) -> dict:
    """Todo lo que pinta el PDF, a partir de la inspección confirmada y su informe congelado.

    Los informes congelados antes del PDF no traen los campos nuevos: se calculan aquí.
    """
    report = row.get("report") or {}
    vehicle = {}
    if row.get("vehicle_id"):
        vehicle = first(
            db().table("vehicles").select("make,model,color,year,owner_name").eq("id", row["vehicle_id"]).execute().data
        ) or {}
    frozen = report.get("undamaged_groups") is not None
    damages = report.get("damages") if frozen else report_damages(row.get("damages") or [])
    conditions = report.get("conditions") if frozen else (row.get("conditions") or {})
    video_status = report.get("video_analysis_status") or ((row.get("video") or {}).get("analysis_status"))
    summary = report.get("summary") or {}
    centre = report.get("centre")
    if not centre and (row.get("technician") or {}).get("id"):
        tech = first(db().table("technicians").select("workshop").eq("id", row["technician"]["id"]).execute().data)
        centre = (tech or {}).get("workshop")
    report_vehicle = report.get("vehicle") or {}
    return {
        "plate": row["plate"],
        "date": report.get("date") or local_date(row.get("confirmed_at")),
        "order_number": report.get("order_number") or row.get("order_number"),
        "make": report_vehicle.get("make") or vehicle.get("make"),
        "model": report_vehicle.get("model") or vehicle.get("model"),
        "color": report_vehicle.get("color") or vehicle.get("color"),
        "year": report_vehicle.get("year") or vehicle.get("year"),
        "odometer_km": report.get("odometer_km", row.get("odometer_km")),
        "customer": vehicle.get("owner_name"),
        "centre": centre,
        "technician": (report.get("technician") or {}).get("name") or (row.get("technician") or {}).get("name"),
        "wet": bool((conditions or {}).get("wet")),
        "damages": damages,
        "undamaged": report.get("undamaged_groups") if frozen else undamaged_groups(damages),
        "bodywork_text": summary.get("bodywork_text")
        or bodywork_text(damages, bool((conditions or {}).get("wet")), video_status),
        "headline": summary.get("headline"),
        "worst": summary.get("worst_tyre_status") or "unknown",
        "tyres": report.get("tyres") or [],
        "public_url": f"{config.PUBLIC_BASE_URL}/r/{row['report_token']}" if row.get("report_token") else None,
    }


def download(bucket: str, path: str | None, quiet: bool = False) -> Image.Image | None:
    if not path:
        return None
    try:
        return open_image(db().storage.from_(bucket).download(path))
    except Exception:  # noqa: BLE001 — una foto que falta no impide el informe
        if not quiet:
            log.warning("No se pudo descargar %s/%s", bucket, path)
        return None


THUMB_PX = 1200


def thumb_path(path: str) -> str:
    """Miniatura del flanco para el PDF, junto a la foto: `…/sidewall-abcd.jpg` → `…/sidewall-abcd-pdf.jpg`."""
    return path.rsplit(".", 1)[0] + "-pdf.jpg"


def save_thumbnail(path: str, data: bytes) -> None:
    """Tarea en segundo plano al subir el flanco: guarda una copia de 1200 px (~150 KB en vez de ~7 MB)
    para que el PDF no descargue las fotos de 24 MP. Si falla, el PDF usa la original."""
    try:
        image = open_image(data)
        image.thumbnail((THUMB_PX, THUMB_PX))
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=85, optimize=True)
        db().storage.from_(config.TYRE_BUCKET).upload(
            thumb_path(path), buffer.getvalue(), {"content-type": "image/jpeg", "upsert": "true"})
    except Exception:  # noqa: BLE001
        log.warning("No se pudo guardar la miniatura de %s", path)


def sidewall_image(path: str) -> Image.Image | None:
    return download(config.TYRE_BUCKET, thumb_path(path), quiet=True) or download(config.TYRE_BUCKET, path)


# Pool fijo: cada hilo conserva su cliente de Supabase (db.get_client es por hilo) y su conexión abierta.
DOWNLOADS = ThreadPoolExecutor(max_workers=6, thread_name_prefix="pdf-download")


def collect_images(row: dict, context: dict) -> dict:
    """Portada, fotograma de cada daño (con su bbox) y foto del flanco de cada rueda.

    Las descargas van en paralelo (6 hilos)."""
    by_id = {damage.get("id"): damage for damage in row.get("damages") or []}
    images = {"damages": {}, "sidewalls": {}, "cover": None}
    wanted = {}  # clave -> (bucket, ruta)
    bboxes = {}
    for damage in context["damages"]:
        views = (by_id.get(damage.get("id")) or {}).get("evidence_views") or []
        view = next((item for item in views if item.get("storage_path")), None)
        if view:
            wanted[("damage", damage["n"])] = (config.WALKAROUND_BUCKET, view["storage_path"])
            bboxes[damage["n"]] = view.get("bbox") or [0.4, 0.4, 0.2, 0.2]
    cover = ((row.get("video") or {}).get("cover") or {}).get("storage_path")
    if cover:
        wanted[("cover", None)] = (config.WALKAROUND_BUCKET, cover)
    photos = (
        db().table("inspection_photos").select("code,image_path").eq("inspection_id", row["id"])
        .eq("view", "sidewall").execute().data
    )
    for photo in photos:
        wanted[("sidewall", photo["code"])] = ("sidewall", photo["image_path"])

    def fetch(item):
        bucket, path = item
        return sidewall_image(path) if bucket == "sidewall" else download(bucket, path)

    loaded = dict(zip(wanted, DOWNLOADS.map(fetch, wanted.values())))
    first_frame = None
    for damage in context["damages"]:  # en el orden del informe: la portada por defecto es el primer daño
        frame = loaded.get(("damage", damage["n"]))
        if frame is not None:
            images["damages"][damage["n"]] = (frame, bboxes[damage["n"]])
            first_frame = first_frame or frame
    images["cover"] = loaded.get(("cover", None)) if cover else first_frame
    for (kind, code), image in loaded.items():
        if kind == "sidewall" and image is not None:
            images["sidewalls"][code] = image
    return images


# --- Maqueta -------------------------------------------------------------------------------

def value_or_blank(value, st) -> Paragraph:
    if value in (None, ""):
        return Paragraph(f'<font color="{FAINT.hexval()}">{BLANK}</font>', st["value"])
    return Paragraph(esc(value), st["value"])


def data_table(ctx: dict, st: dict) -> Table:
    vehicle = " ".join(part for part in (ctx["make"], ctx["model"]) if part)
    if vehicle and ctx.get("year"):
        vehicle += f" ({ctx['year']})"
    color = COLOR_ES.get(ctx["color"] or "", ctx["color"])
    rows = [
        ("Matrícula", nice_plate(ctx["plate"]), "Fecha del informe", nice_date(ctx["date"])),
        ("Vehículo", vehicle, "Nº de orden", ctx["order_number"]),
        ("Color", color, "Kilómetros", km_es(ctx["odometer_km"])),
        ("Cliente", ctx["customer"], "Centro", ctx["centre"]),
    ]
    data = [[Paragraph(a, st["label"]), value_or_blank(b, st), Paragraph(c, st["label"]), value_or_blank(d, st)]
            for a, b, c, d in rows]
    table = Table(data, colWidths=[24 * mm, 61 * mm, 27 * mm, 58 * mm])
    table.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.6, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
    ]))
    return table


def damages_table(ctx: dict, st: dict, width: float) -> Table:
    data = [[Paragraph("Nº", st["head"]), Paragraph("Zona", st["head"]), Paragraph("Estado", st["head"])]]
    for damage in ctx["damages"]:
        color = STATUS_COLOR.get(damage["status"], TEXT).hexval()
        data.append([
            Paragraph(str(damage["n"]), st["cell_bold"]),
            Paragraph(esc(damage["zone"]), st["cell"]),
            Paragraph(f'<font color="{color}">{STATUS_ES.get(damage["status"], "")}</font>', st["cell"]),
        ])
    table = Table(data, colWidths=[11 * mm, width - 45 * mm, 34 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("LINEBELOW", (0, 0), (-1, -1), 0.6, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return table


def summary_page(ctx: dict, images: dict, st: dict) -> list:
    left_w, right_w = 112 * mm, CONTENT_W - 112 * mm - 4 * mm
    left = [Paragraph("Resumen", st["h2"]), Paragraph(esc(ctx["bodywork_text"]), st["body"]), Spacer(1, 4 * mm)]
    if ctx["damages"]:
        left += [damages_table(ctx, st, left_w), Spacer(1, 3 * mm)]
    notes = []
    if ctx["undamaged"]:
        notes.append(f"Sin daños apreciables en: {join_es(ctx['undamaged'])}.")
    if ctx["wet"]:
        notes.append("Inspección realizada con el vehículo mojado.")
    if notes:
        left.append(Paragraph("<br/>".join(esc(note) for note in notes), st["small"]))
    if ctx["headline"]:
        left += [Spacer(1, 5 * mm), Paragraph(
            f'<b>Neumáticos:</b> <font color="{TRAFFIC.get(ctx["worst"], TEXT).hexval()}">{esc(ctx["headline"])}</font>'
            " (detalle en la página 2).", st["body"])]

    right = []
    if images.get("cover") is not None:
        right.append(pdf_image(images["cover"], right_w, 92 * mm))
    else:
        right.append(Placeholder(right_w, 60 * mm, "Sin foto de portada"))
    if ctx["public_url"]:
        right += [Spacer(1, 5 * mm), qr_code(ctx["public_url"], 27 * mm),
                  Paragraph("<b>Informe interactivo</b>", style("qr", fontSize=8.5, leading=11, textColor=TEXT)),
                  Paragraph("Escanea el código o abre el enlace para verlo en el móvil:", st["tiny"]),
                  Paragraph(f'<link href="{esc(ctx["public_url"])}" color="#185fa5">'
                            f'{esc(ctx["public_url"].split("://", 1)[-1])}</link>', st["tiny"])]

    layout = Table([[left, right]], colWidths=[left_w + 4 * mm, right_w])
    layout.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, 0), 4 * mm),
        ("RIGHTPADDING", (1, 0), (1, 0), 0),
    ]))
    return [
        Paragraph("Informe Rodi Vision", st["title"]),
        Spacer(1, 1.5 * mm),
        Rule(18 * mm, 1.6 * mm, RODI_YELLOW),
        Spacer(1, 2.5 * mm),
        Paragraph("Estado del vehículo a la entrada en taller · carrocería y neumáticos", st["subtitle"]),
        Spacer(1, 7 * mm),
        data_table(ctx, st),
        Spacer(1, 9 * mm),
        layout,
    ]


def tyre_card(tyre: dict | None, code: str, image, st: dict, width: float) -> Table:
    depth = (tyre or {}).get("depth") or {}
    status = depth.get("status", "unknown")
    color = TRAFFIC.get(status, TRAFFIC["unknown"])
    spec = (tyre or {}).get("spec") or {}
    sidewall = (tyre or {}).get("sidewall_condition") or {}
    text = [
        Paragraph(TYRE_NAMES[code], st["card_title"]),
        Paragraph(f'<font color="{color.hexval()}"><b>{DEPTH_ES.get(status, status)}</b></font>', st["card"]),
        Spacer(1, 2 * mm),
    ]
    if depth.get("min_mm") is not None:
        text += [
            Paragraph(f"{mm_es(depth['min_mm'])} mm", st["card_big"]),
            Paragraph(
                f"Interior {mm_es(depth['inner_mm'])} · centro {mm_es(depth['center_mm'])} · "
                f"exterior {mm_es(depth['outer_mm'])} mm", st["card"]),
        ]
        # Sin pie de rey los mm son una estimación (foto del testigo o vídeo): el cliente lo tiene que saber.
        method = (depth.get("estimate") or {}).get("method")
        if method in ESTIMATED_ES:
            text.append(Paragraph(ESTIMATED_ES[method], st["card"]))
    else:
        text.append(Paragraph("Profundidad sin medir", st["card"]))
    size = " · ".join(part for part in (spec.get("raw_text"), " ".join(
        p for p in (spec.get("brand"), spec.get("model")) if p)) if part)
    text += [Spacer(1, 1.5 * mm), Paragraph(f"<b>Medida:</b> {esc(size) if size else 'no leída'}", st["card"])]
    dot = spec.get("dot") or {}
    if dot.get("week") and dot.get("year"):
        age = f" ({dot['age_years']} años)" if dot.get("age_years") is not None else ""
        dot_text = f"{int(dot['week']):02d}/{dot['year']}{age}"
    else:
        dot_text = "sin confirmar"
    text.append(Paragraph(f"<b>DOT:</b> {esc(dot_text)}", st["card"]))
    if sidewall:
        findings = [f"{FINDING_ES.get(f.get('type'), 'marca')}" + (f" ({esc(f['description'])})" if f.get("description") else "")
                    for f in sidewall.get("findings") or []]
        line = SIDEWALL_ES.get(sidewall.get("status"), "Flanco")
        if findings:
            line += ": " + "; ".join(findings)
        text.append(Paragraph(esc(line) if not findings else line, st["card"]))
    thumb_w = 27 * mm
    thumb = pdf_image(image, thumb_w, 30 * mm, max_px=500) if image is not None else Placeholder(thumb_w, 20 * mm, "Sin foto")
    card = Table([[text, thumb]], colWidths=[width - thumb_w - 8 * mm, thumb_w + 2 * mm])
    card.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LINEBEFORE", (0, 0), (0, -1), 3.5, color),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (0, 0), 8),
    ]))
    return card


def tyres_page(ctx: dict, images: dict, st: dict) -> list:
    tyres = {tyre["code"]: tyre for tyre in ctx["tyres"]}
    card_w = (CONTENT_W - 6 * mm) / 2
    grid = Table(
        [[tyre_card(tyres.get(code), code, images["sidewalls"].get(code), st, card_w) for code in row]
         for row in (("di", "dd"), ("ti", "td"))],
        colWidths=[card_w + 3 * mm, card_w + 3 * mm],
    )
    grid.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4 * mm),
    ]))
    headline = ctx["headline"] or "Revisión de neumáticos incompleta"
    return [
        PageBreak(),
        Paragraph("Estado de los neumáticos", st["h1"]),
        Spacer(1, 3 * mm),
        Paragraph(f'<font color="{TRAFFIC.get(ctx["worst"], TEXT).hexval()}">{esc(headline)}</font>', st["headline"]),
        Spacer(1, 1.5 * mm),
        Paragraph("Vista desde arriba: delante, las ruedas delanteras. Profundidad medida con pie de rey en tres zonas "
                  "del dibujo; medida, DOT y flanco leídos de la foto del flanco.", st["small"]),
        Spacer(1, 6 * mm),
        grid,
        Spacer(1, 2 * mm),
        Paragraph("Semáforo de la profundidad mínima: menos de 1,6 mm, por debajo del mínimo legal · menos de 3 mm, "
                  "cambiar · menos de 4 mm, planificar el cambio · desde 4 mm, bien.", st["small"]),
    ]


def damages_pages(ctx: dict, images: dict, st: dict) -> list:
    if not ctx["damages"]:
        return []
    flow = [PageBreak(), Paragraph("Detalle de los desperfectos", st["h1"]), Spacer(1, 6 * mm)]
    for damage in ctx["damages"]:
        color = STATUS_COLOR.get(damage["status"], TEXT).hexval()
        text = [
            Paragraph(f'<font color="{RED.hexval()}">{damage["n"]}</font> {esc(damage["zone"])}', st["damage_title"]),
            Spacer(1, 2 * mm),
            Paragraph(esc(damage["description"]), st["body"]),
            Spacer(1, 3 * mm),
            Paragraph(f'<b>Estado:</b> <font color="{color}"><b>{STATUS_ES.get(damage["status"], "")}</b></font>',
                      st["cell"]),
            Spacer(1, 3 * mm),
        ]
        if damage["n"] in images["damages"]:
            frame, bbox = images["damages"][damage["n"]]
            overview = pdf_image(overview_image(frame, bbox, damage["n"]), 44 * mm, 78 * mm)
            zoom = pdf_image(zoom_image(frame, bbox, damage["n"]), 72 * mm, 60 * mm)
            text.append(Paragraph("Izquierda: vista general. Derecha: ampliación de la zona.", st["small"]))
        else:
            overview = Placeholder(44 * mm, 60 * mm, "Sin imagen")
            zoom = Placeholder(72 * mm, 54 * mm, "Sin imagen")
        row = Table([[overview, zoom, text]], colWidths=[48 * mm, 76 * mm, CONTENT_W - 124 * mm])
        row.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (1, 0), 4 * mm),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5 * mm),
            ("LINEBELOW", (0, 0), (-1, -1), 0.6, LINE),
        ]))
        flow += [CondPageBreak(85 * mm), KeepTogether([row, Spacer(1, 5 * mm)])]
    return flow


def signature_box(title: str, name: str | None, date: str | None, st: dict, width: float) -> Table:
    def cell(label, value=None):
        return [Paragraph(label, st["label"]), Paragraph(esc(value), st["value"]) if value else Spacer(1, 1)]

    data = [[Paragraph(title, st["head"])], [cell("Nombre y apellidos", name)], [cell("DNI / NIE")],
            [cell("Fecha", nice_date(date))], [cell("Firma")]]
    box = Table(data, colWidths=[width], rowHeights=[8 * mm, 17 * mm, 17 * mm, 17 * mm, 40 * mm])
    box.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LINEBELOW", (0, 0), (-1, -2), 0.6, LINE),
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
    ]))
    return box


def conformity_page(ctx: dict, st: dict) -> list:
    options = Table([[checkbox(), Paragraph("Conforme con el informe", st["body"])],
                     [checkbox(), Paragraph("Conforme con observaciones (indicadas abajo)", st["body"])]],
                    colWidths=[9 * mm, CONTENT_W - 9 * mm])
    options.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    lines = Table([[""]] * 4, colWidths=[CONTENT_W], rowHeights=[9.5 * mm] * 4)
    lines.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.6, LINE)]))
    box_w = (CONTENT_W - 6 * mm) / 2
    boxes = Table([[signature_box("Cliente", ctx["customer"], ctx["date"], st, box_w),
                    signature_box("Recepción · Rodi Motor Services", ctx["technician"], ctx["date"], st, box_w)]],
                  colWidths=[box_w + 6 * mm, box_w])
    boxes.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return [
        PageBreak(),
        Paragraph("Conformidad del cliente", st["h1"]),
        Spacer(1, 4 * mm),
        Paragraph(CONFORMITY, st["body"]),
        Spacer(1, 5 * mm),
        options,
        Spacer(1, 4 * mm),
        Paragraph("Observaciones", st["label"]),
        lines,
        Spacer(1, 10 * mm),
        boxes,
    ]


def render_pdf(ctx: dict, images: dict) -> bytes:
    register_fonts()
    st = styles()
    buffer = BytesIO()
    plate = nice_plate(ctx["plate"])

    def decorate(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT_BOLD, 9)
        canvas.setFillColor(TEXT)
        canvas.drawString(MARGIN_X, PAGE_H - 15 * mm, "RODI MOTOR SERVICES")
        canvas.setFont(FONT, 9)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 15 * mm, f"Rodi Vision · Informe de entrada · {plate}")
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        canvas.line(MARGIN_X, PAGE_H - 18 * mm, PAGE_W - MARGIN_X, PAGE_H - 18 * mm)
        canvas.line(MARGIN_X, 17 * mm, PAGE_W - MARGIN_X, 17 * mm)
        canvas.setFont(FONT, 8)
        canvas.drawString(MARGIN_X, 12 * mm, FOOTER)
        canvas.drawRightString(PAGE_W - MARGIN_X, 12 * mm, f"Página {doc.page}")
        canvas.restoreState()

    doc = BaseDocTemplate(
        buffer, pagesize=A4, title=f"Informe Rodi Vision · {plate}", author="Rodi Vision · RODI Motor Services",
        subject="Informe de inspección de entrada", leftMargin=MARGIN_X, rightMargin=MARGIN_X,
        topMargin=26 * mm, bottomMargin=24 * mm,
    )
    frame = Frame(MARGIN_X, 24 * mm, CONTENT_W, PAGE_H - 50 * mm, leftPadding=0, rightPadding=0, topPadding=0,
                  bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=decorate)])
    story = summary_page(ctx, images, st) + tyres_page(ctx, images, st) + damages_pages(ctx, images, st) \
        + conformity_page(ctx, st)
    doc.build(story)
    return buffer.getvalue()


def build_pdf(row: dict) -> bytes:
    register_fonts()
    context = pdf_context(row)
    return render_pdf(context, collect_images(row, context))


# --- Almacenamiento ------------------------------------------------------------------------

def pdf_filename(row: dict) -> str:
    date = (row.get("report") or {}).get("date") or local_date(row.get("confirmed_at")) or "informe"
    return f"Informe-RodiVision-{row['plate']}-{date}.pdf"


def reports_bucket():
    return db().storage.from_(config.REPORTS_BUCKET)


def ensure_pdf(row: dict, force: bool = False) -> tuple[str, bytes]:
    """Devuelve (ruta, bytes) del PDF de una inspección confirmada; lo genera y sube si no existe."""
    report = row.get("report") or {}
    path = report.get("pdf_path")
    # Un PDF hecho con otra URL pública (p. ej. el QR a localhost de antes del despliegue) se rehace.
    if path and not force and report.get("pdf_base_url") == config.PUBLIC_BASE_URL:
        try:
            return path, reports_bucket().download(path)
        except Exception:  # noqa: BLE001 — se borró del bucket: se vuelve a generar
            log.warning("PDF %s no encontrado, se regenera", path)
    data = build_pdf(row)
    path = f"{row['plate']}/{row['id']}/{pdf_filename(row)}"
    reports_bucket().upload(path, data, {"content-type": "application/pdf", "upsert": "true"})
    report = {**report, "pdf_path": path, "pdf_base_url": config.PUBLIC_BASE_URL}
    db().table("inspections").update({"report": report}).eq("id", row["id"]).execute()
    row["report"] = report
    return path, data


def signed_pdf_url(path: str | None) -> str | None:
    if not path:
        return None
    try:
        return sign(config.REPORTS_BUCKET, path, config.PDF_URL_TTL)
    except Exception:  # noqa: BLE001
        log.warning("No se pudo firmar la URL de %s", path)
        return None


def pdf_url(row: dict) -> str | None:
    return signed_pdf_url((row.get("report") or {}).get("pdf_path"))


def generate_pdf_task(inspection_id: str) -> None:
    """Tarea en segundo plano tras confirmar sin enviar: deja el PDF listo para descargarlo."""
    try:
        row = first(db().table("inspections").select("*").eq("id", inspection_id).execute().data)
        if row and row["status"] == "confirmed":
            ensure_pdf(row)
    except Exception:  # noqa: BLE001
        log.exception("No se pudo generar el PDF de %s", inspection_id)
