"""Tessellate one IFC storey into SI meshes and conservative planar geometry."""

import ifcopenshell.geom
import ifcopenshell.util.placement as placement_util
import ifcopenshell.util.shape as shape_util
import ifcopenshell.util.unit as unit_util
import numpy as np
from shapely import Polygon, box, union_all
from shapely.geometry.polygon import orient

from passage.contracts.evidence import EntityLocator, EvidenceReference
from passage.contracts.geometry import (
    GeometryImportResult,
    GeometryManifest,
    IfcImportInput,
    MeshElement,
    TriangleMesh,
)

from ..support import identity, scope
from .source import open_ifc, planning_role, storey_products


def parse_ifc(input: IfcImportInput, *, allow_partial: bool = False) -> GeometryImportResult:
    """Use IFC world coordinates in metres and preserve original product placement and GlobalId."""
    result = GeometryImportResult(**scope(input), status="INCONCLUSIVE")
    if input.source_path.suffix.lower() != ".ifc":
        result.limitations.append("Provide an uncompressed STEP IFC file.")
        return result
    try:
        model = open_ifc(input.source_path, input.artifact.sha256, input.artifact.size_bytes)
        storeys = [
            s
            for s in model.by_type("IfcBuildingStorey")
            if input.storey_global_id in (None, s.GlobalId)
        ]
        if len(storeys) != 1:
            raise ValueError("Select exactly one building storey by its original GlobalId.")
        products = storey_products(storeys[0])
        unit = unit_util.get_project_unit(model, "LENGTHUNIT")
        if unit is None:
            raise ValueError("The IFC has no declared length unit.")
    except (OSError, ValueError, RuntimeError, IndexError, AttributeError) as exc:
        result.limitations.append(f"Unable to import the registered IFC ({type(exc).__name__}).")
        return result
    storey = storeys[0]
    origin = np.array(input.local_origin or (0.0, 0.0, 0.0))
    version = identity(
        input.project_id,
        input.artifact.sha256,
        storey.GlobalId,
        origin.tolist(),
        input.entity_bindings,
        input.declared_complete_storey,
        allow_partial,
    )
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    elements = []
    total_triangles = 0
    for product in products:
        gid = product.GlobalId
        entity_id = input.entity_bindings.get(gid, identity(input.project_id, "ifc", gid))
        if gid not in input.entity_bindings:
            result.limitations.append(f"{gid} needs a canonical identity match.")
        role = planning_role(product, explicit_mapping=not allow_partial)
        if role == "UNCLASSIFIED":
            result.limitations.append(f"{gid} has unsupported classification {product.is_a()}.")
        try:
            shape = ifcopenshell.geom.create_shape(settings, product)
            verts = shape_util.get_vertices(shape.geometry) - origin
            faces = shape_util.get_faces(shape.geometry)
            total_triangles += len(faces)
            if total_triangles > 250_000:
                result.limitations.append("Storey exceeds the 250,000-triangle limit.")
                return result
            if (
                len(faces) == 0
                or len(verts) < 3
                or faces.min() < 0
                or faces.max() >= len(verts)
                or not np.isfinite(verts).all()
                or np.max(np.abs(verts)) > np.finfo(np.float32).max
            ):
                raise ValueError("Invalid tessellation")
            triangles = verts[faces]
            projection = [Polygon(tri[:, :2]) for tri in triangles]
            footprint = union_all([p for p in projection if p.area > 1e-12])
            parts = list(footprint.geoms) if footprint.geom_type == "MultiPolygon" else [footprint]
            if any(p.geom_type != "Polygon" or p.is_empty or not p.is_valid for p in parts):
                if not allow_partial:
                    raise ValueError("Invalid projected footprint")
                # A vertical surface can still be displayed. The tiny padded rectangle is a
                # display envelope for selection only. It cannot enter a certified domain.
                x0, y0 = verts[:, :2].min(axis=0)
                x1, y1 = verts[:, :2].max(axis=0)
                padding = max(1e-6, float(np.max(np.abs(verts[:, :2]))) * 1e-12)
                parts = [box(x0 - padding, y0 - padding, x1 + padding, y1 + padding)]
                result.limitations.append(f"{gid} has a display envelope only.")
                role = "UNCLASSIFIED"
            z0, z1 = float(verts[:, 2].min()), float(verts[:, 2].max())
            if role in {"OBSTACLE", "FLOOR", "EQUIPMENT"}:
                bottom = union_all(
                    [
                        p
                        for p, t in zip(projection, triangles, strict=True)
                        if np.allclose(t[:, 2], z0, atol=1e-7, rtol=0)
                    ]
                )
                top = union_all(
                    [
                        p
                        for p, t in zip(projection, triangles, strict=True)
                        if np.allclose(t[:, 2], z1, atol=1e-7, rtol=0)
                    ]
                )
                if (
                    any(poly.symmetric_difference(footprint).area > 1e-8 for poly in (bottom, top))
                    or any(
                        p.area > 1e-10 and np.ptp(t[:, 2]) > 1e-7
                        for p, t in zip(projection, triangles, strict=True)
                    )
                    or any(min(abs(z - z0), abs(z - z1)) > 1e-7 for z in verts[:, 2])
                ):
                    result.limitations.append(
                        f"{gid} needs review for non-prismatic collision geometry."
                    )
            eid = identity(
                input.project_id, input.artifact.artifact_id, input.artifact.revision, gid
            )
            node = f"ifc-{gid}"
            placement = None
            if product.ObjectPlacement is None or product.ObjectPlacement.is_a("IfcLocalPlacement"):
                placement = placement_util.get_local_placement(product.ObjectPlacement).tolist()
            elif allow_partial:
                result.limitations.append(f"{gid} has an unsupported placement type.")
            else:
                raise ValueError("Unsupported placement type")
            product_elements = []
            for index, part in enumerate(parts):
                part = orient(part, sign=1.0)
                product_elements.append(
                    MeshElement(
                        entity_id=entity_id,
                        planning_role=role,
                        mesh_node_ids=[node] if index == 0 else [],
                        ifc_global_id=gid,
                        footprint=list(part.exterior.coords),
                        holes=[list(h.coords) for h in part.interiors],
                        source_placement=placement,
                        z_min=z0,
                        z_max=z1,
                        state="BASELINE",
                        evidence_ids=[eid],
                    )
                )
            result.meshes.append(
                TriangleMesh(
                    node_id=node,
                    entity_id=entity_id,
                    vertices_m=verts.tolist(),
                    triangles=faces.tolist(),
                )
            )
            elements.extend(product_elements)
            result.evidence.append(
                EvidenceReference(
                    **scope(input),
                    evidence_id=eid,
                    artifact_id=input.artifact.artifact_id,
                    source_kind="ifc_element",
                    locator=EntityLocator(type="entity", entity_id=entity_id, ifc_global_id=gid),
                    source_version=input.artifact.revision,
                )
            )
        except (RuntimeError, ValueError, TypeError, AttributeError, IndexError):
            result.limitations.append(f"Could not tessellate or validate {gid}.")
    if not input.declared_complete_storey or not any(e.planning_role == "FLOOR" for e in elements):
        result.limitations.append(
            "Complete planning coverage and a traversable floor must be supplied."
        )
    transform = np.eye(4)
    transform[:3, :3] *= unit_util.calculate_unit_scale(model)
    transform[:3, 3] = -origin
    result.manifest = GeometryManifest(
        **scope(input),
        model_id=input.artifact.artifact_id,
        geometry_version_id=version,
        local_origin=tuple(origin),
        source_unit=unit_util.get_full_unit_name(unit),
        model_to_world=transform.tolist(),
        elements=elements,
        coverage_complete=not result.limitations,
    )
    result.status = "REVIEW_REQUIRED" if result.limitations else "COMPLETE"
    return result
