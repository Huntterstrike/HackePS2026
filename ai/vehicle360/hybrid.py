import argparse
import json
import shutil
from pathlib import Path

from ai.vehicle360.evidence import views_for


# ColCar reads reflections on glass as dents.
GLASS = {"windshield", "rear_window"}


def select_candidates(cardd, colcar):
    return [
        ("cardd", item) for item in cardd if item["type"] != "dent"
    ] + [
        ("colcar", item) for item in colcar
        if item["type"] == "dent" and item["part"] is not None and item["part"] not in GLASS
    ]


def combine_video(cardd_dir, colcar_dir, output):
    folders = {"cardd": cardd_dir, "colcar": colcar_dir}
    cardd, colcar = [
        json.loads((directory / "result.json").read_text(encoding="utf-8"))
        for directory in folders.values()
    ]
    cardd_settings, colcar_settings = cardd["settings"], colcar["settings"]
    # Each detector may run at its own rate and threshold; the frames must still be comparable.
    shared_settings = ("size", "part_confidence")
    if (
        cardd_settings.get("detector", "cardd") != "cardd"
        or colcar_settings.get("detector") != "colcar"
        or any(cardd_settings[key] != colcar_settings[key] for key in shared_settings)
        or any(settings.get("crops", False) for settings in (cardd_settings, colcar_settings))
    ):
        raise ValueError(f"Els resultats de {cardd_dir.name} no són comparables.")

    candidates = select_candidates(cardd["damages"], colcar["damages"])
    candidates.sort(key=lambda pair: pair[1]["evidence"]["timestamp_s"])
    assets = output / "frames"
    output.mkdir(parents=True, exist_ok=False)
    assets.mkdir()
    damages = []
    for index, (source, candidate) in enumerate(candidates, 1):
        views = []
        for view in views_for(candidate):
            source_file = Path(view["frame_url"]).name
            destination = assets / f"{source}-{source_file}"
            if not destination.exists():
                shutil.copyfile(folders[source] / "frames" / source_file, destination)
            views.append({**view, "frame_url": f"frames/{destination.name}"})
        damages.append({
            **candidate,
            "id": f"dmg_{index:03d}",
            "detector": source,
            "evidence": views[0],
            "evidence_views": views,
        })
    result = {
        "frames_analyzed": cardd["frames_analyzed"],
        "damages": damages,
        "settings": {**cardd_settings, "crops": False, "detector": "hybrid"},
    }
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Combina candidats de CarDD i ColCar.")
    parser.add_argument("--cardd", type=Path, required=True)
    parser.add_argument("--colcar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        combine_video(args.cardd, args.colcar, args.output)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Resultat combinat: {args.output}")


if __name__ == "__main__":
    main()
