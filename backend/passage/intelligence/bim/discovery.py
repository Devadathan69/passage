"""Discover selected IFC identities and source-native semantics before conversion."""

from collections import Counter, defaultdict
from math import isfinite
from pathlib import Path
from re import fullmatch

import ifcopenshell.util.unit as unit_util

from .preflight import IfcEntity, IfcPreflight, IfcProperty, IfcRelation
from .source import open_ifc, planning_role, storey_products

MAX_STOREYS = 100
MAX_SEMANTIC_RECORDS = 8000


def _label(value):
    return value if isinstance(value, str) and value.strip() and len(value) <= 240 else None


def _entity(item, parents=(), *, render=False):
    role = planning_role(item) if render else None
    canonical_type = "ELEMENT"
    for ifc_class, entity_type in (
        ("IfcProject", "PROJECT"),
        ("IfcBuildingStorey", "STOREY"),
        ("IfcSpace", "SPACE"),
        ("IfcOpeningElement", "OPENING"),
        ("IfcSystem", "SYSTEM"),
        ("IfcElectricFlowStorageDevice", "ASSET"),
        ("IfcTransformer", "ASSET"),
        ("IfcChiller", "ASSET"),
        ("IfcPump", "ASSET"),
        ("IfcBoiler", "ASSET"),
    ):
        if item.is_a(ifc_class):
            canonical_type = entity_type
            break
    if canonical_type == "ELEMENT" and role == "OBSTACLE":
        canonical_type = "OBSTACLE"
    return IfcEntity(
        global_id=item.GlobalId,
        step_id=item.id(),
        ifc_class=item.is_a(),
        canonical_type=canonical_type,
        planning_role=role,
        name=_label(item.Name),
        tag=_label(getattr(item, "Tag", None)),
        parent_global_ids=sorted(parent.GlobalId for parent in parents),
        has_representation=bool(item.Representation) if render else None,
    )


def _semantics(model, scope):
    for rel in model.by_type("IfcRelContainedInSpatialStructure"):
        for member in rel.RelatedElements or ():
            if member in scope and rel.RelatingStructure in scope:
                yield rel, member, rel.RelatingStructure, "LOCATED_IN", {}
    for rel in model.by_type("IfcRelAggregates"):
        for member in rel.RelatedObjects or ():
            if member in scope and rel.RelatingObject in scope:
                yield rel, member, rel.RelatingObject, "PART_OF", {}
    for rel in model.by_type("IfcRelVoidsElement"):
        if rel.RelatingBuildingElement in scope and rel.RelatedOpeningElement in scope:
            yield rel, rel.RelatingBuildingElement, rel.RelatedOpeningElement, "HAS_OPENING", {}
    for rel in model.by_type("IfcRelFillsElement"):
        if rel.RelatedBuildingElement in scope and rel.RelatingOpeningElement in scope:
            yield rel, rel.RelatedBuildingElement, rel.RelatingOpeningElement, "LOCATED_IN", {}

    for rel in model.by_type("IfcRelAssignsToGroup"):
        if rel.RelatingGroup not in scope or not rel.RelatingGroup.is_a("IfcSystem"):
            continue
        for member in rel.RelatedObjects or ():
            if member in scope:
                yield rel, member, rel.RelatingGroup, "PART_OF", {}

    owners = defaultdict(lambda: defaultdict(set))
    for rel in model.by_type("IfcRelNests"):
        if rel.RelatingObject in scope:
            for related in rel.RelatedObjects or ():
                if related.is_a("IfcPort"):
                    owners[related][rel.RelatingObject].add(rel.GlobalId)
    for rel in model.by_type("IfcRelConnectsPortToElement"):
        if rel.RelatedElement in scope:
            owners[rel.RelatingPort][rel.RelatedElement].add(rel.GlobalId)
    for rel in model.by_type("IfcRelConnectsPorts"):
        port_a, port_b = rel.RelatingPort, rel.RelatedPort
        if len(owners[port_a]) != 1 or len(owners[port_b]) != 1:
            continue
        (source,), (target,) = owners[port_a], owners[port_b]
        if source == target:
            continue
        flows = getattr(port_a, "FlowDirection", None), getattr(port_b, "FlowDirection", None)
        if flows == ("SINK", "SOURCE"):
            source, target = target, source
            port_a, port_b = port_b, port_a
        direction = (
            "SOURCE_TO_SINK" if flows in {("SOURCE", "SINK"), ("SINK", "SOURCE")} else "UNSPECIFIED"
        )
        yield (
            rel,
            source,
            target,
            "CONNECTS_TO",
            {
                "source_port_global_id": port_a.GlobalId,
                "target_port_global_id": port_b.GlobalId,
                "direction": direction,
            },
        )


def _property(model, prop):
    if prop.is_a("IfcQuantityLength"):
        value = prop.LengthValue
        is_length = True
    elif prop.is_a("IfcPropertySingleValue") and prop.NominalValue is not None:
        value = prop.NominalValue.wrappedValue
        is_length = prop.NominalValue.is_a() in {
            "IfcLengthMeasure",
            "IfcPositiveLengthMeasure",
            "IfcNonNegativeLengthMeasure",
        }
    else:
        return None
    if type(value) not in {str, bool, int, float}:
        return None
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, str) and len(value) > 500:
        return None
    unit = unit_util.get_property_unit(prop, model)
    # Normalize only lengths with a recognized explicit or project-default SI unit.
    value_m = None
    if (
        is_length
        and type(value) in {int, float}
        and unit is not None
        and unit.is_a("IfcSIUnit")
        and unit.UnitType == "LENGTHUNIT"
        and unit.Name == "METRE"
    ):
        value_m = value * unit_util.get_prefix_multiplier(unit.Prefix)
        if not isfinite(value_m):
            return None
    return value, unit_util.get_full_unit_name(unit) if unit is not None else None, value_m


def _properties(model, scope):
    for relation in model.by_type("IfcRelDefinesByProperties"):
        definition = relation.RelatingPropertyDefinition
        if not hasattr(definition, "is_a"):
            # IFC4 set-valued definitions are outside the instance-property subset.
            continue
        if definition.is_a("IfcPropertySet"):
            properties = definition.HasProperties
        elif definition.is_a("IfcElementQuantity"):
            properties = definition.Quantities
        else:
            continue
        for entity in relation.RelatedObjects or ():
            if entity not in scope:
                continue
            for prop in properties or ():
                parsed = _property(model, prop)
                if parsed is None or not prop.Name or not definition.Name:
                    continue
                value, unit, value_m = parsed
                yield IfcProperty(
                    entity_global_id=entity.GlobalId,
                    definition_global_id=definition.GlobalId,
                    relationship_global_id=relation.GlobalId,
                    step_id=prop.id(),
                    set_name=definition.Name,
                    name=prop.Name,
                    value=value,
                    source_unit=unit,
                    value_m=value_m,
                )


def inspect_ifc(path: Path, sha256: str, size_bytes: int, storey_global_id: str | None):
    model = open_ifc(path, sha256, size_bytes)
    result = IfcPreflight(artifact_sha256=sha256, schema_name=model.schema)
    roots = Counter(root.GlobalId for root in model.by_type("IfcRoot"))
    if any(
        not isinstance(gid, str) or not fullmatch(r"[0-3][0-9A-Za-z_$]{21}", gid) for gid in roots
    ):
        result.review_reasons.append("An IFC record has a missing or malformed GlobalId.")
    if any(count > 1 for count in roots.values()):
        result.review_reasons.append("The IFC contains duplicate GlobalIds.")
    projects = model.by_type("IfcProject")
    if len(projects) != 1:
        result.review_reasons.append("Provide an IFC with one model project namespace.")
    if result.review_reasons:
        return result
    (project,) = projects
    result.project_global_id = project.GlobalId
    unit = unit_util.get_project_unit(model, "LENGTHUNIT")
    if unit is None:
        result.review_reasons.append("The IFC does not declare a length unit.")
    else:
        result.source_unit = unit_util.get_full_unit_name(unit)
    storeys = sorted(model.by_type("IfcBuildingStorey"), key=lambda item: item.id())
    if len(storeys) > MAX_STOREYS:
        result.review_reasons.append("The IFC exceeds the 100-storey inspection limit.")
        return result
    result.storeys = [_entity(storey) for storey in storeys]
    candidates = [s for s in storeys if storey_global_id in (None, s.GlobalId)]
    if len(candidates) != 1:
        result.review_reasons.append("Select exactly one building storey by its original GlobalId.")
    if result.review_reasons:
        return result
    (storey,) = candidates
    result.selected_storey_global_id = storey.GlobalId
    try:
        products = set(storey_products(storey))
    except ValueError as error:
        result.review_reasons.append(str(error))
        return result
    scope = {project, storey, *products}
    ancestors = [storey]
    while ancestors:
        child = ancestors.pop()
        for rel in child.Decomposes:
            if rel.is_a("IfcRelAggregates") and rel.RelatingObject not in scope:
                scope.add(rel.RelatingObject)
                ancestors.append(rel.RelatingObject)
        if len(scope) > MAX_SEMANTIC_RECORDS:
            result.review_reasons.append("The IFC exceeds the selected spatial hierarchy limit.")
            return result
    scope.update(
        rel.RelatingGroup
        for rel in model.by_type("IfcRelAssignsToGroup")
        if rel.RelatingGroup is not None
        and rel.RelatingGroup.is_a("IfcSystem")
        and any(member in scope for member in rel.RelatedObjects or ())
    )
    if len(scope) > MAX_SEMANTIC_RECORDS:
        result.review_reasons.append("The IFC exceeds the selected semantic entity limit.")
        return result
    parents = defaultdict(set)
    for rel, source, target, kind, attributes in _semantics(model, scope):
        if kind == "PART_OF" or rel.is_a("IfcRelContainedInSpatialStructure"):
            parents[source].add(target)
        result.relations.append(
            IfcRelation(
                global_id=rel.GlobalId,
                source_global_id=source.GlobalId,
                target_global_id=target.GlobalId,
                ifc_class=rel.is_a(),
                type=kind,
                **attributes,
            )
        )
        if len(result.relations) > MAX_SEMANTIC_RECORDS:
            result.review_reasons.append("The IFC exceeds the selected relationship limit.")
            return result
    for prop in _properties(model, scope):
        result.properties.append(prop)
        if len(result.properties) > MAX_SEMANTIC_RECORDS:
            result.review_reasons.append("The IFC exceeds the selected property limit.")
            return result
    result.entities = [
        _entity(item, parents[item], render=item in products)
        for item in sorted(scope, key=lambda item: item.id())
    ]
    if len(storeys) != 1 or any(
        item not in products and (item.is_a("IfcElement") or item.Representation is not None)
        for item in model.by_type("IfcProduct")
        if not item.is_a("IfcPort")
    ):
        result.coverage_limitations.append(
            "Generic planning coverage requires one storey with every modeled element accounted for."
        )
    for entity in result.entities:
        if entity.planning_role == "UNCLASSIFIED":
            result.limitations.append(
                f"{entity.global_id} has unsupported planning classification {entity.ifc_class}."
            )
        if entity.has_representation is False:
            result.limitations.append(
                f"{entity.global_id} has no declared geometric representation."
            )
    return result
