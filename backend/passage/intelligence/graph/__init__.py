"""Typed graph projection boundary for NetworkX computation."""

from passage.contracts.analysis import GraphProjection
from passage.contracts.snapshot import ProjectSnapshot

from ..errors import EngineNotImplemented


def build_graph(snapshot: ProjectSnapshot) -> GraphProjection:
    """Project active, typed world records into a directed multigraph."""
    raise EngineNotImplemented("build_graph")
