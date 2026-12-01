"""Propagate changes through supported schedule and functional relationships."""

from passage.contracts.analysis import ImpactAnalysisInput, ImpactAnalysisResult

from ..errors import EngineNotImplemented


def analyze_impact(input: ImpactAnalysisInput) -> ImpactAnalysisResult:
    """Propagate changes through supported schedule and functional relationships."""
    raise EngineNotImplemented("analyze_impact")
