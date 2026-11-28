from ai.tyres.eval import eval_depth, eval_spec

TRUTH_DEPTH = [
    {"tyre": "R1", "zone": "exterior", "depth_mm": "2.0"},
    {"tyre": "R1", "zone": "centro", "depth_mm": "3.0"},
    {"tyre": "R1", "zone": "interior", "depth_mm": "2.0"},
    {"tyre": "R2", "zone": "?", "depth_mm": "3.3"},
    {"tyre": "R3", "zone": "centro", "depth_mm": "5.0"},
]


def test_error_medio_y_cobertura():
    pred = [{"id": "R1", "inner_mm": 2.4, "center_mm": 3.0, "outer_mm": 1.0},
            {"id": "R3", "inner_mm": None, "center_mm": None, "outer_mm": None}]
    report = eval_depth(pred, TRUTH_DEPTH)
    assert report["n"] == 4 and report["covered"] == 3      # la zona "?" no cuenta; R3 null sí
    assert report["mae_mm"] == round((0.4 + 0.0 + 1.0) / 3, 2)
    assert report["within_0_5"] == 0.5                        # 2 de 4
    assert report["rodi_score"] == "full"                     # MAE 0,47 ≤ 0,5 (sobre lo cubierto)


def test_acierto_por_campo():
    truth = [{"file": "a.jpg", "raw_text": "185/60R15 88H"}, {"file": "b.jpg", "raw_text": ""}]
    pred = [{"id": "a.jpg", "width_mm": 185, "aspect_ratio": 60, "rim_in": 15,
             "load_index": 88, "speed_rating": "V"}]
    report = eval_spec(pred, truth)
    assert report["width_mm"] == "1/1" and report["speed_rating"] == "0/1"
    assert "dot_year" not in report
