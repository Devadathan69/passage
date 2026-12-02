"""Shared bounds and scoped traversal for native IFC discovery and conversion."""

import hashlib
from pathlib import Path

import ifcopenshell

from passage.storage.validation import MAX_UPLOAD_BYTES

MAX_PRODUCTS = 2000


def open_ifc(path: Path, sha256: str, size_bytes: int):
    with path.open("rb") as stream:
        raw = stream.read(MAX_UPLOAD_BYTES + 1)
    if not raw or len(raw) > MAX_UPLOAD_BYTES or len(raw) != size_bytes:
        raise ValueError("IFC size differs from the registered artifact or exceeds its limit.")
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError("IFC content digest differs from the registered artifact.")
    return ifcopenshell.file.from_string(raw.decode("utf-8-sig"))


def storey_products(storey):
    pending = [storey]
    visited = {storey}
    products = set()
    while pending:
        item = pending.pop()
        related = []
        for inverse, attribute in (
            ("ContainsElements", "RelatedElements"),
            ("IsDecomposedBy", "RelatedObjects"),
            ("IsNestedBy", "RelatedObjects"),
            ("HasSurfaceFeatures", "RelatedSurfaceFeatures"),
        ):
            for relation in getattr(item, inverse, ()):
                related.extend(getattr(relation, attribute) or ())
        for inverse, attribute in (
            ("HasOpenings", "RelatedOpeningElement"),
            ("HasFillings", "RelatedBuildingElement"),
        ):
            related.extend(getattr(rel, attribute) for rel in getattr(item, inverse, ()))
        for child in related:
            if child is None or child in visited or child.is_a("IfcBuildingStorey"):
                continue
            visited.add(child)
            if len(visited) > MAX_PRODUCTS + 1:
                raise ValueError("Storey exceeds the 2,000-object import limit.")
            pending.append(child)
            if child.is_a("IfcProduct") and not child.is_a("IfcPort"):
                products.add(child)
    return sorted(products, key=lambda product: product.id())


def planning_role(product, *, explicit_mapping: bool = False):
    if product.is_a("IfcSlab") and (
        explicit_mapping or getattr(product, "PredefinedType", None) == "FLOOR"
    ):
        return "FLOOR"
    for ifc_class, role in (
        ("IfcOpeningElement", "OPENING"),
        ("IfcSpace", "SPACE"),
        ("IfcWall", "OBSTACLE"),
        ("IfcColumn", "OBSTACLE"),
        ("IfcFurniture", "OBSTACLE"),
        ("IfcDoor", "OBSTACLE"),
        ("IfcWindow", "OBSTACLE"),
    ):
        if product.is_a(ifc_class):
            return role
    if product.is_a("IfcDistributionElement") and explicit_mapping:
        return "EQUIPMENT"
    if any(
        product.is_a(ifc_class)
        for ifc_class in (
            "IfcElectricFlowStorageDevice",
            "IfcTransformer",
            "IfcChiller",
            "IfcPump",
            "IfcBoiler",
        )
    ):
        # Placement supplies potential collision context only. Movement needs separate evidence.
        return "OBSTACLE"
    return "UNCLASSIFIED"
