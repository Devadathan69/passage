"""Compare model-local frames using declared IFC roots and placed source controls."""

from math import dist, isfinite
from re import fullmatch

_TOLERANCE_M = 0.001


def _finite_vector(value, size):
    return (
        isinstance(value, (tuple, list))
        and len(value) == size
        and all(type(component) in (float, int) and isfinite(component) for component in value)
    )


def _control_records(registration):
    anchors = registration.get("anchors")
    if not isinstance(anchors, list):
        return None
    records = {}
    for anchor in anchors:
        if not isinstance(anchor, dict):
            return None
        identifier = anchor.get("global_id")
        kind = anchor.get("kind")
        step_id = anchor.get("step_id")
        matrix = anchor.get("matrix_m")
        if (
            not isinstance(identifier, str)
            or not identifier
            or identifier in records
            or not isinstance(kind, str)
            or not kind
            or type(step_id) is not int
            or step_id <= 0
            or not isinstance(matrix, list)
            or len(matrix) != 4
            or not all(_finite_vector(row, 4) for row in matrix)
            or tuple(matrix[3]) != (0, 0, 0, 1)
        ):
            return None
        records[identifier] = anchor
    return records


def _point(matrix):
    return tuple(row[3] for row in matrix[:3])


def _non_collinear(points):
    if len(points) < 3:
        return False
    origin = points[0]
    end = max(points, key=lambda point: dist(origin, point))
    baseline = dist(origin, end)
    if baseline <= _TOLERANCE_M:
        return False
    direction = tuple((b - a) / baseline for a, b in zip(origin, end, strict=True))
    for point in points:
        delta = tuple(b - a for a, b in zip(origin, point, strict=True))
        projection = sum(a * b for a, b in zip(delta, direction, strict=True))
        on_line = tuple(
            coordinate + projection * axis
            for coordinate, axis in zip(origin, direction, strict=True)
        )
        if dist(point, on_line) > _TOLERANCE_M:
            return True
    return False


def match_local_model_frames(primary_metadata: dict, candidate_metadata: dict) -> dict | None:
    """Return a Y-up mesh offset and IFC locators when source frames demonstrably agree."""
    primary_origin = primary_metadata.get("local_origin_m")
    candidate_origin = candidate_metadata.get("local_origin_m")
    if not _finite_vector(primary_origin, 3) or not _finite_vector(candidate_origin, 3):
        return None
    primary_frame, candidate_frame = (
        metadata.get("frame") for metadata in (primary_metadata, candidate_metadata)
    )
    if any(
        not isinstance(frame, dict) or frame.get("kind") != "LOCAL_ENGINEERING"
        for frame in (primary_frame, candidate_frame)
    ):
        return None
    primary, candidate = (
        frame.get("local_registration") for frame in (primary_frame, candidate_frame)
    )
    if not isinstance(primary, dict) or not isinstance(candidate, dict):
        return None
    signature = primary.get("root_signature")
    if (
        not isinstance(signature, str)
        or not fullmatch(r"[0-9a-f]{64}", signature)
        or signature != candidate.get("root_signature")
    ):
        return None
    reference_controls, candidate_controls = (
        _control_records(registration) for registration in (primary, candidate)
    )
    if reference_controls is None or candidate_controls is None:
        return None

    controls = []
    reference_points, candidate_points = [], []
    for identifier in sorted(reference_controls.keys() & candidate_controls.keys()):
        reference = reference_controls[identifier]
        other = candidate_controls[identifier]
        reference_matrix, other_matrix = reference["matrix_m"], other["matrix_m"]
        reference_point, candidate_point = _point(reference_matrix), _point(other_matrix)
        if (
            reference["kind"] != other["kind"]
            or dist(reference_point, candidate_point) > _TOLERANCE_M
            or any(
                abs(a - b) > _TOLERANCE_M
                for row_a, row_b in zip(reference_matrix[:3], other_matrix[:3], strict=True)
                for a, b in zip(row_a[:3], row_b[:3], strict=True)
            )
        ):
            return None
        reference_points.append(reference_point)
        candidate_points.append(candidate_point)
        controls.append(
            {
                "global_id": identifier,
                "kind": reference["kind"],
                "primary_step_id": reference["step_id"],
                "candidate_step_id": other["step_id"],
            }
        )

    if not _non_collinear(reference_points) or not _non_collinear(candidate_points):
        return None
    dx, dy, dz = (b - a for a, b in zip(primary_origin, candidate_origin, strict=True))
    return {
        "offset": [dx, dz, -dy],
        "matching_controls": len(controls),
        "evidence": {
            "kind": "IFC_LOCAL_CONTROL_MATCH",
            "root_signature": signature,
            "tolerance_m": _TOLERANCE_M,
            "controls": controls,
        },
    }
