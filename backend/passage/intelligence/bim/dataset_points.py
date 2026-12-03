"""Build an interactive GLB point sample from an uncompressed LAS source."""

import json
import math
import os
import struct
from pathlib import Path
from typing import BinaryIO

import numpy as np

MAX_PREVIEW_POINTS = 150_000
MIN_POINT_BYTES = (20, 28, 26, 34, 57, 63, 30, 36, 38, 59, 67)
RGB_OFFSETS = {2: 20, 3: 28, 5: 28, 7: 30, 8: 30, 10: 30}
LINEAR_UNITS = {
    9001: ("metre", 1.0),
    9002: ("international foot", 0.3048),
    9003: ("US survey foot", 1200 / 3937),
}


def _projection_keys(stream: BinaryIO, start: int, end: int, length: int) -> dict[int, int]:
    """Read inline GeoTIFF keys while skipping other VLR payloads."""
    stream.seek(start)
    matched = []
    for _ in range(min(length, 4096)):
        if stream.tell() + 54 > end:
            raise ValueError("The LAS variable-length record directory is truncated.")
        _, user, record, size, _ = struct.unpack("<H16sHH32s", stream.read(54))
        next_record = stream.tell() + size
        if next_record > end:
            raise ValueError("A LAS variable-length record overlaps point data.")
        if user.split(b"\0", 1)[0] == b"LASF_Projection" and record == 34735:
            data = stream.read(size)
            if size >= 8 and size % 8 == 0:
                directory = list(struct.iter_unpack("<4H", data))
                for key, location, count, value in directory[1:directory[0][3] + 1]:
                    if location == 0 and count == 1:
                        matched.append((key, value))
        stream.seek(next_record)
    keys = dict(matched)
    for key, value in matched:
        if key in keys and keys[key] != value:
            del keys[key]
    return keys


def _point_header(stream: BinaryIO, size: int) -> dict:
    header = stream.read(375)
    if len(header) < 227 or not header.startswith(b"LASF"):
        raise ValueError("Expected a LAS public header.")
    version = tuple(header[24:26])
    if version[0] != 1 or version[1] > 4:
        raise ValueError("This LAS version is not supported.")
    header_size, point_offset, records = struct.unpack_from("<HII", header, 94)
    point_format = header[104]
    point_size, count = struct.unpack_from("<HI", header, 105)
    if point_format >= len(MIN_POINT_BYTES) or point_size < MIN_POINT_BYTES[point_format]:
        raise ValueError("The LAS point-record format is unsupported or compressed.")
    if version == (1, 4):
        if len(header) < 375 or header_size < 375:
            raise ValueError("The LAS 1.4 header is truncated.")
        count = struct.unpack_from("<Q", header, 247)[0] or count
    if not (227 <= header_size <= point_offset <= size) or count > (size - point_offset) // point_size:
        raise ValueError("The LAS point-record range exceeds the source file.")
    if count == 0:
        raise ValueError("The LAS source declares no points.")
    scales_offsets = struct.unpack_from("<6d", header, 131)
    if not all(map(math.isfinite, scales_offsets)) or min(scales_offsets[:3]) <= 0:
        raise ValueError("Invalid LAS coordinate scale or offset.")
    return {
        "version": f"{version[0]}.{version[1]}",
        "point_format": point_format,
        "point_size": point_size,
        "point_offset": point_offset,
        "count": count,
        "scales": scales_offsets[:3],
        "offsets": scales_offsets[3:],
        "keys": _projection_keys(stream, header_size, point_offset, records),
    }


def _sample_points(path, header, metres_per_axis):
    count, point_length = header["count"], header["point_size"]
    field_names, field_types, field_offsets = ["xyz"], [("<i4", 3)], [0]
    rgb = RGB_OFFSETS.get(header["point_format"])
    if rgb is not None:
        field_names.append("rgb")
        field_types.append(("<u2", 3))
        field_offsets.append(rgb)
    point_type = np.dtype({
        "names": field_names, "formats": field_types,
        "offsets": field_offsets, "itemsize": point_length,
    })
    points = np.memmap(path, dtype=point_type, mode="r", offset=header["point_offset"], shape=count)
    shown = min(MAX_PREVIEW_POINTS, count)
    if shown == 1:
        indices = np.zeros(1, dtype=np.int64)
    else:
        # Include both ends and sample uniformly in source-record order.
        steps = np.arange(shown, dtype=np.int64)
        quotient, remainder = divmod(count - 1, shown - 1)
        indices = steps * quotient + steps * remainder // (shown - 1)
    # Only gather the fields we need. LAS can include large extra point attributes.
    raw = points["xyz"][indices].astype(np.float64)
    rgb_values = points["rgb"][indices] if rgb is not None else None
    del points
    origin = raw[0] * header["scales"] + header["offsets"]
    local = (raw - raw[0]) * header["scales"] * metres_per_axis
    if not np.isfinite(origin).all() or not np.isfinite(local).all() or np.abs(local).max() > np.finfo(np.float32).max:
        raise ValueError("The LAS coordinates exceed the point preview precision.")
    positions = np.column_stack((local[:, 0], local[:, 2], -local[:, 1])).astype("<f4")
    colors = None
    if rgb_values is not None:
        colors = np.full((shown, 4), 255, dtype=np.uint8)
        colors[:, :3] = (rgb_values.astype(np.uint32) + 128) // 257
    return positions, colors, origin.tolist()


def _write_points_glb(path, positions, colors):
    binary = positions.tobytes(order="C")
    views = [{"buffer": 0, "byteLength": len(binary), "target": 34962}]
    accessors = [{
        "bufferView": 0, "componentType": 5126, "count": len(positions), "type": "VEC3",
        "min": positions.min(axis=0).tolist(), "max": positions.max(axis=0).tolist(),
    }]
    attributes = {"POSITION": 0}
    if colors is not None:
        views.append({
            "buffer": 0, "byteOffset": len(binary), "byteLength": colors.nbytes, "target": 34962,
        })
        accessors.append({
            "bufferView": 1, "componentType": 5121, "count": len(positions), "type": "VEC4",
            "normalized": True,
        })
        attributes["COLOR_0"] = 1
        binary += colors.tobytes(order="C")
    document = {
        "asset": {"version": "2.0", "generator": "PASSAGE LAS preview"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "LAS points", "mesh": 0}],
        "meshes": [{"primitives": [{"attributes": attributes, "mode": 0}]}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }
    source = json.dumps(document, separators=(",", ":"), allow_nan=False).encode()
    source += b" " * (-len(source) % 4)
    with path.open("wb") as output:
        output.write(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(source) + len(binary), len(source), b"JSON"))
        output.write(source)
        output.write(struct.pack("<I4s", len(binary), b"BIN\0"))
        output.write(binary)


def extract_las_preview(path: Path, glb_path: Path) -> dict:
    """Return LAS source context and coverage for a browser-friendly point sample."""
    with path.open("rb") as stream:
        header = _point_header(stream, os.fstat(stream.fileno()).st_size)
    keys = header["keys"]
    horizontal, x_to_m = LINEAR_UNITS.get(keys.get(3076), (None, 1.0))
    vertical, z_to_m = LINEAR_UNITS.get(keys.get(4099), (None, x_to_m))
    positions, colors, origin = _sample_points(path, header, (x_to_m, x_to_m, z_to_m))
    _write_points_glb(glb_path, positions, colors)
    limitations = [
        "Uniform record sampling is for visual inspection. Model alignment and survey accuracy were not verified.",
    ]
    if horizontal is None:
        limitations.append("Horizontal units were not verified. Source numeric units are used for the preview.")
    if vertical is None:
        limitations.append("Vertical units were not verified. The horizontal scale is used for display.")
    projected_crs = keys.get(3072)
    return {
        "las_version": header["version"],
        "point_record_format": header["point_format"],
        "source_origin": origin,
        "source_scales": list(header["scales"]),
        "source_offsets": list(header["offsets"]),
        "horizontal_unit": horizontal,
        "vertical_unit": vertical,
        "frame": {
            "kind": "LAS_SOURCE",
            "projected_crs_code": projected_crs if projected_crs not in (0, 32767) else None,
        },
        "geometry": {
            "present": True, "kind": "POINTS", "point_count": header["count"],
            "sampled_point_count": len(positions), "has_rgb": colors is not None,
        },
        "limitations": limitations,
    }
