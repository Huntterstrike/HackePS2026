import json

from ai.tyres.grade import main


def test_nivel_1_txt_con_ids_y_lineas_rotas(tmp_path):
    codes = tmp_path / "codes.txt"
    codes.write_text("a1\t205/55 R16 91V 3423\n\nbasura sin medida\nb2;185/60R15 88H\n", encoding="utf-8")
    out = tmp_path / "out.json"
    assert main(["--level", "1", "--input", str(codes), "--output", str(out)]) == 0
    rows = json.loads(out.read_text(encoding="utf-8"))
    assert [row["id"] for row in rows] == ["a1", "3", "b2"]
    assert rows[0]["width_mm"] == 205 and rows[0]["dot_year"] == 2023
    assert rows[1]["width_mm"] is None and rows[1]["confidence"] == 0.0
    assert rows[2]["load_kg"] == 560


def test_nivel_1_json(tmp_path):
    codes = tmp_path / "codes.json"
    codes.write_text(json.dumps([{"id": "x", "text": "225/45 ZR17 94W XL"}]), encoding="utf-8")
    out = tmp_path / "out.json"
    main(["--level", "1", "--input", str(codes), "--output", str(out)])
    assert json.loads(out.read_text(encoding="utf-8"))[0]["speed_kmh"] == 270


def test_nivel_2_elige_lector(monkeypatch, tmp_path):
    from ai.tyres import grade as grade_module
    from ai.tyres import sidewall, sidewall_ai
    from ai.tyres.models import TyreSpec
    from ai.tyres.sidewall_ai import SidewallAnalysis, SidewallCondition

    image = tmp_path / "rueda.jpg"
    image.write_bytes(b"x")
    monkeypatch.setattr(sidewall_ai, "analyze_sidewall", lambda p: SidewallAnalysis(
        spec=TyreSpec(raw_text="205/55R16 91V", width_mm=205), condition=SidewallCondition(), reader="gemini"))
    monkeypatch.setattr(sidewall, "read_sidewall", lambda p: TyreSpec(raw_text="185/60R15 88H", width_mm=185))
    assert grade_module.read_level2(image).width_mm == 205
    assert grade_module.read_level2(image, "paddleocr").width_mm == 185


def test_niveles_2_y_3_no_abortan(tmp_path):
    images = tmp_path / "imgs"
    (images / "rueda_01").mkdir(parents=True)
    (images / "rueda_01" / "a.jpg").write_bytes(b"no es una imagen")
    (images / "suelta.jpg").write_bytes(b"tampoco")
    out = tmp_path / "out.json"
    main(["--level", "2", "--input", str(images), "--output", str(out)])
    assert json.loads(out.read_text(encoding="utf-8"))[0]["id"] == "suelta.jpg"
    main(["--level", "3", "--input", str(images), "--output", str(out)])
    rows = json.loads(out.read_text(encoding="utf-8"))
    assert rows[0]["id"] == "rueda_01" and rows[0]["inner_mm"] is None
