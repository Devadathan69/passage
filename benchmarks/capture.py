"""Print the Atlas registration board or process a real, object-only board photo."""

import argparse
import base64
import hashlib
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import cv2

from passage.contracts.evidence import Artifact
from passage.contracts.geometry import CalibrationMarker, CaptureInput, ObstacleMarker
from passage.intelligence.support import identity
from passage.intelligence.vision import calibrate_observation

from .atlas import ATLAS

PROJECT = UUID("1de0f05f-4b52-5f01-acdf-56e41055fef7")
REFERENCE = [(0.15, 9.85), (9.15, 9.85), (9.15, 0.85), (0.15, 0.85)]
TAG_SIDE = 0.70
OBSTACLE_ID = 10


def markers():
    return [
        CalibrationMarker(
            marker_id=i,
            world_corners_m=[
                (x, y),
                (x + TAG_SIDE, y),
                (x + TAG_SIDE, y - TAG_SIDE),
                (x, y - TAG_SIDE),
            ],
        )
        for i, (x, y) in enumerate(REFERENCE)
    ]


def marker_image(tag, pixels=168):
    return cv2.aruco.generateImageMarker(
        cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), tag, pixels
    )


def board():
    def tag_image(tag, x, y):
        png = cv2.imencode(".png", marker_image(tag))[1]
        uri = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        return f'<image x="{x}" y="{y}" width="0.7" height="0.7" href="{uri}" style="image-rendering:pixelated"/>'

    refs = "".join(tag_image(i, x, 10 - y) for i, (x, y) in enumerate(REFERENCE))
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>PASSAGE Atlas capture board</title>
<style>@page{{size:A4 portrait;margin:5mm}}body{{font:10pt system-ui;margin:0;color:#14222a}}
section{{break-inside:avoid}}.cut{{break-before:page}}svg{{display:block}}p{{max-width:180mm}}</style>
<section><h1>Project Atlas · calibration board</h1><p>Print at 100% on A4. The square must measure 200 × 200 mm.
One model metre is 20 mm on paper. Keep all four reference tags flat and unobscured.</p>
<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="200mm" viewBox="0 0 10 10">
<defs><pattern id="grid" width="1" height="1" patternUnits="userSpaceOnUse"><path d="M1 0H0V1" fill="none" stroke="#c0c8ca" stroke-width=".02"/></pattern></defs>
<rect width="10" height="10" fill="white" stroke="black" stroke-width=".025"/>
<path d="M0 10H10V0H5V6H0Z" fill="url(#grid)" stroke="#596e75" stroke-width=".024"/>
<path d="M5 3.9H6.7 M8.3 3.9H10" stroke="#53616c" stroke-width=".2"/>
{refs}</svg><p>Receiving is at the lower left. The permanent wall and 1.6 m opening are marked.
Use the second-page cutout to test changed observations. Photograph only the model.</p></section>
<section class="cut"><h1>Movable obstacle · CRATE-01</h1><p>Cut along the rectangle. The cutout must measure
24 × 16 mm. Its top edge points along the marker's horizontal axis. Lay it flat on the reference plane.
Place it clear of the opening, then photograph it again spanning the opening. Keep both original images.</p>
<svg xmlns="http://www.w3.org/2000/svg" width="24mm" height="16mm" viewBox="0 0 1.2 .8">
<rect width="1.2" height=".8" fill="white" stroke="#64757a" stroke-width=".012"/>{tag_image(OBSTACLE_ID, 0.25, 0.05)}</svg>
<p>For a matching raised model, use removable side walls and a 40 × 24 mm UPS block. Capture the flat tag
at floor height to avoid parallax. Never treat the print scale or a camera estimate as a certified site measurement.</p></section></html>"""


def process(path, observed_at):
    now = datetime.now(UTC)
    with path.open("rb") as stream:
        raw = stream.read(24 * 1024 * 1024 + 1)
    if len(raw) > 24 * 1024 * 1024:
        raise ValueError("Capture exceeds 24 MiB.")
    sha = hashlib.sha256(raw).hexdigest()
    artifact = Artifact(
        project_id=PROJECT,
        world_version=0,
        artifact_id=identity(PROJECT, sha),
        kind="PHOTO",
        file_name=path.name,
        sha256=sha,
        size_bytes=len(raw),
        mime_type="image/png" if raw.startswith(b"\x89PNG") else "image/jpeg",
        source="Operator-supplied object-only tabletop photograph",
        revision=1,
        uploaded_at=now,
        synthetic=False,
    )
    item = CaptureInput(
        project_id=PROJECT,
        world_version=0,
        observed_at=observed_at,
        source_path=path,
        calibration_markers=markers(),
        artifact=artifact,
        obstacle_marker=ObstacleMarker(
            marker_id=OBSTACLE_ID,
            entity_id=identity(PROJECT, "CRATE-01"),
            length_m=1.2,
            width_m=0.8,
        ),
    )
    return calibrate_observation(item)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--board", action="store_true")
    group.add_argument("--image", type=Path)
    parser.add_argument("--observed-at", help="Recorded timezone-aware capture timestamp")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.board:
        out = args.output or ATLAS / "captures/print-board.html"
        out.write_text(board(), encoding="utf-8", newline="\n")
    elif not args.observed_at or not args.output:
        parser.error("An original photo needs --observed-at and --output for its review proposal.")
    else:
        proposal = process(args.image, args.observed_at)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(proposal.model_dump_json(indent=2), encoding="utf-8", newline="\n")
        print(
            "Reviewable footprint." if proposal.footprint else "Recapture required.",
            *proposal.limitations,
        )
