"""Flanco con Gemini, sin red: respuestas simuladas."""

from datetime import date

from PIL import Image

from ai.tyres import sidewall_ai
from ai.tyres.sidewall_ai import (
    SidewallAnalysis, box_to_bbox, condition_from_reply, mark_ai_dot, spec_from_reply,
)

TODAY = date(2026, 11, 28)
REPLY = {
    "size_code": "205/55R16", "service_description": "91V", "dot_date": "4617",
    "brand": "MICHELIN", "model": "ENERGY SAVER", "condition": "ok", "findings": [],
    "size_box_2d": [375, 245, 495, 285], "dot_box_2d": [237, 462, 255, 505],
}


def test_caja_de_gemini_a_bbox_normalizada():
    assert box_to_bbox([100, 200, 300, 600]) == [0.2, 0.1, 0.4, 0.2]
    assert box_to_bbox([]) is None and box_to_bbox([5, 5, 1, 1]) is None


def test_codigo_de_gemini_pasa_por_el_parser():
    spec = spec_from_reply(REPLY, TODAY)
    assert (spec.width_mm, spec.aspect_ratio, spec.rim_in, spec.load_index, spec.speed_rating) == (205, 55, 16, 91, "V")
    assert (spec.dot.week, spec.dot.year) == (46, 2017)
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


def test_el_dot_de_la_ia_lleva_aviso():
    spec = spec_from_reply(REPLY, TODAY)
    mark_ai_dot(spec)
    mark_ai_dot(spec)  # no se duplica
    assert spec.warnings.count("dot_from_ai") == 1
    sin_dot = spec_from_reply({**REPLY, "dot_date": ""}, TODAY)
    mark_ai_dot(sin_dot)
    assert "dot_from_ai" not in sin_dot.warnings and "dot_not_found" in sin_dot.warnings


def test_con_gemini_usa_el_modelo_de_neumaticos(monkeypatch, tmp_path):
    path = tmp_path / "flanco.jpg"
    Image.new("RGB", (400, 300), "gray").save(path)
    asked = []
    monkeypatch.setattr(sidewall_ai.gemini, "available", lambda: True)
    monkeypatch.setattr(sidewall_ai.gemini, "tyre_model", lambda: "gemini-3.5-flash-lite")
    monkeypatch.setattr(sidewall_ai.gemini, "ask", lambda parts, schema, model=None: asked.append(model) or REPLY)
    result = sidewall_ai.analyze_sidewall(path)
    assert asked == ["gemini-3.5-flash-lite"] and result.reader == "gemini-3.5-flash-lite"
    assert result.spec.width_mm == 205 and "dot_from_ai" in result.spec.warnings


def test_sin_gemini_no_se_inventa_nada(monkeypatch, tmp_path):
    path = tmp_path / "flanco.jpg"
    Image.new("RGB", (400, 300), "gray").save(path)
    monkeypatch.setattr(sidewall_ai.gemini, "available", lambda: False)
    result = sidewall_ai.analyze_sidewall(path)
    assert isinstance(result, SidewallAnalysis) and result.reader == "none"
    assert result.spec.width_mm is None and "size_not_read" in result.spec.warnings
    assert result.condition.status == "unknown"


def test_si_gemini_falla_tampoco(monkeypatch, tmp_path):
    path = tmp_path / "flanco.jpg"
    Image.new("RGB", (400, 300), "gray").save(path)

    def boom(*args, **kwargs):
        raise sidewall_ai.gemini.GeminiError("Gemini respondió HTTP 429.")

    monkeypatch.setattr(sidewall_ai.gemini, "available", lambda: True)
    monkeypatch.setattr(sidewall_ai.gemini, "ask", boom)
    result = sidewall_ai.analyze_sidewall(path)
    assert result.reader == "none" and any("429" in note for note in result.notes)
