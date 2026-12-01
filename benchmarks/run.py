"""Validate the starter dataset before implementing PASSAGE-Bench cases."""

from pathlib import Path

from passage.contracts.snapshot import AtlasFixture

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    path = ROOT / "data/atlas/starter.json"
    fixture = AtlasFixture.model_validate_json(path.read_text(encoding="utf-8"))
    print(
        f"{fixture.fixture_id}: {len(fixture.snapshot.entities)} entities, "
        f"{len(fixture.snapshot.artifacts) + len(fixture.incoming_artifacts)} source artifacts."
    )
    print("Fixture validation completed. Computational benchmarks are planned.")


if __name__ == "__main__":
    main()
