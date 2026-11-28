"""Lógica del nivel 2 sin PaddleOCR: fragmentos simulados como los que devuelve el OCR."""

from datetime import date

from ai.tyres.sidewall import Fragment, digitize, spec_from_fragments

TODAY = date(2026, 11, 28)


def frag(text, x, y, score=0.99, w=300, h=60):
    return Fragment(text=text, score=score, box=(x, y, w, h))


def read(fragments):
    return spec_from_fragments(fragments, 5712, 4284, today=TODAY)


def test_lectura_real_img_5492():
    # Lo que PaddleOCR leyó en IMG_5492 (Lassa 185/60R15 88H).
    fragments = [
        frag("185/60R15", 2000, 900), frag("88H", 2900, 950), frag("64961-3", 2500, 1500),
        frag("GRWYZ", 2300, 1550), frag("MADE IN TURKEY", 2400, 1600, 0.99),
        frag("024366 S2WR2", 3600, 1300, 0.97), frag("QUTSIDE", 1300, 1300, 0.97),
        frag("TUBELESS", 4000, 2400), frag("@0022", 900, 2000, 0.83),
    ]
    reading = read(fragments)
    spec = reading.spec
    assert (spec.width_mm, spec.aspect_ratio, spec.rim_in) == (185, 60, 15)
    assert (spec.load_index, spec.speed_rating) == (88, "H")
    assert spec.confidence > 0.8
    assert reading.text_bbox is not None and all(0 <= v <= 1 for v in reading.text_bbox)


def test_medida_partida_en_dos_cajas():
    spec = read([frag("205/55", 1000, 1000), frag("R16 91V", 1320, 1000)]).spec
    assert (spec.width_mm, spec.aspect_ratio, spec.rim_in, spec.load_index) == (205, 55, 16, 91)


def test_confusiones_del_ocr():
    assert digitize("I85/6OR15") == "185/60R15"
    spec = read([frag("2O5/55R16", 1000, 1000), frag("9IV", 1400, 1000)]).spec
    assert (spec.width_mm, spec.load_index, spec.speed_rating) == (205, 91, "V")


def test_dot_con_prefijo_en_fragmentos_vecinos():
    spec = read([
        frag("205/55R16 91V", 1000, 1000),
        frag("DOT 4B2X", 3000, 2000), frag("3423", 3350, 2000),
    ]).spec
    assert (spec.dot.week, spec.dot.year) == (34, 2023)


def test_dot_sin_prefijo_es_menos_fiable():
    spec = read([frag("205/55R16 91V", 1000, 1000), frag("3423", 3000, 2500, 0.95)]).spec
    assert spec.dot.year == 2023
    assert "dot_low_confidence" in spec.warnings


def test_indice_boca_abajo():
    # IMG_5493/5499: el OCR lee "H88" (88H girado 180°, el 8 y la H son simétricos).
    spec = read([frag("185/60R15", 1000, 1000), frag("H88", 1400, 1000)]).spec
    assert (spec.load_index, spec.speed_rating) == (88, "H")


def test_sin_medida_devuelve_lo_parcial():
    # IMG_5493 real: sin medida, pero con índice boca abajo y DOT suelto.
    reading = read([frag("RADIAL", 500, 500), frag("H88", 1000, 1000), frag("0926", 3000, 3000)])
    spec = reading.spec
    assert spec.width_mm is None and spec.confidence == 0.0
    assert (spec.load_index, spec.speed_rating) == (88, "H")
    assert (spec.dot.week, spec.dot.year) == (9, 2026)
    assert "size_not_read" in spec.warnings


def test_combina_orientaciones():
    # 0°: solo DOT. 90°: medida completa sin DOT. Resultado: medida de 90° + DOT de 0°.
    from ai.tyres.sidewall import merge_readings

    solo_dot = read([frag("DOT 4B2X", 3000, 2000), frag("3423", 3350, 2000)])
    medida = read([frag("205/55R16 91V", 1000, 1000)])
    merged = merge_readings([solo_dot, medida]).spec
    assert (merged.width_mm, merged.load_index) == (205, 91)
    assert (merged.dot.week, merged.dot.year) == (34, 2023)
    assert "dot_not_found" not in merged.warnings


def test_combina_orientaciones_sin_medida_conserva_el_texto_del_dot():
    # IMG_5522: ninguna orientación lee la medida y solo una lee el DOT.
    from ai.tyres.sidewall import merge_readings

    nada = read([frag("MICHELIN", 1000, 1000)])
    solo_dot = read([frag("DOT 193 MRE11Y", 1000, 1000), frag("2125", 1350, 1000)])
    merged = merge_readings([nada, solo_dot]).spec
    assert (merged.dot.week, merged.dot.year) == (21, 2025)
    assert merged.raw_text and "2125" in merged.raw_text


def test_caja_de_imagen_girada_vuelve_a_la_original():
    from ai.tyres.sidewall import _unrotate_bbox

    # Caja en la esquina superior izquierda de la foto girada 90° en sentido horario
    # = esquina inferior izquierda de la original.
    assert _unrotate_bbox([0.0, 0.0, 0.2, 0.1], "cw") == [0.0, 0.8, 0.1, 0.2]
    assert _unrotate_bbox([0.0, 0.0, 0.2, 0.1], "ccw") == [0.9, 0.0, 0.1, 0.2]


def test_lecturas_parciales_imposibles_se_descartan():
    # IMG_5505/5506/5510: "10T", "11U", "01S" no son índices de carga de turismo.
    for text in ("10T", "11U", "01S"):
        spec = read([frag("RADIAL", 500, 500), frag(text, 1000, 1000)]).spec
        assert spec.load_index is None, text


def test_dot_en_fragmento_vecino_lejano():
    # IMG_5522: tras "DOT" viene un código de planta con "193" y la fecha 2125 está en otra caja.
    spec = read([
        frag("DOT 193 MRE11Y", 1000, 1000), frag("WWW.PINE61.COM", 1350, 1000),
        frag("00566C", 1700, 1000), frag("2125", 2000, 1000),
    ]).spec
    assert (spec.dot.week, spec.dot.year) == (21, 2025)
    assert spec.load_index is None  # el "11Y" de "MRE11Y" no es un índice


def test_sin_medida_no_rompe():
    reading = read([frag("MICHELIN", 1000, 1000), frag("TUBELESS", 2000, 1000)])
    assert reading.spec.width_mm is None
    assert reading.spec.confidence == 0.0
    assert "size_not_read" in reading.spec.warnings


def test_fragmentos_con_poca_confianza_se_ignoran():
    spec = read([frag("205/55R16 91V", 1000, 1000, score=0.2)]).spec
    assert spec.width_mm is None
