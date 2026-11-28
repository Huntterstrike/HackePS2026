import argparse
import json
from pathlib import Path


def evaluate(references, candidates):
    scored = [ref for ref in references if ref["type"]]
    certain = [ref for ref in scored if not ref.get("uncertain", False)]
    uncertain = [ref for ref in scored if ref.get("uncertain", False)]
    edges = {}
    for ref in scored:
        options = [
            index for index, candidate in enumerate(candidates)
            if candidate["type"] in ref["type"]
            and any(start <= candidate["evidence"]["timestamp_s"] <= end for start, end in ref["windows"])
        ]
        edges[ref["id"]] = sorted(
            options,
            key=lambda index: (
                candidates[index]["part"] in ref.get("parts", []),
                candidates[index]["confidence"],
            ),
            reverse=True,
        )

    owners = {}

    def assign(reference_id, visited):
        for index in edges[reference_id]:
            if index in visited:
                continue
            visited.add(index)
            if index not in owners or assign(owners[index], visited):
                owners[index] = reference_id
                return True
        return False

    for group in (certain, uncertain):
        for ref in sorted(group, key=lambda item: len(edges[item["id"]])):
            assign(ref["id"], set())

    matched = {ref_id: candidates[index] for index, ref_id in owners.items()}
    certain_ids = {ref["id"] for ref in certain}
    return {
        "certain_references": len(certain),
        "uncertain_references": len(uncertain),
        "excluded_references": len(references) - len(scored),
        "matched_type_time": sum(ref_id in certain_ids for ref_id in matched),
        "matched_part": sum(
            ref["id"] in matched and matched[ref["id"]]["part"] in ref.get("parts", [])
            for ref in certain
        ),
        "matched_uncertain": sum(ref_id not in certain_ids for ref_id in matched),
        "candidate_count": len(candidates),
        "unmatched_candidates": len(candidates) - len(owners),
        "matches": {ref_id: candidate["id"] for ref_id, candidate in matched.items()},
    }


def compare(annotations, full, candidate, mode="crops"):
    comparison = {}
    for video, references in sorted(annotations.items()):
        full_result = json.loads((full / video / "result.json").read_text(encoding="utf-8"))
        candidate_result = json.loads((candidate / video / "result.json").read_text(encoding="utf-8"))
        full_settings, candidate_settings = full_result["settings"], candidate_result["settings"]
        setting_names = ("fps", "size", "confidence", "part_confidence")
        different_detector = full_settings.get("detector", "cardd") != candidate_settings.get("detector", "cardd")
        if (
            full_result["frames_analyzed"] != candidate_result["frames_analyzed"]
            or any(full_settings[key] != candidate_settings[key] for key in setting_names)
            or full_settings.get("crops", False)
            or candidate_settings.get("crops", False) != (mode == "crops")
            or different_detector != (mode != "crops")
            or (mode == "hybrid" and candidate_settings.get("detector") != "hybrid")
        ):
            raise ValueError(f"Els dos resultats de {video} no s'han generat en condicions equivalents.")
        comparison[video] = {
            "full": evaluate(references, full_result["damages"]),
            mode: evaluate(references, candidate_result["damages"]),
        }
    return comparison


def main():
    parser = argparse.ArgumentParser(description="Compara les deteccions amb les anotacions temporals locals.")
    parser.add_argument("annotations", type=Path)
    parser.add_argument("--full", type=Path, required=True)
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--crops", type=Path)
    mode_group.add_argument("--alternate", type=Path)
    mode_group.add_argument("--hybrid", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        annotations = json.loads(args.annotations.read_text(encoding="utf-8"))
        if args.hybrid:
            comparison = compare(annotations, args.full, args.hybrid, mode="hybrid")
        elif args.alternate:
            comparison = compare(annotations, args.full, args.alternate, mode="alternate")
        else:
            comparison = compare(annotations, args.full, args.crops)
        args.output.write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Comparativa de {len(comparison)} vídeos. {args.output}")


if __name__ == "__main__":
    main()
