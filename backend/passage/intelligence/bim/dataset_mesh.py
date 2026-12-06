"""Display a source-backed preview of triangular OBJ geometry without resolving external assets."""

from pathlib import Path

import numpy as np

from .glb import glb_mesh_bytes

MAX_PREVIEW_TRIANGLES = 1_000_000
MAX_OBJ_LINE_BYTES = 64 * 1024


def _records(path):
    with path.open("rb") as source:
        while line := source.readline(MAX_OBJ_LINE_BYTES + 1):
            if len(line) > MAX_OBJ_LINE_BYTES:
                raise ValueError("OBJ line exceeds the preview budget.")
            # Ignore material, texture, normal and group declarations. Never open
            # paths named by a source document.
            fields = line.partition(b"#")[0].split(maxsplit=1)
            if len(fields) == 2 and fields[0] in (b"v", b"f"):
                yield fields[0], fields[1]


def _counts(path):
    vertices = triangles = skipped_faces = 0
    for kind, payload in _records(path):
        if kind == b"v":
            vertices += 1
        elif len(payload.split(maxsplit=3)) == 3:
            triangles += 1
        else:
            skipped_faces += 1
    return vertices, triangles, skipped_faces


def _face_indices(path, vertex_count, triangle_count):
    shown = min(MAX_PREVIEW_TRIANGLES, triangle_count)
    faces = np.empty((shown, 3), dtype=np.int64)
    vertex_offset = face_offset = index = 0
    for kind, payload in _records(path):
        if kind == b"v":
            vertex_offset += 1
            continue
        items = payload.split(maxsplit=3)
        if len(items) != 3:
            continue
        selected = index * (triangle_count - 1) // (shown - 1) if shown > 1 else 0
        if face_offset == selected:
            vertices = []
            for item in items:
                position = int(item.split(b"/", 1)[0])
                if position == 0:
                    raise ValueError("OBJ vertex indices cannot be zero.")
                position = vertex_offset + position if position < 0 else position - 1
                if not 0 <= position < vertex_count:
                    raise ValueError("OBJ triangle refers to an unavailable vertex.")
                vertices.append(position)
            faces[index] = vertices
            index += 1
            if index == shown:
                break
        face_offset += 1
    if index != shown:
        raise ValueError("The OBJ triangle count changed during preview.")
    return np.unique(faces, return_inverse=True)


def _positions(path, vertex_indices):
    local_id = vertex_offset = 0
    positions = np.empty((len(vertex_indices), 3), dtype=np.float64)
    for kind, payload in _records(path):
        if kind != b"v":
            continue
        if vertex_offset == vertex_indices[local_id]:
            values = payload.split(maxsplit=7)
            if len(values) < 3:
                raise ValueError("OBJ vertex lacks three coordinates.")
            x, y, z = (float(value) for value in values[:3])
            if len(values) == 4:
                weight = float(values[3])
                if not np.isfinite(weight) or weight == 0:
                    raise ValueError("Invalid OBJ homogeneous vertex weight.")
                x, y, z = x / weight, y / weight, z / weight
            positions[local_id] = (x, y, z)
            local_id += 1
            if local_id == len(positions):
                break
        vertex_offset += 1
    if local_id != len(positions) or not np.isfinite(positions).all():
        raise ValueError("Invalid OBJ vertex data.")
    origin = positions[0].copy()
    positions -= origin
    if not np.isfinite(positions).all() or np.abs(positions).max() > np.finfo(np.float32).max:
        raise ValueError("The OBJ coordinates exceed the mesh preview precision.")
    return positions, origin.tolist()


def extract_obj_preview(path: Path, glb_path: Path) -> dict:
    """Encode at most one million real source triangles with bounded memory."""
    vertices, triangles, skipped = _counts(path)
    if vertices == 0 or triangles == 0:
        raise ValueError("The OBJ source supplies no triangle geometry.")
    vertex_indices, faces = _face_indices(path, vertices, triangles)
    positions, origin = _positions(path, vertex_indices)
    shown = faces.size // 3
    glb_path.write_bytes(glb_mesh_bytes([("OBJ mesh", "obj-mesh", positions, faces.reshape(-1, 3))]))
    limitations = [
        "OBJ source coordinates are displayed as Z-up with unverified units and registration.",
        "Materials and textures are excluded from the geometry preview.",
    ]
    if shown < triangles:
        limitations.append("Only a uniform sample of source triangles is displayed.")
    if skipped:
        limitations.append("Non-triangular faces are excluded from the preview.")
    return {
        "source_origin": origin,
        "frame": {"kind": "OBJ_SOURCE"},
        "geometry": {
            "present": True, "kind": "TRIANGLES", "mesh_count": 1,
            "source_vertex_count": vertices, "vertex_count": len(positions),
            "source_face_count": triangles + skipped, "triangle_count": shown,
            "omitted_face_count": triangles + skipped - shown,
        },
        "limitations": limitations,
    }
