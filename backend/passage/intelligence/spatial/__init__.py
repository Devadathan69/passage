"""Evaluate rigid-body motion under the selected world's modeled constraints."""

from passage.contracts.analysis import AccessWindowInput, AccessWindowResult
from passage.contracts.geometry import MotionPlanningInput, MotionPlanningResult

from ..errors import EngineNotImplemented


def plan_move(input: MotionPlanningInput) -> MotionPlanningResult:
    """Evaluate rigid-body motion under the selected world's modeled constraints."""
    raise EngineNotImplemented("plan_move")


def find_access_windows(input: AccessWindowInput) -> AccessWindowResult:
    """Evaluate feasible intervals for the full duration of a movement."""
    raise EngineNotImplemented("find_access_windows")
