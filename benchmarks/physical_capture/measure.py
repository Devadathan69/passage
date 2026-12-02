"""Compare operator-supplied tabletop photos with independently measured locations."""

import argparse
import json
from pathlib import Path
from statistics import mean

from pydantic import Field, model_validator

from passage.contracts.common import Contract, Point2, PositiveSI, Timestamp

from ..capture import process


class Capture(Contract):
    name: str
    file: Path
    observed_at: Timestamp
    measured_center_from_bottom_left_mm: Point2


class Experiment(Contract):
    printed_frame_mm: tuple[PositiveSI, PositiveSI]
    ruler_uncertainty_mm: PositiveSI
    maximum_position_error_m: PositiveSI
    captures: list[Capture] = Field(min_length=2, max_length=20)

    @model_validator(mode="after")
    def validate_setup(self) -> "Experiment":
        width, height = self.printed_frame_mm
        if abs(width - 200) > 1 or abs(height - 200) > 1:
            raise ValueError("Print the board again at its 200 × 200 mm size.")
        names = {capture.name for capture in self.captures}
        if len(names) != len(self.captures) or not names >= {"baseline", "changed"}:
            raise ValueError("Supply named baseline and changed captures, with distinct names.")
        if any(
            not (0 <= x <= width and 0 <= y <= height)
            for x, y in (capture.measured_center_from_bottom_left_mm for capture in self.captures)
        ):
            raise ValueError("Measure the obstacle centre from the bottom-left frame corner.")
        return self


def measure(experiment: Experiment, folder: Path) -> dict:
    results = []
    seen = set()
    ruler_uncertainty_m = 0.05 * experiment.ruler_uncertainty_mm
    for capture in experiment.captures:
        proposal = process(folder / capture.file, capture.observed_at)
        if proposal.source_sha256 in seen:
            raise ValueError("Supply distinct original image bytes for each capture.")
        seen.add(proposal.source_sha256)
        position_error = None
        projected = None
        if proposal.footprint:
            projected = tuple(mean(axis) for axis in zip(*proposal.footprint))
            measured_m = tuple(0.05 * coordinate for coordinate in capture.measured_center_from_bottom_left_mm)
            position_error = sum((expected - actual) ** 2 for expected, actual in zip(
                measured_m, projected, strict=True,
            )) ** 0.5
        results.append({
            "name": capture.name,
            "projected_center_m": projected,
            "measured_center_mm": capture.measured_center_from_bottom_left_mm,
            "position_error_m": position_error,
            "passes_position_tolerance": position_error is not None
            and position_error + ruler_uncertainty_m <= experiment.maximum_position_error_m,
            "proposal": proposal.model_dump(mode="json"),
        })
    errors = [item["position_error_m"] for item in results if item["position_error_m"] is not None]
    return {
        "dataset": "Operator-supplied scale model captures",
        "capture_count": len(results),
        "calibrated_count": len(errors),
        "printed_frame_mm": experiment.printed_frame_mm,
        "ruler_uncertainty_m": ruler_uncertainty_m,
        "maximum_position_error_m": experiment.maximum_position_error_m,
        "mean_position_error_m": mean(errors) if errors else None,
        "worst_position_error_m": max(errors, default=None),
        "all_pass": all(item["passes_position_tolerance"] for item in results),
        "captures": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    experiment = Experiment.model_validate_json(args.manifest.read_bytes())
    result = measure(experiment, args.manifest.parent)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    if not result["all_pass"]:
        parser.exit(1, "One or more captures need review. See the measured results.\n")


if __name__ == "__main__":
    main()
