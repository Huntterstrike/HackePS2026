from datetime import date

import pytest

from ai.tyres.code_parser import parse_code

TODAY = date(2026, 11, 28)


def parse(text):
    return parse_code(text, today=TODAY)


def test_ejemplo_del_reto():
    spec = parse("205/55 R16 91V 3423")
    assert (spec.width_mm, spec.aspect_ratio, spec.construction, spec.rim_in) == (205, 55, "R", 16)
    assert (spec.load_index, spec.load_kg, spec.speed_rating, spec.speed_kmh) == (91, 615, "V", 240)
    assert (spec.dot.week, spec.dot.year) == (34, 2023)
    assert spec.dot.age_years == pytest.approx(3.3, abs=0.1)
    assert spec.confidence == 1.0
    assert spec.warnings == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("205/55R16 91V", (205, 55, "R", 16, 91, "V")),
        ("205 / 55 R 16 91 V", (205, 55, "R", 16, 91, "V")),
        ("205 55 R16 91V", (205, 55, "R", 16, 91, "V")),
        ("205/55r16 91v", (205, 55, "R", 16, 91, "V")),
        ("185/60R15 88H", (185, 60, "R", 15, 88, "H")),
        ("225/45 ZR17 94W XL", (225, 45, "R", 17, 94, "W")),
        ("275/35 ZR19 (100Y)", (275, 35, "R", 19, 100, "Y")),
        ("P215/65R16 98T", (215, 65, "R", 16, 98, "T")),
        ("215/65 R16C 109/107T", (215, 65, "R", 16, 109, "T")),
        ("205/55R1691V", (205, 55, "R", 16, 91, "V")),
        ("235/65 R17.5 129/127K", (235, 65, "R", 17.5, 129, "K")),
    ],
)
def test_variantes_de_medida(text, expected):
    spec = parse(text)
    got = (spec.width_mm, spec.aspect_ratio, spec.construction, spec.rim_in,
           spec.load_index, spec.speed_rating)
    assert got == expected


def test_doble_indice_de_carga_comercial():
    spec = parse("215/65 R16C 109/107T")
    assert spec.load_index == 109 and spec.load_index_dual == 107
    assert spec.load_kg == 1030
    assert "C" in spec.flags


def test_velocidad_mayor_de_300():
    spec = parse("295/30 ZR20 101(Y)")
    assert spec.speed_rating == "(Y)" and spec.speed_kmh == 300
    assert ">300KMH" in spec.flags and "ZR" in spec.flags


def test_velocidad_implicita_en_la_construccion():
    spec = parse("205/55 VR16")
    assert spec.speed_rating == "V"
    assert "speed_from_construction" in spec.warnings


def test_prefiere_un_indice_que_exista():
    spec = parse("205/55 R16 MRE11Y 91V")
    assert (spec.load_index, spec.speed_rating) == (91, "V")


def test_flags():
    spec = parse("225/45 R17 94V XL M+S 3PMSF")
    assert {"XL", "M+S", "3PMSF"} <= set(spec.flags)


@pytest.mark.parametrize(
    "text, week, year",
    [
        ("205/55 R16 91V DOT 4B2X 3423", 34, 2023),
        ("205/55 R16 91V DOT EX 4B2X 0922", 9, 2022),
        ("205/55 R16 91V DOT 1T3R 4B2X3423", 34, 2023),
        ("DOT ABCD EFGH 1225 205/55 R16 91V", 12, 2025),
        ("205/55 R16 91V 0119", 1, 2019),
    ],
)
def test_dot(text, week, year):
    spec = parse(text)
    assert (spec.dot.week, spec.dot.year) == (week, year)


def test_dot_ignora_numeros_que_no_son_fecha():
    # 1356 sería la semana 13 de 2056: futuro, se descarta y se usa 3423.
    spec = parse("205/55 R16 91V 3423 MAX LOAD 615 KG (1356 LBS)")
    assert (spec.dot.week, spec.dot.year) == (34, 2023)


def test_dot_semana_invalida():
    spec = parse("205/55 R16 91V 6023")
    assert spec.dot is None
    assert "dot_invalid_week" in spec.warnings


def test_dot_anterior_al_2000():
    spec = parse("195/65 R15 91T DOT XX 349")
    assert spec.dot.week == 34
    assert "dot_pre2000_ambiguous" in spec.warnings


def test_sin_dot():
    spec = parse("205/55 R16 91V")
    assert spec.dot is None
    assert "dot_not_found" in spec.warnings
    assert spec.confidence == pytest.approx(0.9)


@pytest.mark.parametrize("text", ["", "   ", "hola mundo", "DOT", "R16"])
def test_texto_basura_no_rompe(text):
    spec = parse(text)
    assert spec.width_mm is None
    assert spec.confidence == 0.0


def test_valores_fuera_de_rango_bajan_la_confianza():
    spec = parse("999/55 R16 91V 3423")
    assert "width_out_of_range" in spec.warnings
    assert spec.confidence < 0.7


def test_fila_de_correccion():
    row = parse("205/55 R16 91V 3423").grade_row("l1_001")
    assert row["id"] == "l1_001"
    assert row["dot_week"] == 34 and row["dot_year"] == 2023
    assert row["rim_in"] == 16 and isinstance(row["rim_in"], int)
