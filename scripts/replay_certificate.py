"""Recheck a downloaded certificate against identifiers from its saved result."""

import argparse
import json
from pathlib import Path
from uuid import UUID

from passage.intelligence.verification import VerificationRequest, verify


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("certificate", type=Path)
    parser.add_argument("--project", required=True, type=UUID)
    parser.add_argument("--version", required=True, type=int)
    parser.add_argument("--analysis", required=True, type=UUID)
    parser.add_argument("--input-digest", required=True)
    parser.add_argument("--certificate-digest", required=True)
    parser.add_argument("--scenario", type=UUID)
    args = parser.parse_args()
    try:
        with args.certificate.open("rb") as stream:
            raw = stream.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            parser.error("Certificate envelope exceeds the replay input limit.")
        req = VerificationRequest.model_validate(json.loads(raw, object_pairs_hook=unique_fields))
    except (OSError, ValueError, RecursionError):
        parser.error("The certificate file could not be read as an unambiguous verification envelope.")
    result = verify(
        req,
        project_id=args.project,
        world_version=args.version,
        analysis_id=args.analysis,
        scenario_id=args.scenario,
        expected_input_digest=args.input_digest,
        expected_certificate_digest=args.certificate_digest,
    )
    print(result.model_dump_json(indent=2))
    return 0 if result.status == "FORMALLY_VERIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
