import json
import struct

import pytest

from passage.intelligence.bim import dataset_mesh
from passage.intelligence.bim.dataset_mesh import extract_obj_preview


def test_obj_reads_triangles_negative_indices_and_offsets(tmp_path):
    source = tmp_path / "opaque-source-key"
    source.write_text(
        "mtllib /unavailable/material.mtl\n"
        "v 420000 3500000 8\n"
        "v 420002 3500000 9\n"
        "v 420000 3500003 8\n"
        "v 420002 3500003 9\n"
        "f 1/5/2 2/1/4 3/3/9\n"
        "f -3//4 -2//9 -1//2\n"
        "f 1 2 3 4\n"
    )
    target = tmp_path / "view.glb"

    result = extract_obj_preview(source, target)

    assert result["geometry"] == {
        "present": True, "kind": "TRIANGLES", "mesh_count": 1, "source_vertex_count": 4,
        "vertex_count": 4, "source_face_count": 3, "triangle_count": 2, "omitted_face_count": 1,
    }
    assert result["source_origin"] == [420000, 3500000, 8]
    data = target.read_bytes()
    end = 20 + struct.unpack_from("<I", data, 12)[0]
    assembly = json.loads(data[20:end])
    assert assembly["accessors"][0]["count"] == 4
    assert list(struct.iter_unpack("<3f", data[end + 8:end + 56])) == [
        (0, 0, 0), (2, 1, 0), (0, 0, -3), (2, 1, -3),
    ]
    assert list(struct.iter_unpack("<3I", data[end + 56:])) == [(0, 1, 2), (1, 2, 3)]


def test_large_obj_preview_samples_evenly_and_retains_only_used_vertices(tmp_path, monkeypatch):
    source = tmp_path / "opaque-source-key"
    source.write_text(
        "v 0 0 1\nv 1 0 1\nv 2 0 1\nv 3 0 1\nv 4 0 1\nv 5 0 1\nv 6 0 1\nv 7 0 1\n"
        "f 1 2 3\nf 3 4 5\nf 6 7 8\n"
    )
    monkeypatch.setattr(dataset_mesh, "MAX_PREVIEW_TRIANGLES", 2)
    target = tmp_path / "view.glb"

    result = extract_obj_preview(source, target)

    assert result["geometry"]["triangle_count"] == 2
    assert result["geometry"]["vertex_count"] == 6
    assert result["geometry"]["omitted_face_count"] == 1


def test_obj_rejects_bad_triangle_indexes(tmp_path):
    source = tmp_path / "opaque-source-key"
    source.write_text("v 0 0 1\nv 1 0 1\nv 2 0 1\nf 0 2 3")
    with pytest.raises(ValueError, match="cannot be zero"):
        extract_obj_preview(source, tmp_path / "view.glb")
