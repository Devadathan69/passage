"""Shared bounds and scoped traversal for native IFC discovery and conversion."""

import hashlib
import os
import shutil
from codecs import BOM_UTF8
from pathlib import Path
from tempfile import TemporaryDirectory

import ifcopenshell

MAX_PRODUCTS = 2000


def open_ifc(path: Path, sha256: str, size_bytes: int):
    with path.open("rb") as stream:
        if size_bytes <= 0 or os.fstat(stream.fileno()).st_size != size_bytes:
            raise ValueError("IFC size differs from the registered artifact.")
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha256:
            raise ValueError("IFC content digest differs from the registered artifact.")
    return read_step_ifc(path)


def read_step_ifc(path: Path, *, scratch_dir: Path | None = None):
    """Load a STEP file lazily, including exports with an optional UTF-8 BOM."""
    try:
        with path.open("rb") as stream:
            if stream.read(len(BOM_UTF8)) != BOM_UTF8:
                return ifcopenshell.open(path, format=".ifc", lazy=True)
            # The native reader requires the STEP header at byte zero.
            with TemporaryDirectory(dir=scratch_dir) as directory:
                normalized = Path(directory) / "model.ifc"
                with normalized.open("wb") as output:
                    shutil.copyfileobj(stream, output, length=1024 * 1024)
                return ifcopenshell.open(normalized, format=".ifc", lazy=True)
    except ifcopenshell.Error as exc:
        raise ValueError("Unable to read the IFC STEP file.") from exc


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
