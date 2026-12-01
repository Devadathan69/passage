"""Parse validated IFC evidence into normalized geometry and mesh metadata."""

from passage.contracts.geometry import GeometryImportResult, IfcImportInput

from ..errors import EngineNotImplemented


def parse_ifc(input: IfcImportInput) -> GeometryImportResult:
    """Parse validated IFC evidence into normalized geometry and mesh metadata."""
    raise EngineNotImplemented("parse_ifc")
