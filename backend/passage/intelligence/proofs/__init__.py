"""Propose evidence-backed relationships from explicit before and after checks."""

from passage.contracts.analysis import DependencyDiscoveryInput, DependencyDiscoveryResult

from ..errors import EngineNotImplemented


def discover_dependencies(input: DependencyDiscoveryInput) -> DependencyDiscoveryResult:
    """Propose evidence-backed relationships from explicit before and after checks."""
    raise EngineNotImplemented("discover_dependencies")
