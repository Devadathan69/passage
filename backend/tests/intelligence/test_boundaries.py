import json
import struct
from datetime import timedelta
from math import pi

from shapely import box

from benchmarks.atlas import atlas_model
from benchmarks.run import case
from passage.contracts.analysis import DependencyDiscoveryInput
from passage.intelligence.bim import glb_bytes
from passage.intelligence.proofs import discover_dependencies
from passage.intelligence.spatial import plan_move
from passage.intelligence.support import identity, scope


def test_lattice_finds_a_detour_and_keeps_exhaustion_distinct_from_a_cut():
    data=case(2,[1.2,.5,.05])
    data.resolution_m=.5
    data.rotation_step_rad=pi/2
    data.time_limit_s=6
    floor,wall,_=data.geometry.elements
    obstacle=wall.model_copy(update={"footprint":list(box(4.5,2.4,5.5,3.6).exterior.coords)})
    data.geometry.elements=[floor,obstacle]
    result=plan_move(data)
    assert result.status=="FEASIBLE_IN_MODEL" and "SE(2)" in result.explored_domain
    assert any(abs(p.y_m-3)>.6 for p in result.poses)
    data.target.x_m=7.5
    obstacle.footprint=list(box(5.8,1.2,9.3,4.8).exterior.coords)
    obstacle.holes=[list(box(6.2,1.6,8.9,4.4).exterior.coords)]
    data.resolution_m=1.0
    assert plan_move(data).status=="NO_PATH_FOUND"
    data.time_limit_s=.000001
    assert plan_move(data).status=="INCONCLUSIVE"


def test_reopening_creates_another_access_option():
    s=atlas_model()[0].snapshot
    change=s.planned_site_changes[0]
    s.planned_site_changes.append(change.model_copy(update={"kind":"REMOVE_OBSTACLE",
        "effective_at":change.effective_at+timedelta(days=2),"change_id":identity(s.project_id,"reopening")}))
    discovered=discover_dependencies(DependencyDiscoveryInput(**scope(s),snapshot=s))
    assert not discovered.proposed_relationships and not discovered.proofs


def test_glb_is_a_real_y_up_indexed_mesh_with_canonical_node_identity():
    _,result,_=atlas_model()
    data=glb_bytes(result.meshes)
    assert struct.unpack_from("<4sII",data)==(b"glTF",2,len(data))
    size,kind=struct.unpack_from("<I4s",data,12)
    assert kind==b"JSON"
    doc=json.loads(data[20:20+size])
    assert len(doc["nodes"])==len(result.meshes)
    assert doc["nodes"][0]["extras"]["entity_id"]==str(result.meshes[0].entity_id)
    start=28+size
    x,y,z=result.meshes[0].vertices_m[0]
    import pytest
    assert struct.unpack_from("<fff",data,start)==pytest.approx([x,z,-y])
