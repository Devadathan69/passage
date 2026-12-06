"""Encode tessellated metre meshes as a glTF 2.0 binary artifact without storage side effects."""

from __future__ import annotations

import json
import struct
from collections.abc import Iterable
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import ArrayLike

if TYPE_CHECKING:
    from passage.contracts.geometry import TriangleMesh


def glb_bytes(meshes: list[TriangleMesh]) -> bytes:
    return glb_mesh_bytes(
        (mesh.node_id, str(mesh.entity_id), mesh.vertices_m, mesh.triangles) for mesh in meshes
    )


def glb_mesh_bytes(meshes: Iterable[tuple[str, str, ArrayLike, ArrayLike]]) -> bytes:
    """Encode mesh identity and array-like positions and indices without copying to lists."""
    binary = bytearray()
    views, accessors, nodes, objects = [], [], [], []

    def accessor(data, component, shape, target):
        start = len(binary)
        binary.extend(data.tobytes(order="C"))
        views.append(
            {"buffer": 0, "byteOffset": start, "byteLength": data.nbytes, "target": target}
        )
        entry = {
            "bufferView": len(views) - 1,
            "componentType": component,
            "count": len(data),
            "type": shape,
        }
        if shape == "VEC3":
            entry.update(min=data.min(axis=0).tolist(), max=data.max(axis=0).tolist())
        accessors.append(entry)
        return len(accessors) - 1

    for node_id, entity_id, vertices, triangles in meshes:
        native = np.asarray(vertices)
        pos = np.column_stack((native[:, 0], native[:, 2], -native[:, 1])).astype("<f4")
        idx = np.asarray(triangles)
        if idx.min() < 0 or idx.max() >= len(pos):
            raise ValueError("Triangle outside mesh vertex buffer.")
        position = accessor(pos, 5126, "VEC3", 34962)
        indices = accessor(idx.astype("<u4").reshape(-1), 5125, "SCALAR", 34963)
        objects.append({"primitives": [{"attributes": {"POSITION": position}, "indices": indices}]})
        nodes.append(
            {
                "name": node_id,
                "mesh": len(objects) - 1,
                "extras": {"entity_id": entity_id},
            }
        )
    if not nodes:
        raise ValueError("A GLB requires tessellated mesh geometry.")
    document = {
        "asset": {"version": "2.0", "generator": "PASSAGE IFC import"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": objects,
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": views,
        "accessors": accessors,
    }
    source = json.dumps(document, separators=(",", ":")).encode()
    source += b" " * ((-len(source)) % 4)
    return (
        struct.pack("<4sII", b"glTF", 2, 28 + len(source) + len(binary))
        + struct.pack("<I4s", len(source), b"JSON")
        + source
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )
