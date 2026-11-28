"""Flanco con Gemini, sin red: respuestas simuladas y OCR falso para el DOT."""

from datetime import date

from PIL import Image

from ai.tyres import sidewall_ai
from ai.tyres.models import TyreSpec
from ai.tyres.sidewall_ai import (
    SidewallAnalysis, SidewallCondition, box_to_bbox, condition_from_reply, spec_from_reply, verify_dot,
)

TODAY = date(2026, 11, 28)
REPLY = {
    "size_code": "205/55R16", "service_description": "91V", "dot_date": "4817",
    "brand": "MICHELIN", "model": "ENERGY SAVER", "condition": "ok", "findings": [],
    "size_box_2d": [375, 245, 495, 285], "dot_box_2d": [237, 462, 255, 505],
}


def analysis(reply=REPLY):
    return SidewallAnalysis(spec=spec_from_reply(reply, TODAY), condition=condition_from_reply(reply),
                            reader="gemini", dot_bbox=box_to_bbox(reply.get("dot_box_2d")))


def ocr_returning(*texts):
    return lambda image: list(texts)


IMAGE = Image.new("RGB", (400, 300), "gray")


def test_caja_de_gemini_a_bbox_normalizada():
    assert box_to_bbox([100, 200, 300, 600]) == [0.2, 0.1, 0.4, 0.2]
    assert box_to_bbox([]) is None and box_to_bbox([5, 5, 1, 1]) is None


def test_codigo_de_gemini_pasa_por_el_parser():
    spec = spec_from_reply(REPLY, TODAY)
    assert (spec.width_mm, spec.aspect_ratio, spec.rim_in, spec.load_index, spec.speed_rating) == (205, 55, 16, 91, "V")
    assert spec.confidence == 0.95
    assert "size_not_read" in spec_from_reply({"size_code": "", "service_description": "", "dot_date": ""}).warnings


def test_estado_del_flanco_coherente():
    reply = {"condition": "ok", "findings": [
        {"type": "crack", "severity": "low", "description": "Cuarteado leve", "box_2d": [0, 0, 500, 500]},
        {"type": "invento", "severity": "low", "description": "no vale"},
    ]}
    condition = condition_from_reply(reply)
    assert condition.status == "warning" and len(condition.findings) == 1
    assert condition.findings[0].bbox == [0.0, 0.0, 0.5, 0.5]
    grave = condition_from_reply({"condition": "warning", "findings": [
        {"type": "bulge", "severity": "high", "description": "Hernia"}]})
    assert grave.status == "damaged"


def test_dot_confirmado_por_el_ocr():
    a = analysis({**REPLY, "dot_date": "4617"})
    verify_dot(a, IMAGE, ocr_texts=ocr_returning("4617)"), today=TODAY)
    assert (a.spec.dot.week, a.spec.dot.year) == (46, 2017)
    assert "dot_unverified" not in a.spec.warnings


def test_dot_corregido_por_el_ocr():
    # IMG_5517: Gemini dice 4817, el óvalo pone 4617.
    a = analysis()
    verify_dot(a, IMAGE, ocr_texts=ocr_returning("CHEERU", "(4617)"), today=TODAY)
    assert (a.spec.dot.week, a.spec.dot.year) == (46, 2017)
    assert "dot_read_by_ocr" in a.spec.warnings
    assert a.spec.raw_text.endswith("DOT 4617")


def test_dot_inventado_no_se_devuelve():
    # IMG_5499: en la zona no hay fecha y Gemini propone 0220.
    a = analysis({**REPLY, "dot_date": "0220"})
    verify_dot(a, IMAGE, ocr_texts=ocr_returning("024366 S2WR2", "185/60R15"), today=TODAY)
    assert a.spec.dot is None
    assert "dot_unverified" in a.spec.warnings
    assert "dot_suggestion: 0220" in a.notes
    assert "DOT" not in a.spec.raw_text


def test_sin_paddleocr_instalado_el_dot_queda_sin_verificar():
    def no_paddle(image):
        raise ImportError("No module named 'paddleocr'")

    a = analysis()
    verify_dot(a, IMAGE, ocr_texts=no_paddle, today=TODAY)
    assert a.spec.dot is None and "dot_unverified" in a.spec.warnings
    assert any(note.startswith("dot_ocr_unavailable") for note in a.notes)
    assert a.spec.width_mm == 205  # la medida no se pierde


def test_modelo_de_confianza_sin_ocr_conserva_el_dot_con_aviso():
    # Nube sin PaddleOCR + gemini-pro-latest (10/12 DOT sin inventar ninguno en las pruebas).
    def no_paddle(image):
        raise ImportError("No module named 'paddleocr'")

    a = analysis({**REPLY, "dot_date": "4617"})
    verify_dot(a, IMAGE, ocr_texts=no_paddle, today=TODAY, trust_ai_dot=True)
    assert (a.spec.dot.week, a.spec.dot.year) == (46, 2017)
    assert "dot_from_ai" in a.spec.warnings and "dot_unverified" not in a.spec.warnings


def test_modelo_de_confianza_pero_el_ocr_lee_otra_fecha():
    a = analysis({**REPLY, "dot_date": "4817"})
    verify_dot(a, IMAGE, ocr_texts=ocr_returning("(4617)"), today=TODAY, trust_ai_dot=True)
    assert (a.spec.dot.week, a.spec.dot.year) == (46, 2017) and "dot_read_by_ocr" in a.spec.warnings


def test_que_modelos_son_de_confianza():
    from ai.tyres.gemini import trusted_for_dot

    assert trusted_for_dot("gemini-pro-latest") and trusted_for_dot("gemini-3.1-pro-preview")
    assert not trusted_for_dot("gemini-3.1-flash-lite") and not trusted_for_dot("gemini-3.8-flash")


def test_palabras_no_se_convierten_en_fechas():
    # IMG_5499: "SILICA" pasaba a "5111CA" y salía DOT 51/2011.
    from ai.tyres.sidewall_ai import dot_codes_in_texts

    assert dot_codes_in_texts(["SILICA", "TUBELESS", "024366 S2WR2", "0264979"], TODAY) == []
    assert dot_codes_in_texts(["(4617)", "DOT1523", "I510"], TODAY) == ["4617", "1523", "1510"]


def test_sin_gemini_usa_paddleocr(monkeypatch, tmp_path):
    path = tmp_path / "flanco.jpg"
    IMAGE.save(path)
    monkeypatch.setattr(sidewall_ai.gemini, "available", lambda: False)
    from ai.tyres import sidewall

    monkeypatch.setattr(sidewall, "read_sidewall", lambda p: TyreSpec(raw_text="185/60R15 88H", width_mm=185,
                                                                       rim_in=15, confidence=0.9))
    result = sidewall_ai.analyze_sidewall(path)
    assert result.reader.startswith("paddleocr") and result.spec.width_mm == 185
    assert result.condition.status == "unknown"
    assert isinstance(result.condition, SidewallCondition)
