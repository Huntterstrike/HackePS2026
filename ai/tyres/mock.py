def mock_tyre_spec():
    return {
        "raw_text": "205/55 R16 91V DOT 3423",
        "width_mm": 205,
        "aspect_ratio": 55,
        "construction": "R",
        "rim_in": 16,
        "load_index": 91,
        "load_kg": 615,
        "speed_rating": "V",
        "speed_kmh": 240,
        "dot": {"week": 34, "year": 2023},
        "confidence": 0.92,
        "source": "auto",
    }


def mock_tread_measurements(position):
    values = {
        "front_left": (4.5, 4.8, 4.7),
        "front_right": (4.2, 4.5, 4.4),
        "rear_left": (2.7, 3.3, 3.1),
        "rear_right": (2.9, 3.3, 3.2),
    }
    return dict(zip(("inner_mm", "center_mm", "outer_mm"), values[position]))
