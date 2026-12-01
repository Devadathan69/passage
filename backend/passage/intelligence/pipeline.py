"""Future analysis composition without database, HTTP or artifact persistence."""

from passage.contracts.analysis import AnalysisBundle
from passage.contracts.snapshot import AnalysisScope, ProjectSnapshot

from .errors import EngineNotImplemented


def run_analysis(snapshot: ProjectSnapshot, scope: AnalysisScope) -> AnalysisBundle:
    """Evaluate an explicit snapshot and scope and return reviewable proposals."""
    raise EngineNotImplemented("run_analysis")
