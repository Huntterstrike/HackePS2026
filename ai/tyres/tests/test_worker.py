from datetime import date

from ai.tyres.code_parser import parse_code
from ai.tyres.models import TyreSpec
from ai.tyres.sidewall_ai import Finding, SidewallAnalysis, SidewallCondition
from ai.tyres.worker import build_result, code_from_spec


def test_codigo_comparable_sin_dot():
    spec = parse_code("205/55 R16 91V DOT 4617", today=date(2026, 11, 28))
    assert code_from_spec(spec) == "205/55R16 91V"
    assert code_from_spec(parse_code("195 R15C")) == "195R15"
    assert code_from_spec(TyreSpec()) is None


def test_foto_rota_no_falla_el_trabajo(tmp_path):
    # Trabajo real de 1234ABC: flanco y banda eran JPEG de 4 bytes (FF D8 FF D9).
    from ai.tyres.worker import process_files

    broken = tmp_path / "sidewall.jpg"
    broken.write_bytes(b"\xff\xd8\xff\xd9")
    tread = tmp_path / "tread.jpg"
    tread.write_bytes(b"\xff\xd8\xff\xd9")
    code, confidence, result = process_files(broken, tread)
    assert code is None and confidence == 0.0
    assert "invalid_image" in result["spec"]["warnings"]
    assert result["sidewall_condition"]["status"] == "unknown"
    assert result["tread"]["received"] is False


def test_foto_diminuta_pide_repetirla(tmp_path):
    from PIL import Image

    from ai.tyres.worker import image_problem

    small = tmp_path / "small.jpg"
    Image.new("RGB", (120, 90), "gray").save(small)
    assert image_problem(small) == "low_quality_image"


def test_resultado_con_el_contrato_de_arnau():
    analysis = SidewallAnalysis(
        spec=parse_code("185/60R15 88H"), reader="gemini", brand="LASSA", model="Greenways",
        condition=SidewallCondition(status="warning", source="gemini", findings=[
            Finding(type="crack", severity="low", description="Cuarteado leve", bbox=[0.1, 0.2, 0.1, 0.1])]),
        text_bbox=[0.4, 0.2, 0.2, 0.05],
    )
    result = build_result(analysis, tread_received=True, seconds=3.2)
    assert "depth" not in result                      # los mm llegan por el audio
    assert result["spec"]["width_mm"] == 185 and result["spec"]["brand"] == "LASSA"
    assert isinstance(result["spec"]["warnings"], list)  # el backend los muestra al front
    assert result["sidewall_condition"]["status"] == "warning"
    assert result["sidewall_condition"]["findings"][0]["type"] == "crack"
    assert result["tread"]["warnings"] == [] and result["wear_map"] is None
