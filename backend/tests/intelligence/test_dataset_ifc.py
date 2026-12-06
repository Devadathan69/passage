import json
import struct
from codecs import BOM_UTF8
from pathlib import Path

import ifcopenshell
import ifcopenshell.guid

from passage.intelligence.bim.dataset import extract_ifc_dataset

ATLAS = Path(__file__).resolve().parents[3] / "data" / "atlas" / "ifc" / "atlas.ifc"


def test_ifc_dataset_preserves_graph_and_mesh_identity(tmp_path):
    model = ifcopenshell.open(ATLAS)
    step_guid = ifcopenshell.guid.new()
    first = model.create_entity(
        "IfcTask",
        GlobalId=step_guid,
        Name="Prepare cabinet",
        IsMilestone=False,
        TaskTime=model.create_entity("IfcTaskTime", ScheduleStart="2026-12-12T08:00:00"),
    )
    second = model.create_entity(
        "IfcTask", GlobalId=step_guid, Name="Install cabinet", IsMilestone=False
    )
    sequence = model.create_entity(
        "IfcRelSequence",
        GlobalId=ifcopenshell.guid.new(),
        RelatingProcess=first,
        RelatedProcess=second,
        SequenceType="FINISH_START",
    )
    source = tmp_path / "source.ifc"
    artifact = tmp_path / "preview.glb"
    model.write(source)
    source.write_bytes(BOM_UTF8 + source.read_bytes())

    result = extract_ifc_dataset(source, artifact)

    nodes = {node["step_id"]: node for node in result["nodes"]}
    predecessors = [edge for edge in result["edges"] if edge["kind"] == "PRECEDES"]
    assert predecessors == [
        {
            "source": f"step-{first.id()}",
            "target": f"step-{second.id()}",
            "kind": "PRECEDES",
            "ifc_type": "IfcRelSequence",
            "step_id": sequence.id(),
            "global_id": sequence.GlobalId,
            "sequence_type": "FINISH_START",
        }
    ]
    assert nodes[first.id()]["global_id"] == nodes[second.id()]["global_id"] == step_guid
    assert nodes[first.id()]["schedule_times"][0]["planned_start"] == {
        "value": "2026-12-12T08:00:00",
    }
    assert result["frame"]["kind"] == "LOCAL_ENGINEERING"
    registration = result["frame"]["local_registration"]
    assert len(registration["root_signature"]) == 64
    assert [root["kind"] for root in registration["roots"]] == [
        "IfcProject",
        "IfcSite",
        "IfcBuilding",
    ]
    assert all(
        nodes[anchor["step_id"]]["id"] == anchor["global_id"] for anchor in registration["anchors"]
    )
    assert result["geometry"]["present"]
    packed = artifact.read_bytes()
    magic, version, length, json_length = struct.unpack_from("<4sIII", packed)
    assert (magic, version, length) == (b"glTF", 2, len(packed))
    gltf = json.loads(packed[20 : 20 + json_length])
    meshes = {node["extras"]["entity_id"]: node["name"] for node in gltf["nodes"]}
    assert meshes == {
        node["id"]: node["mesh_node_id"] for node in nodes.values() if node["mesh_node_id"]
    }
    assert any(node.get("storey_id") for node in nodes.values() if node["mesh_node_id"])


def test_ifc_dataset_records_explicit_map_transform_separately_from_preview_origin(tmp_path):
    model = ifcopenshell.open(ATLAS)
    metre = next(unit for unit in model.by_type("IfcSIUnit") if unit.UnitType == "LENGTHUNIT")
    crs = model.create_entity("IfcProjectedCRS", Name="EPSG:28992", MapUnit=metre)
    wcs = model.by_type("IfcGeometricRepresentationContext", include_subtypes=False)[0]
    conversion = model.create_entity(
        "IfcMapConversion",
        SourceCRS=wcs,
        TargetCRS=crs,
        Eastings=155000.0,
        Northings=463000.0,
        OrthogonalHeight=12.0,
        XAxisAbscissa=0.0,
        XAxisOrdinate=1.0,
        Scale=1.0,
    )
    source = tmp_path / "georeferenced.ifc"
    model.write(source)

    result = extract_ifc_dataset(source, tmp_path / "preview.glb")

    frame = result["frame"]
    assert frame.pop("local_registration")
    assert frame == {
        "kind": "MAP_CONVERSION",
        "crs": "EPSG:28992",
        "map_unit": "METRE",
        "operation_step_id": conversion.id(),
        "crs_step_id": crs.id(),
        "local_metres_to_map": [
            [0.0, -1.0, 0.0, 155000.0],
            [1.0, 0.0, 0.0, 463000.0],
            [0.0, 0.0, 1.0, 12.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
    }
