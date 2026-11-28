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


def compare(annotations, full, crops):
    comparison = {}
    for video, references in sorted(annotations.items()):
        full_result = json.loads((full / video / "result.json").read_text(encoding="utf-8"))
        crop_result = json.loads((crops / video / "result.json").read_text(encoding="utf-8"))
        setting_names = ("fps", "size", "confidence", "part_confidence")
        if (
            full_result["frames_analyzed"] != crop_result["frames_analyzed"]
            or any(full_result["settings"][key] != crop_result["settings"][key] for key in setting_names)
            or full_result["settings"].get("crops", False)
            or not crop_result["settings"].get("crops", False)
        ):
            raise ValueError(f"Els dos resultats de {video} no s'han generat en condicions equivalents.")
        comparison[video] = {
            "full": evaluate(references, full_result["damages"]),
            "crops": evaluate(references, crop_result["damages"]),
        }
    return comparison


def main():
    parser = argparse.ArgumentParser(description="Compara les deteccions amb les anotacions temporals locals.")
    parser.add_argument("annotations", type=Path)
    parser.add_argument("--full", type=Path, required=True)
    parser.add_argument("--crops", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        annotations = json.loads(args.annotations.read_text(encoding="utf-8"))
        comparison = compare(annotations, args.full, args.crops)
        args.output.write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Comparativa de {len(comparison)} vídeos. {args.output}")


if __name__ == "__main__":
    main()
