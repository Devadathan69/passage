import json
import struct

import pytest

from passage.intelligence.bim import dataset_points
from passage.intelligence.bim.dataset_points import extract_las_preview


def _las(path, points, *, compressed=False, version=2):
    # One LASF_Projection record supplies metric horizontal and vertical units.
    keys = struct.pack("<16H", 1, 1, 0, 3, 3072, 0, 1, 28992, 3076, 0, 1, 9001, 4099, 0, 1, 9001)
    vlr = struct.pack("<H16sHH32s", 0, b"LASF_Projection", 34735, len(keys), b"") + keys
    header = bytearray(375 if version == 4 else 227)
    header[:4] = b"LASF"
    header[24:26] = bytes((1, version))
    struct.pack_into("<HIIBHI", header, 94, len(header), len(header) + len(vlr), 1,
                     131 if compressed else 3, 34, 0 if version == 4 else len(points))
    struct.pack_into("<6d", header, 131, 0.01, 0.02, 0.05, 160000, -3536000, 0)
    if version == 4:
        struct.pack_into("<Q", header, 247, len(points))
    with path.open("wb") as output:
        output.write(header)
        output.write(vlr)
        for x, y, z in points:
            point = bytearray(34)
            struct.pack_into("<3i", point, 0, x, y, z)
            struct.pack_into("<3H", point, 28, 65535, 32768, 0)
            output.write(point)


@pytest.mark.parametrize("version", [2, 4])
def test_las_encodes_color_points_and_adjusts_origin(tmp_path, monkeypatch, version):
    raw = tmp_path / "opaque-source-key"
    view = tmp_path / "preview.glb"
    _las(raw, [(100 + i, 200 + 2 * i, 300 + 3 * i) for i in range(5)], version=version)
    monkeypatch.setattr(dataset_points, "MAX_PREVIEW_POINTS", 3)

    result = extract_las_preview(raw, view)

    data = view.read_bytes()
    magic, major, byte_count, metadata_length, metadata_kind = struct.unpack_from("<4sIII4s", data)
    assert (magic, major, byte_count, metadata_kind) == (b"glTF", 2, len(data), b"JSON")
    end = 20 + metadata_length
    doc = json.loads(data[20:end])
    assert doc["meshes"][0]["primitives"][0] == {
        "attributes": {"POSITION": 0, "COLOR_0": 1}, "mode": 0,
    }
    assert doc["accessors"][1]["normalized"]
    positions = list(struct.iter_unpack("<3f", data[end + 8:end + 44]))
    for actual, expected in zip(positions, [(0, 0, 0), (0.02, 0.3, -0.08), (0.04, 0.6, -0.16)], strict=True):
        assert actual == pytest.approx(expected)
    assert data[end + 44:] == bytes([255, 128, 0, 255]) * 3
    assert result["source_origin"] == pytest.approx([160001, -3535996, 15])
    assert result["frame"]["projected_crs_code"] == 28992
    assert result["vertical_unit"] == "metre"
    assert result["geometry"] == {
        "present": True, "kind": "POINTS", "point_count": 5, "sampled_point_count": 3, "has_rgb": True,
    }


def test_las_rejects_compressed_and_truncated_ranges(tmp_path):
    raw = tmp_path / "opaque-source-key"
    view = tmp_path / "preview.glb"
    _las(raw, [(1, 2, 3)], compressed=True)
    with pytest.raises(ValueError, match="unsupported or compressed"):
        extract_las_preview(raw, view)

    _las(raw, [(1, 2, 3)])
    raw.write_bytes(raw.read_bytes()[:-1])
    with pytest.raises(ValueError, match="range exceeds"):
        extract_las_preview(raw, view)
    assert not view.exists()
