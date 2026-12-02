from uuid import uuid4

import pytest

from benchmarks.atlas import atlas_model
from passage.application.commands import PlanningContextCommand
from passage.application.errors import PassageError
from passage.application.planning import apply_planning_context


def test_planning_reassigns_equipment_and_keeps_other_version():
    fixture, _, _ = atlas_model()
    parent = fixture.snapshot
    original = parent.movements[0]
    new_activity = next(item for item in parent.activities if item.activity_id != original.activity_id)
    proposal = original.model_copy(update={"activity_id": new_activity.activity_id})
    request = PlanningContextCommand(
        expected_world_version=parent.world_version, confirmed=True, movement=proposal,
    )

    updated, event = apply_planning_context(parent, request, uuid4())
    assert updated.world_version == parent.world_version + 1
    assert event.evidence_ids == sorted(set(original.evidence_ids))
    assert event.kind == "PLANNING_CONTEXT_SET"
    assert [item for item in updated.movements if item.equipment_id == proposal.equipment_id] == [proposal]
    assert parent.movements[0] == original

    unscoped = request.model_copy(update={"movement": proposal.model_copy(update={"evidence_ids": [uuid4()]})})
    with pytest.raises(PassageError, match="evidence must belong"):
        apply_planning_context(parent, unscoped, uuid4())
