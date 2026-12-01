"""Evaluate hypothetical candidates and preserve any unresolved requirements."""

from passage.contracts.analysis import RecoveryInput, RecoveryResult

from ..errors import EngineNotImplemented


def evaluate_recovery(input: RecoveryInput) -> RecoveryResult:
    """Evaluate hypothetical candidates and preserve any unresolved requirements."""
    raise EngineNotImplemented("evaluate_recovery")
