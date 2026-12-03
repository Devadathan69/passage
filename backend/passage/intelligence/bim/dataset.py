"""Extract a source-scoped IFC graph and a selectable whole-model preview."""

import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict, deque
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as element_util
import ifcopenshell.util.geolocation as geolocation
import ifcopenshell.util.placement as placement_util
import ifcopenshell.util.shape as shape_util
import ifcopenshell.util.unit as unit_util
import numpy as np

from .glb import glb_mesh_bytes
from .source import read_step_ifc

# These budgets apply to interactive render geometry. Source files and the graph are
# preserved independently, including products that have no mesh in the preview.
MAX_PREVIEW_ELEMENTS = 4_000
MAX_PREVIEW_TRIANGLES = 1_000_000
MAX_ELEMENT_TRIANGLES = 16_000
MAX_LOCAL_ANCHORS = 512
_IFC_GUID = re.compile(r"[0-3][0-9A-Za-z_$]{21}")
_SPATIAL_PARENT = {"PART_OF", "LOCATED_IN"}
_NODE_TYPES = ("IfcProcess", "IfcControl", "IfcGroup", "IfcResource")

# Each entry uses the IFC attributes that declare the endpoints. Edge direction
# follows the meaning of the relationship kind, in particular PRECEDES.
_RELATIONS = (
    ("IfcRelAggregates", "RelatedObjects", "RelatingObject", "PART_OF"),
    ("IfcRelNests", "RelatedObjects", "RelatingObject", "PART_OF"),
    ("IfcRelContainedInSpatialStructure", "RelatedElements", "RelatingStructure", "LOCATED_IN"),
    ("IfcRelReferencedInSpatialStructure", "RelatedElements", "RelatingStructure", "REFERENCED_IN"),
    ("IfcRelVoidsElement", "RelatingBuildingElement", "RelatedOpeningElement", "HAS_OPENING"),
    ("IfcRelFillsElement", "RelatedBuildingElement", "RelatingOpeningElement", "FILLS_OPENING"),
    ("IfcRelSpaceBoundary", "RelatedBuildingElement", "RelatingSpace", "BOUNDS_SPACE"),
    ("IfcRelConnectsElements", "RelatingElement", "RelatedElement", "CONNECTS_TO"),
    ("IfcRelConnectsPorts", "RelatingPort", "RelatedPort", "CONNECTS_TO"),
    ("IfcRelConnectsPortToElement", "RelatingPort", "RelatedElement", "PART_OF"),
    (
        "IfcRelConnectsStructuralMember",
        "RelatingStructuralMember",
        "RelatedStructuralConnection",
        "CONNECTS_TO",
    ),
    ("IfcRelAssignsToGroup", "RelatedObjects", "RelatingGroup", "MEMBER_OF"),
    ("IfcRelAssignsToProcess", "RelatedObjects", "RelatingProcess", "ASSIGNED_TO_PROCESS"),
    ("IfcRelAssignsToProduct", "RelatedObjects", "RelatingProduct", "ASSIGNED_TO_PRODUCT"),
    ("IfcRelAssignsToControl", "RelatedObjects", "RelatingControl", "ASSIGNED_TO_CONTROL"),
    ("IfcRelAssignsToResource", "RelatedObjects", "RelatingResource", "ASSIGNED_TO_RESOURCE"),
    ("IfcRelDefinesByType", "RelatedObjects", "RelatingType", "HAS_TYPE"),
    ("IfcRelAssociatesDocument", "RelatedObjects", "RelatingDocument", "DOCUMENTED_BY"),
    ("IfcRelServicesBuildings", "RelatingSystem", "RelatedBuildings", "SERVICES"),
    ("IfcRelSequence", "RelatingProcess", "RelatedProcess", "PRECEDES"),
)


def _by_type(model, ifc_type):
    try:
        ifcopenshell.schema_by_name(model.schema_identifier).declaration_by_name(ifc_type)
    except RuntimeError:
        # Some declarations do not occur in every IFC schema.
        return []
    return model.by_type(ifc_type)


def _multiple(value):
    if value is None:
        return ()
    return value if isinstance(value, tuple) else (value,)


def _global_id(entity):
    identifier = getattr(entity, "GlobalId", None)
    return identifier if identifier and _IFC_GUID.fullmatch(identifier) else None


def _relationships(model, entities):
    pending = []
    parents = defaultdict(set)
    for ifc_type, source_attr, target_attr, kind in _RELATIONS:
        for relation in _by_type(model, ifc_type):
            sources = _multiple(getattr(relation, source_attr, None))
            targets = _multiple(getattr(relation, target_attr, None))
            if not sources or not targets:
                continue
            locator = {
                "kind": kind,
                "ifc_type": relation.is_a(),
                "step_id": relation.id(),
                "global_id": _global_id(relation),
            }
            if kind == "PRECEDES":
                locator["sequence_type"] = relation.SequenceType
                lag = relation.TimeLag
                if isinstance(lag, ifcopenshell.entity_instance):
                    if lag.LagValue is not None:
                        locator["lag_value"] = lag.LagValue.wrappedValue
                        locator["lag_step_id"] = lag.id()
                elif lag is not None and math.isfinite(lag):
                    locator["lag_value"] = lag
            for source in sources:
                for target in targets:
                    source_id, target_id = source.id(), target.id()
                    entities.setdefault(source_id, source)
                    entities.setdefault(target_id, target)
                    pending.append((source_id, target_id, locator))
                    if kind in _SPATIAL_PARENT:
                        parents[source_id].add(target_id)
    return pending, parents


def _node_records(entities):
    identifiers = {step_id: _global_id(entity) for step_id, entity in entities.items()}
    counts = Counter(identifiers.values())
    records = {}
    for step_id in sorted(entities):
        entity = entities[step_id]
        identifier = identifiers[step_id]
        kind = entity.is_a()
        records[step_id] = {
            "id": identifier
            if identifier is not None and counts[identifier] == 1
            else f"step-{step_id}",
            "label": getattr(entity, "Name", None) or f"{kind} #{step_id}",
            "kind": kind,
            "global_id": identifier,
            "step_id": step_id,
            "mesh_node_id": None,
        }
        if tag := getattr(entity, "Tag", None):
            records[step_id]["tag"] = tag
        if entity.is_a("IfcTask"):
            records[step_id]["task_code"] = getattr(entity, "Identification", None) or getattr(
                entity, "TaskId", None
            )
            records[step_id]["milestone"] = entity.IsMilestone
    return records, sum(count for key, count in counts.items() if key is not None and count > 1)


def _ifc_date(value):
    if isinstance(value, str):
        # IFC4 DateTime is an ISO string, potentially carrying an explicit offset.
        return {"value": value}
    if value is None or not value.is_a("IfcDateAndTime"):
        return None
    date, clock = value.DateComponent, value.TimeComponent
    if date is None or clock is None:
        return None
    try:
        seconds = float(clock.SecondComponent or 0)
        local_time = datetime(
            date.YearComponent,
            date.MonthComponent,
            date.DayComponent,
            clock.HourComponent,
            clock.MinuteComponent or 0,
            int(seconds),
            round((seconds % 1) * 1_000_000),
        )
    except (TypeError, ValueError, OverflowError):
        return None
    result = {"value": local_time.isoformat(), "step_id": value.id()}
    if clock.Zone is not None:
        result["offset"] = {
            "hours": clock.Zone.HourOffset,
            "minutes": clock.Zone.MinuteOffset,
            "sense": clock.Zone.Sense,
            "daylight_saving_hours": clock.DaylightSavingOffset,
        }
    return result


def _schedule_times(model, nodes):
    def attach(task, task_time, relation=None):
        if task_time is None or task.id() not in nodes:
            return
        record = {"step_id": task_time.id()}
        if relation is not None:
            record["relation_step_id"] = relation.id()
        for key, attribute in (
            ("planned_start", "ScheduleStart"),
            ("planned_finish", "ScheduleFinish"),
            ("actual_start", "ActualStart"),
            ("actual_finish", "ActualFinish"),
        ):
            if value := _ifc_date(getattr(task_time, attribute, None)):
                record[key] = value
        nodes[task.id()].setdefault("schedule_times", []).append(record)

    for task in model.by_type("IfcTask"):
        attach(task, getattr(task, "TaskTime", None))
    for assignment in _by_type(model, "IfcRelAssignsTasks"):
        for task in assignment.RelatedObjects or ():
            if task.is_a("IfcTask"):
                attach(task, assignment.TimeForTask, assignment)


def _metric_frame(model, unit_scale):
    result = {"kind": "LOCAL_ENGINEERING"}
    operations = _by_type(model, "IfcCoordinateOperation")
    if len(operations) > 1:
        return result
    if operations:
        operation = operations[0]
        crs_entity = operation.TargetCRS
        if not operation.is_a("IfcMapConversion") or not crs_entity.is_a("IfcProjectedCRS"):
            return result
        crs = crs_entity.Name
        map_unit = unit_util.get_full_unit_name(crs_entity.MapUnit) if crs_entity.MapUnit else None
        locator = {"operation_step_id": operation.id(), "crs_step_id": crs_entity.id()}
    elif model.schema == "IFC2X3":
        projects = model.by_type("IfcProject")
        if len(projects) != 1:
            return result
        conversion = element_util.get_pset(projects[0], "ePSet_MapConversion")
        projected = element_util.get_pset(projects[0], "ePSet_ProjectedCRS")
        if not conversion or not projected:
            return result
        crs = projected.get("Name")
        map_unit = projected.get("MapUnit")
        locator = {
            "operation_step_id": conversion["id"],
            "crs_step_id": projected["id"],
        }
    else:
        return result
    if not crs or not unit_scale:
        return result

    # IFC coordinates supplied to auto_xyz2enh are in project units. Record the
    # complete affine map so clients can use the mesh's original, metric frame.
    origin = np.array(geolocation.auto_xyz2enh(model, 0, 0, 0), dtype=np.float64)
    basis = [
        np.array(geolocation.auto_xyz2enh(model, *axis), dtype=np.float64) - origin
        for axis in (np.eye(3) / unit_scale)
    ]
    transform = np.eye(4)
    transform[:3, :3] = np.column_stack(basis)
    transform[:3, 3] = origin
    if not np.isfinite(transform).all() or np.linalg.matrix_rank(transform[:3, :3]) < 3:
        return result
    return {
        "kind": "MAP_CONVERSION",
        "crs": crs,
        "map_unit": map_unit,
        "local_metres_to_map": transform.tolist(),
        **locator,
    }


def _matrix_metres(matrix, unit_scale):
    if matrix is None:
        return None
    result = matrix.copy()
    result[:3, 3] *= unit_scale
    if not np.isfinite(result).all():
        return None
    result = np.round(result, decimals=9)
    result[result == 0] = 0.0  # Canonicalize signed zero for a stable root signature.
    return result.tolist()


def _local_matrix(entity, unit_scale):
    placement = getattr(entity, "ObjectPlacement", None)
    if placement is None or not placement.is_a("IfcLocalPlacement"):
        return None
    try:
        return _matrix_metres(placement_util.get_local_placement(placement), unit_scale)
    except (AttributeError, TypeError, ValueError, RuntimeError, RecursionError):
        return None


def _local_registration(model, nodes, parents, unit_scale):
    projects, sites, buildings = (
        model.by_type(kind) for kind in ("IfcProject", "IfcSite", "IfcBuilding")
    )
    if not len(projects) == len(sites) == len(buildings) == 1:
        return None
    project, site, building = projects[0], sites[0], buildings[0]
    if project.id() not in parents[site.id()] or site.id() not in parents[building.id()]:
        return None
    wcs = _matrix_metres(geolocation.get_wcs(model), unit_scale)
    roots = []
    for entity in (project, site, building):
        node = nodes[entity.id()]
        if node["id"] != node["global_id"]:
            return None
        roots.append(
            {"kind": node["kind"], "global_id": node["global_id"], "step_id": node["step_id"]}
        )
        if entity != project:
            if not (matrix := _local_matrix(entity, unit_scale)):
                return None
            roots[-1]["matrix_m"] = matrix
    if wcs is None:
        return None
    latitude = site.RefLatitude
    longitude = site.RefLongitude
    elevation = site.RefElevation
    control = {
        "roots": [{k: v for k, v in root.items() if k != "step_id"} for root in roots],
        "world_coordinate_system_m": wcs,
        "source_unit_scale": unit_scale,
        "ref_latitude": latitude,
        "ref_longitude": longitude,
        "ref_elevation_m": round(elevation * unit_scale, 9) if elevation is not None else None,
    }
    signature = hashlib.sha256(json.dumps(control, sort_keys=True).encode()).hexdigest()

    # An equally ranked sample from two exports has useful overlap even if one
    # export contains a subset of the model or has different STEP line numbers.
    anchors = []
    ranked = sorted(
        (
            hashlib.sha256(node["id"].encode()).digest(),
            entity.id(),
            entity,
        )
        for entity in model.by_type("IfcElement")
        if (node := nodes[entity.id()])["id"] == node["global_id"] and entity.Representation
    )
    for _, step_id, entity in ranked:
        if matrix := _local_matrix(entity, unit_scale):
            anchors.append(
                {
                    "global_id": nodes[step_id]["global_id"],
                    "step_id": step_id,
                    "kind": entity.is_a(),
                    "matrix_m": matrix,
                }
            )
            if len(anchors) == MAX_LOCAL_ANCHORS:
                break
    return {
        "root_signature": signature,
        "roots": roots,
        "world_coordinate_system_m": wcs,
        "anchors": anchors,
    }


def _storey(step_id, parents, storeys):
    """Resolve the nearest unambiguous IFC storey through declared spatial parents."""
    seen = {step_id}
    current = {step_id}
    while current:
        found = current & storeys
        if found:
            return next(iter(found)) if len(found) == 1 else None
        current = {parent for node in current for parent in parents.get(node, ())} - seen
        seen.update(current)
    return None


def _preview_candidates(products: Iterable, parents, storeys, nodes):
    # Round-robin across storeys and classes so a large first floor or discipline
    # cannot consume the whole interactive preview budget.
    groups = defaultdict(deque)
    for product in sorted(products, key=lambda item: item.id()):
        floor = _storey(product.id(), parents, storeys)
        if floor is not None:
            nodes[product.id()]["storey_id"] = nodes[floor]["id"]
        if any(
            product.is_a(kind)
            for kind in ("IfcSpace", "IfcOpeningElement", "IfcPort", "IfcAnnotation", "IfcGrid")
        ):
            continue
        if getattr(product, "Representation", None) is None:
            continue
        groups[(floor or 0, product.is_a())].append(product)
    return groups


def _select_candidates(groups):
    active = deque(groups[key] for key in sorted(groups))
    while active:
        group = active.popleft()
        yield group.popleft()
        if group:
            active.append(group)


def _bounds_mesh(verts):
    low = verts.min(axis=0)
    high = verts.max(axis=0)
    corners = np.array(
        [
            (x, y, z)
            for z in (low[2], high[2])
            for x, y in ((low[0], low[1]), (high[0], low[1]), (high[0], high[1]), (low[0], high[1]))
        ]
    )
    faces = np.array(
        [
            (0, 2, 1),
            (0, 3, 2),
            (4, 5, 6),
            (4, 6, 7),
            (0, 1, 5),
            (0, 5, 4),
            (1, 2, 6),
            (1, 6, 5),
            (2, 3, 7),
            (2, 7, 6),
            (3, 0, 4),
            (3, 4, 7),
        ]
    )
    return corners, faces


def _preview(model, products, parents, nodes, glb_path):
    storeys = {storey.id() for storey in model.by_type("IfcBuildingStorey")}
    groups = _preview_candidates(products, parents, storeys, nodes)
    candidate_count = sum(map(len, groups.values()))
    origin = np.zeros(3)
    stats = {
        "present": False,
        "candidate_count": candidate_count,
        "mesh_count": 0,
        "triangle_count": 0,
        "omitted_count": 0,
        "failed_count": 0,
        "bounds_mesh_count": 0,
    }
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("mesher-linear-deflection", 0.02)
    settings.set("mesher-angular-deflection", 0.5)

    def meshes():
        nonlocal origin
        for product in _select_candidates(groups):
            if (
                stats["mesh_count"] >= MAX_PREVIEW_ELEMENTS
                or stats["triangle_count"] + 12 > MAX_PREVIEW_TRIANGLES
            ):
                break
            try:
                shape = ifcopenshell.geom.create_shape(
                    settings, product, geometry_library="hybrid-cgal-simple-opencascade"
                )
                verts = shape_util.get_vertices(shape.geometry)
                faces = shape_util.get_faces(shape.geometry)
                if (
                    len(faces) == 0
                    or len(verts) < 3
                    or not np.isfinite(verts).all()
                    or faces.min() < 0
                    or faces.max() >= len(verts)
                ):
                    raise ValueError("Invalid IFC tessellation.")
            except (RuntimeError, ValueError, TypeError, AttributeError, IndexError):
                stats["failed_count"] += 1
                continue

            if not stats["mesh_count"]:
                # Anchor near actual geometry before converting positions to glTF float32.
                origin = verts[0].astype(np.float64)
            positions = verts - origin
            if np.max(np.abs(positions)) > np.finfo(np.float32).max:
                stats["failed_count"] += 1
                continue
            detail = "tessellated"
            if (
                len(faces) > MAX_ELEMENT_TRIANGLES
                or stats["triangle_count"] + len(faces) > MAX_PREVIEW_TRIANGLES
            ):
                positions, faces = _bounds_mesh(positions)
                detail = "bounds"
                stats["bounds_mesh_count"] += 1

            node = nodes[product.id()]
            node["mesh_node_id"] = node["id"]
            node["geometry_detail"] = detail
            stats["mesh_count"] += 1
            stats["triangle_count"] += len(faces)
            yield node["id"], node["id"], positions, faces

    if candidate_count:
        try:
            encoded = glb_mesh_bytes(meshes())
        except ValueError:
            if stats["mesh_count"]:
                raise
        else:
            glb_path.write_bytes(encoded)
            stats["present"] = True
    stats["omitted_count"] = candidate_count - stats["mesh_count"] - stats["failed_count"]
    return origin.tolist(), stats


def extract_ifc_dataset(path: Path, glb_path: Path) -> dict:
    """Read STEP IFC, retaining exact relation locators and bounded display geometry."""
    model = read_step_ifc(path, scratch_dir=glb_path.parent)
    products = model.by_type("IfcProduct")
    projects = model.by_type("IfcProject")
    entities = {entity.id(): entity for entity in (*products, *projects)}
    for ifc_type in _NODE_TYPES:
        entities.update((entity.id(), entity) for entity in model.by_type(ifc_type))
    pending_edges, parents = _relationships(model, entities)
    nodes, duplicate_ids = _node_records(entities)
    _schedule_times(model, nodes)
    edges = [
        {"source": nodes[source]["id"], "target": nodes[target]["id"], **locator}
        for source, target, locator in pending_edges
    ]
    limitations = [
        "IFC relations describe the supplied model. Only an IFC sequence asserts schedule order.",
        "Preview geometry is for inspection and does not establish engineering feasibility.",
    ]
    unit = unit_util.get_project_unit(model, "LENGTHUNIT")
    unit_scale = unit_util.calculate_unit_scale(model) if unit else None
    local_origin = [0.0, 0.0, 0.0]
    frame = {"kind": "LOCAL_ENGINEERING"}
    geometry = {
        "present": False,
        "candidate_count": 0,
        "mesh_count": 0,
        "triangle_count": 0,
        "omitted_count": 0,
        "failed_count": 0,
        "bounds_mesh_count": 0,
    }
    if unit_scale and math.isfinite(unit_scale) and unit_scale > 0:
        try:
            frame = _metric_frame(model, unit_scale)
        except (AttributeError, RuntimeError, TypeError, ValueError, np.linalg.LinAlgError):
            limitations.append("The declared map conversion could not be validated.")
        try:
            if registration := _local_registration(model, nodes, parents, unit_scale):
                frame["local_registration"] = registration
        except (AttributeError, RuntimeError, TypeError, ValueError):
            limitations.append("The local coordination frame could not be validated.")
        local_origin, geometry = _preview(model, products, parents, nodes, glb_path)
        if geometry["omitted_count"]:
            limitations.append(
                f"{geometry['omitted_count']:,} display candidates exceed the preview budget."
            )
        if geometry["failed_count"]:
            limitations.append(
                f"{geometry['failed_count']:,} display candidates could not be tessellated."
            )
        if geometry["bounds_mesh_count"]:
            limitations.append(
                f"{geometry['bounds_mesh_count']:,} complex elements display as bounds."
            )
    else:
        limitations.append("No valid IFC length unit was declared, so geometry was withheld.")
    if frame["kind"] == "LOCAL_ENGINEERING":
        limitations.append("No unambiguous projected coordinate conversion was verified.")
    if duplicate_ids:
        limitations.append(f"{duplicate_ids:,} entities use STEP IDs because GlobalIds repeat.")
    return {
        "schema": model.schema,
        "source_unit": unit_util.get_full_unit_name(unit) if unit else None,
        "local_origin_m": local_origin,
        "frame": frame,
        "nodes": list(nodes.values()),
        "edges": edges,
        "geometry": geometry,
        "limitations": limitations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ifc_path", type=Path)
    parser.add_argument("glb_path", type=Path)
    parser.add_argument("json_path", type=Path)
    args = parser.parse_args()
    result = extract_ifc_dataset(args.ifc_path, args.glb_path)
    with args.json_path.open("w", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    main()
