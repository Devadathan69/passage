"""Rebuild the original synthetic IFC4 fixture. Coordinates below are in model metres."""

from pathlib import Path
from uuid import UUID, uuid5

import ifcopenshell
import ifcopenshell.guid

PROJECT = UUID("1de0f05f-4b52-5f01-acdf-56e41055fef7")


def build():
    model = ifcopenshell.file(schema="IFC4")
    create = model.create_entity

    def guid(tag):
        return ifcopenshell.guid.compress(uuid5(PROJECT, "atlas-ifc/" + tag).hex)

    def point(coords):
        return create("IfcCartesianPoint", tuple(float(n) for n in coords))

    def axes(x=0, y=0, z=0):
        return create("IfcAxis2Placement3D", point((x, y, z)))

    def place(parent=None, xyz=(0, 0, 0)):
        return create("IfcLocalPlacement", parent, axes(*xyz))

    up = create("IfcDirection", (0.0, 0.0, 1.0))
    context = create("IfcGeometricRepresentationContext", None, "Model", 3, 1e-6, axes())
    units = create("IfcUnitAssignment", [create("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")])
    project = create(
        "IfcProject",
        GlobalId=guid("project"),
        Name="Project Atlas (synthetic)",
        RepresentationContexts=[context],
        UnitsInContext=units,
    )
    structure = []
    for kind, tag in [
        ("IfcSite", "SITE-ATLAS"),
        ("IfcBuilding", "BUILDING-ATLAS"),
        ("IfcBuildingStorey", "LEVEL-ATLAS-01"),
    ]:
        parent = structure[-1] if structure else project
        item = create(
            kind,
            GlobalId=guid(tag),
            Name=tag,
            CompositionType="ELEMENT",
            ObjectPlacement=place(getattr(parent, "ObjectPlacement", None)),
        )
        create(
            "IfcRelAggregates",
            GlobalId=guid("contains/" + tag),
            RelatingObject=parent,
            RelatedObjects=[item],
        )
        structure.append(item)
    storey = structure[-1]
    contents, rooms = [], []

    def rect(w, h):
        return [(0, 0), (w, 0), (w, h), (0, h)]

    def product(kind, tag, xyz, ring, depth):
        line = create("IfcPolyline", [point(p) for p in [*ring, ring[0]]])
        profile = create("IfcArbitraryClosedProfileDef", "AREA", None, line)
        solid = create("IfcExtrudedAreaSolid", profile, axes(), up, float(depth))
        shape = create("IfcShapeRepresentation", context, "Body", "SweptSolid", [solid])
        body = create("IfcProductDefinitionShape", None, None, [shape])
        item = create(
            kind,
            GlobalId=guid(tag),
            Name=tag,
            Representation=body,
            ObjectPlacement=place(storey.ObjectPlacement, xyz),
        )
        if kind == "IfcSpace":
            rooms.append(item)
        elif kind != "IfcOpeningElement":
            contents.append(item)
        return item

    floor = [(0, 0), (10, 0), (10, 10), (5, 10), (5, 4), (0, 4)]
    product("IfcSlab", "FLOOR-01", (0, 0, -0.15), floor, 0.15)
    for tag, x, y, w, h in [
        ("ROOM-RECEIVING", 0, 0, 3, 4),
        ("CORRIDOR-01", 3, 0, 2, 4),
        ("TURN-01", 5, 0, 5, 4),
        ("ROOM-ELECTRICAL", 5, 4, 5, 2),
        ("ROOM-PLANT", 5, 6.2, 5, 3.8),
    ]:
        product("IfcSpace", tag, (x, y, 0), rect(w, h), 3)
    wall = product("IfcWall", "WALL-PLANT", (5, 6, 0), rect(5, 0.20), 3)
    opening = product("IfcOpeningElement", "OPENING-01", (6.7, 5.95, -0.02), rect(1.60, 0.30), 3.04)
    create(
        "IfcRelVoidsElement",
        GlobalId=guid("void/plant"),
        RelatingBuildingElement=wall,
        RelatedOpeningElement=opening,
    )
    product("IfcWall", "PARTITION-01", (7.6, 6, 0), rect(0.7, 0.2), 3)
    product("IfcElectricFlowStorageDevice", "ASSET-UPS-01", (0.6, 1.4, 0), rect(2, 1.2), 2.1)
    product("IfcFurniture", "CRATE-01", (8.6, 8.8, 0), rect(1.2, 0.8), 0.6)
    create(
        "IfcRelContainedInSpatialStructure",
        GlobalId=guid("storey/elements"),
        RelatedElements=contents,
        RelatingStructure=storey,
    )
    create(
        "IfcRelAggregates",
        GlobalId=guid("storey/spaces"),
        RelatingObject=storey,
        RelatedObjects=rooms,
    )
    header = model.header.file_name
    header.name, header.time_stamp = "atlas.ifc", "2026-12-01T09:30:00"
    header.author, header.organization = ("PASSAGE",), ("Project Atlas synthetic fixture",)
    header.preprocessor_version = header.originating_system = "PASSAGE Atlas author 1"
    return model


if __name__ == "__main__":
    Path(__file__).with_name("atlas.ifc").write_text(
        build().to_string(), encoding="ascii", newline="\n"
    )
