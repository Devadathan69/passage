"""Measure one known, floor-plane ArUco obstacle against four or more independent references."""

import hashlib
import struct

import cv2
import numpy as np

from passage.contracts.evidence import EvidenceReference, PhotoRegion, WholeArtifact
from passage.contracts.geometry import CaptureInput, ObservationProposal

from ..support import confidence, identity, scope


def image_dimensions(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 <= len(data) and data[i] == 255:
            code = data[i + 1]
            if code == 255:
                i += 1
                continue
            if code in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return w, h
            length = int.from_bytes(data[i + 2 : i + 4], "big")
            if length < 2:
                break
            i += length + 2
    raise ValueError("Use an original PNG or JPEG image.")


def transform(points, matrix):
    return cv2.perspectiveTransform(
        np.asarray(points, dtype=np.float64).reshape(-1, 1, 2), matrix
    ).reshape(-1, 2)


def calibrate_observation(input: CaptureInput) -> ObservationProposal:
    artifact = input.artifact
    oid = identity(
        input.project_id,
        artifact.sha256,
        input.observed_at,
        input.calibration_markers,
        input.obstacle_marker,
        input.maximum_residual_px,
        input.world_version,
    )
    ref = EvidenceReference(
        **scope(input),
        evidence_id=identity(input.project_id, oid, "source"),
        artifact_id=artifact.artifact_id,
        source_kind="calibrated_capture",
        locator=WholeArtifact(),
        source_version=artifact.revision,
    )
    out = ObservationProposal(
        **scope(input),
        observation_id=oid,
        artifact_id=artifact.artifact_id,
        source_sha256=artifact.sha256,
        observed_at=input.observed_at,
        recorded_at=artifact.uploaded_at,
        entity_candidates=[],
        review_status="REVIEW_REQUIRED",
        evidence=[ref],
    )
    try:
        with input.source_path.open("rb") as stream:
            data = stream.read(24 * 1024 * 1024 + 1)
        if (
            len(data) > 24 * 1024 * 1024
            or len(data) != artifact.size_bytes
            or hashlib.sha256(data).hexdigest() != artifact.sha256
        ):
            raise ValueError("Photo size or SHA-256 does not match its registered artifact.")
        w, h = image_dimensions(data)
        if not w or not h or w * h > 20_000_000:
            raise ValueError("Use an image of at most 20 megapixels.")
        age = (artifact.uploaded_at - input.observed_at).total_seconds()
        if age < 0 or (input.maximum_age_s is not None and age > input.maximum_age_s):
            raise ValueError("The capture timestamp is outside its accepted acquisition window.")
        arr = cv2.imdecode(
            np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE | cv2.IMREAD_IGNORE_ORIENTATION
        )
        if arr is None or arr.shape != (h, w):
            raise ValueError("Image could not be decoded in its original pixel orientation.")
        detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50))
        corners, ids, _ = detector.detectMarkers(arr)
        numbers = [] if ids is None else ids.ravel().tolist()
        if len(numbers) != len(set(numbers)):
            raise ValueError("Duplicate marker identity. Recapture the board.")
        markers = dict(zip(numbers, [p.reshape(4, 2) for p in corners], strict=True))
        known = input.calibration_markers
        if any(m.marker_id not in markers for m in known):
            raise ValueError("All reference markers must be visible.")
        tag = input.obstacle_marker
        if (
            tag is None
            or tag.marker_id in {m.marker_id for m in known}
            or tag.marker_id not in markers
        ):
            raise ValueError("A distinct visible obstacle tag with known dimensions is required.")
        world = np.array([m.world_corners_m for m in known], np.float64)
        pixels = np.array([markers[m.marker_id] for m in known], np.float64)
        hull = cv2.convexHull(world.reshape(-1, 2).astype(np.float32))
        if cv2.contourArea(hull) < 1e-6 or any(
            not cv2.isContourConvex(r.astype(np.float32)) for r in world
        ):
            raise ValueError("Reference corners do not define a valid planar calibration.")
        matrix, _ = cv2.findHomography(world.reshape(-1, 2), pixels.reshape(-1, 2), 0)
        if matrix is None or not np.isfinite(matrix).all() or np.linalg.cond(matrix) > 1e9:
            raise ValueError("Degenerate reference coordinates. Recapture the board.")
        errors = []
        for k in range(len(known)):
            mask = np.arange(len(known)) != k
            held, _ = cv2.findHomography(world[mask].reshape(-1, 2), pixels[mask].reshape(-1, 2), 0)
            if held is None:
                raise ValueError("Reference markers lack independent coverage.")
            errors.extend(np.linalg.norm(transform(world[k], held) - pixels[k], axis=1))
        out.reprojection_error_px = float(max(errors))
        if not np.isfinite(errors).all() or out.reprojection_error_px > input.maximum_residual_px:
            raise ValueError("Held-out marker residual exceeds the configured pixel limit.")
        inv = np.linalg.inv(matrix)
        points = transform(markers[tag.marker_id], inv)
        center = points.mean(axis=0)
        vec = (points[1] - points[0]) + (points[2] - points[3])
        if np.linalg.norm(vec) < 1e-7:
            raise ValueError("The obstacle orientation is indeterminate.")
        u = vec / np.linalg.norm(vec)
        v = np.array([-u[1], u[0]])
        footprint = [
            center + i * u * tag.length_m / 2 + j * v * tag.width_m / 2
            for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        ]
        if any(cv2.pointPolygonTest(hull, tuple(p), False) < 0 for p in footprint):
            raise ValueError("The obstacle lies outside the calibrated reference area.")
        out.homography = tuple(map(tuple, inv / inv[2, 2]))
        out.footprint = [tuple(p) for p in footprint]
        out.image_footprint_px = [tuple(p) for p in transform(footprint, matrix)]
        x, y, bw, bh = cv2.boundingRect(markers[tag.marker_id])
        ref.locator = PhotoRegion(type="photo_region", x_px=x, y_px=y, width_px=bw, height_px=bh)
        out.entity_candidates = [tag.entity_id]
        out.confidence = confidence(
            known_dimensions=True, tag_matched=True, calibration_checked=True
        )
        out.limitations = [
            "Review object identity and overlay. This assumes a centred tag on the reference plane."
        ]
    except (OSError, ValueError, struct.error, np.linalg.LinAlgError, cv2.error) as exc:
        out.confidence = confidence(calibration_accepted=False)
        out.limitations.append(
            str(exc)
            if isinstance(exc, ValueError)
            else "Image or calibration could not be processed."
        )
    return out
