from copy import deepcopy

import pytest

from passage.intelligence.bim.dataset_alignment import match_local_model_frames


def _model(origin=(10.0, 20.0, 30.0), points=((0, 0, 0), (2, 0, 0), (0, 2, 0))):
    return {
        "local_origin_m": list(origin),
        "frame": {
            "kind": "LOCAL_ENGINEERING",
            "local_registration": {
                "root_signature": "a" * 64,
                "anchors": [
                    {
                        "global_id": f"control-{index}",
                        "kind": "IfcWall",
                        "step_id": index,
                        "matrix_m": [
                            [1, 0, 0, x],
                            [0, 1, 0, y],
                            [0, 0, 1, z],
                            [0, 0, 0, 1],
                        ],
                    }
                    for index, (x, y, z) in enumerate(points, 1)
                ],
            },
        },
    }


def test_matching_ifc_local_frame_returns_y_up_delta_and_source_locators():
    primary = _model()
    candidate = _model(origin=(12.0, 19.0, 35.0))
    registration = candidate["frame"]["local_registration"]
    registration["anchors"][1]["step_id"] = 40
    registration["anchors"][1]["matrix_m"][0][3] += 0.0005
    registration["anchors"].reverse()

    result = match_local_model_frames(primary, candidate)

    assert result["offset"] == [2.0, 5.0, 1.0]
    assert result["matching_controls"] == 3
    assert result["evidence"]["controls"][1] == {
        "global_id": "control-2",
        "kind": "IfcWall",
        "primary_step_id": 2,
        "candidate_step_id": 40,
    }


@pytest.mark.parametrize("difference", ["root", "frame", "class", "translation", "rotation", "few"])
def test_alignment_rejects_incompatible_or_insufficient_controls(difference):
    primary = _model()
    candidate = deepcopy(primary)
    frame = candidate["frame"]
    registration = frame["local_registration"]
    anchor = registration["anchors"][0]
    if difference == "root":
        registration["root_signature"] = "b" * 64
    elif difference == "frame":
        frame["kind"] = "MAP_CONVERSION"
    elif difference == "class":
        anchor["kind"] = "IfcSlab"
    elif difference == "translation":
        anchor["matrix_m"][1][3] += 0.002
    elif difference == "rotation":
        anchor["matrix_m"][1][1] = 0.9
    else:
        registration["anchors"].pop()

    assert match_local_model_frames(primary, candidate) is None


def test_collinear_and_conflicting_controls_cannot_establish_alignment():
    collinear = _model(points=((0, 0, 0), (0, 2, 0), (0, 3, 0)))
    assert match_local_model_frames(collinear, collinear) is None

    primary = _model(points=((0, 0, 0), (2, 0, 0), (0, 3, 0), (0, 0, 10)))
    candidate = _model(points=((0, 0, 0), (2, 0, 0), (0, 3, 0), (0, 0, 11)))
    assert match_local_model_frames(primary, candidate) is None
