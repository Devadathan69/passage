"""Propose a reviewable observation from object-only calibrated capture."""

from passage.contracts.geometry import CaptureInput, ObservationProposal

from ..errors import EngineNotImplemented


def calibrate_observation(input: CaptureInput) -> ObservationProposal:
    """Propose a reviewable observation from object-only calibrated capture."""
    raise EngineNotImplemented("calibrate_observation")
