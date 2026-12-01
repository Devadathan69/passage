"""Evaluate deterministic constraints and return explainable findings."""

from passage.contracts.analysis import ConstraintCheckInput, ConstraintCheckResult

from ..errors import EngineNotImplemented


def detect_anomalies(input: ConstraintCheckInput) -> ConstraintCheckResult:
    """Evaluate deterministic constraints and return explainable findings."""
    raise EngineNotImplemented("detect_anomalies")
