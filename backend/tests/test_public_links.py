"""Enlaces del cliente al informe interactivo: nunca a localhost en la nube, y el PDF con el enlace escrito."""

import importlib
from unittest.mock import MagicMock, patch

from backend.app import config, report_pdf

URL = "https://rodi-vision.web.app/r/tok123"


def test_en_cloud_run_sin_variable_usa_la_web_de_produccion(monkeypatch):
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: None)  # sin el .env local
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    try:
        monkeypatch.setenv("K_SERVICE", "rodi-api")
        assert importlib.reload(config).PUBLIC_BASE_URL == "https://rodi-vision.web.app"
        monkeypatch.delenv("K_SERVICE")
        assert importlib.reload(config).PUBLIC_BASE_URL == "http://localhost:5173"
        monkeypatch.setenv("PUBLIC_BASE_URL", "https://otra.example/")
        assert importlib.reload(config).PUBLIC_BASE_URL == "https://otra.example"
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def context():
    return {"plate": "1234ABC", "date": "2026-11-29", "order_number": None, "make": "SEAT", "model": "León",
            "color": None, "year": 2019, "odometer_km": 45000, "customer": "Laura", "centre": None,
            "technician": "Marc", "wet": False, "damages": [], "undamaged": [], "bodywork_text": "Sin daños.",
            "headline": "Todo bien", "worst": "ok", "tyres": [], "public_url": URL}


def test_el_pdf_lleva_el_enlace_al_informe_ademas_del_qr():
    report_pdf.register_fonts()
    data = report_pdf.render_pdf(context(), {"damages": {}, "sidewalls": {}, "cover": None})
    assert data.startswith(b"%PDF") and URL.encode() in data


def test_un_pdf_hecho_con_otra_url_publica_se_rehace(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://rodi-vision.web.app")
    bucket = MagicMock()
    bucket.download.return_value = b"viejo"
    row = {"id": "i1", "plate": "1234ABC", "confirmed_at": None,
           "report": {"pdf_path": "1234ABC/i1/a.pdf", "pdf_base_url": "http://localhost:5173"}}
    with patch.object(report_pdf, "reports_bucket", return_value=bucket), \
            patch.object(report_pdf, "build_pdf", return_value=b"nuevo"), patch.object(report_pdf, "db"):
        _, data = report_pdf.ensure_pdf(row)
        assert data == b"nuevo" and row["report"]["pdf_base_url"] == "https://rodi-vision.web.app"
        _, data = report_pdf.ensure_pdf(row)  # ya hecho con la URL buena: se reutiliza
    assert data == b"viejo"
