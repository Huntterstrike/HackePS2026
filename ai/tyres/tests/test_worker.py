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
    assert result["tread"]["warnings"] == ["wear_map_pending"]
