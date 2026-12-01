import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import cv2
import numpy as np
import pytest

from benchmarks.capture import PROJECT, marker_image, markers
from passage.contracts.evidence import Artifact
from passage.contracts.geometry import CaptureInput, ObstacleMarker
from passage.intelligence.vision import calibrate_observation


def capture_file(path, u=3, v=4, missing=False):
    photo = np.full((1100, 1100), 255, np.uint8)

    def paste(tag, x, y):
        left, top = round(50 + x * 100), round(50 + (10 - y) * 100)
        photo[top : top + 71, left : left + 71] = marker_image(tag, 71)

    for m in markers():
        if not missing or m.marker_id != 2:
            paste(m.marker_id, *m.world_corners_m[0])
    paste(10, u - 0.35, v + 0.35)
    cv2.imwrite(str(path), photo)
    data = path.read_bytes()
    t = datetime.now(UTC)
    art = Artifact(
        project_id=PROJECT,
        world_version=1,
        artifact_id=uuid4(),
        kind="PHOTO",
        file_name=path.name,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        mime_type="image/png",
        source="Generated algorithm test",
        revision=1,
        uploaded_at=t,
        synthetic=True,
    )
    return CaptureInput(
        project_id=PROJECT,
        world_version=1,
        artifact=art,
        source_path=path,
        observed_at=t,
        calibration_markers=markers(),
        obstacle_marker=ObstacleMarker(marker_id=10, entity_id=uuid4(), length_m=1.2, width_m=0.8),
    )


def test_calibration_and_changed_tag(tmp_path):
    for x in (3.0, 6.4):
        inp = capture_file(tmp_path / "board.png", u=x)
        proposal = calibrate_observation(inp)
        assert proposal.review_status == "REVIEW_REQUIRED" and len(proposal.image_footprint_px) == 4
        mean = np.mean(proposal.footprint, axis=0)
        assert mean == pytest.approx([x, 4], abs=0.015)
        assert (
            proposal.reprojection_error_px < 1
            and proposal.evidence[0].locator.type == "photo_region"
        )
        assert proposal.source_sha256 == inp.artifact.sha256


def test_marker_absence_outside_region_and_bad_calibration_trigger_review(tmp_path):
    inp = capture_file(tmp_path / "board.png", missing=True)
    assert calibrate_observation(inp).footprint is None
    inp = capture_file(tmp_path / "board.png")
    m = inp.calibration_markers[0]
    m.world_corners_m = tuple((x + 0.15, y) for x, y in m.world_corners_m)
    p = calibrate_observation(inp)
    assert p.footprint is None and p.reprojection_error_px > inp.maximum_residual_px


def test_reviewed_tag_changes_real_atlas_geometry_without_rewriting_baseline(tmp_path):
    from benchmarks.atlas import atlas_model
    from passage.intelligence.spatial import plan_move
    from passage.intelligence.spatial.state import motion_input

    snapshot = atlas_model()[0].snapshot
    movement = snapshot.movements[0]
    uid = next(e.entity_id for e in snapshot.entities if e.canonical_tag == "CRATE-01")
    original = capture_file(tmp_path / "moved.png", u=7.5, v=6.1)
    original.obstacle_marker.entity_id = uid
    proposal = calibrate_observation(original)
    assert proposal.footprint
    # Incorporate the test image in a separately versioned fixture with explicit human review.
    at = snapshot.effective_at
    from passage.intelligence.support import scope

    proposal = proposal.model_copy(
        update={
            **scope(snapshot),
            "observed_at": at,
            "recorded_at": at,
            "evidence": [r.model_copy(update=scope(snapshot)) for r in proposal.evidence],
        }
    )
    snapshot.observations = [proposal]
    assert plan_move(motion_input(snapshot, movement, at)).status == "FEASIBLE_IN_MODEL"
    snapshot.observations = [proposal.model_copy(update={"review_status": "APPROVED"})]
    result = plan_move(motion_input(snapshot, movement, at))
    assert result.status == "BLOCKED_IN_MODEL" and uid in result.blocking_geometry_ids
    approved = snapshot.observations[0]
    snapshot.observations = [approved.model_copy(update={"recorded_at": at + timedelta(days=1)})]
    assert plan_move(motion_input(snapshot, movement, at)).status == "FEASIBLE_IN_MODEL"
    snapshot.observations = [approved, approved.model_copy(update={"observation_id": uuid4()})]
    with pytest.raises(ValueError, match="Coincident approved observations"):
        motion_input(snapshot, movement, at)
