# Atlas IFC4 model

`atlas.ifc` is a team-authored synthetic single-storey model in metres. Its receiving area connects through a turn to the plant room. A real `IfcRelVoidsElement` cuts a 1.60 m entrance in the permanent wall. A separate planned partition and a movable crate have their own geometry and entity bindings. No route or dependency outcome is stored in the source IFC.

`model-inputs.json` declares the supported storey, exact GlobalId bindings, independently authored 2.8 m route height limit, start and destination poses and two synthetic permissible intervention windows. Those windows are planning assumptions for the fictional project. The tested importer handles prismatic, single-floor collision geometry and preserves exact tessellated triangles for display. Unresolved identities or unsupported geometry require review.

Rebuild the IFC using `python data/atlas/ifc/author.py` with the intelligence dependencies installed. From the repository root, set `PYTHONPATH` to `backend` and run `python -m benchmarks.workspace --glb var/atlas.glb` to export the same geometry used for planning in glTF 2.0 binary format. Each node includes its canonical UUID and original IFC GlobalId in its node name.
