"""IFC source conversion for the viewer and planner."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .glb import glb_bytes
    from .importer import parse_ifc

__all__ = ["glb_bytes", "parse_ifc"]


def __getattr__(name):
    # Inspection contracts can be imported in workers without the native dependencies.
    if name == "glb_bytes":
        from .glb import glb_bytes

        return glb_bytes
    if name == "parse_ifc":
        from .importer import parse_ifc

        return parse_ifc
    raise AttributeError(name)
