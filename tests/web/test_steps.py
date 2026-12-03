"""progress_steps maps a job's status and stage to five immutable steps."""

import dataclasses

import pytest

from exit_archive.web.steps import Step, progress_steps

LABELS = (
    "Connect to Harvest",
    "Copy records",
    "Download receipts and PDFs",
    "Pack the zip",
    "Ready",
)
STAGE_TO_INDEX = {
    "accounts": 0,
    "company": 0,
    "records": 1,
    "files": 2,
    "archive": 3,
    "done": 4,
}


def states(status: str, stage: str | None) -> tuple[str, ...]:
    return tuple(s.state for s in progress_steps(status, stage))


def test_labels_are_in_order() -> None:
    assert tuple(s.label for s in progress_steps("running", "records")) == LABELS


@pytest.mark.parametrize("stage", [None, "records", "bogus", *STAGE_TO_INDEX])
def test_queued_is_all_todo(stage: str | None) -> None:
    assert states("queued", stage) == ("todo",) * 5


@pytest.mark.parametrize("stage", [None, "records", "bogus"])
def test_expired_is_empty(stage: str | None) -> None:
    assert progress_steps("expired", stage) == ()


def test_unknown_status_is_empty() -> None:
    assert progress_steps("weird", "records") == ()


@pytest.mark.parametrize(("stage", "idx"), STAGE_TO_INDEX.items())
def test_running_marks_the_stage_current(stage: str, idx: int) -> None:
    expected = tuple("done" if i < idx else "current" if i == idx else "todo" for i in range(5))
    assert states("running", stage) == expected


@pytest.mark.parametrize("stage", [None, "", "nonsense"])
def test_running_none_or_unknown_stage_is_step_one_current(stage: str | None) -> None:
    assert states("running", stage) == ("current", "todo", "todo", "todo", "todo")


@pytest.mark.parametrize("stage", [None, "records", "bogus"])
def test_done_is_all_done(stage: str | None) -> None:
    assert states("done", stage) == ("done",) * 5


@pytest.mark.parametrize(("stage", "idx"), STAGE_TO_INDEX.items())
def test_failed_marks_the_last_stage_failed(stage: str, idx: int) -> None:
    expected = tuple("done" if i < idx else "failed" if i == idx else "todo" for i in range(5))
    assert states("failed", stage) == expected


@pytest.mark.parametrize("stage", [None, "nonsense"])
def test_failed_none_or_unknown_stage_fails_step_one(stage: str | None) -> None:
    assert states("failed", stage) == ("failed", "todo", "todo", "todo", "todo")


def test_exactly_one_current_when_running() -> None:
    for stage in (*STAGE_TO_INDEX, None, "x"):
        assert states("running", stage).count("current") == 1


def test_result_is_immutable() -> None:
    steps = progress_steps("running", "records")
    assert isinstance(steps, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        steps[0].state = "failed"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        steps[0].label = "x"  # type: ignore[misc]
    assert isinstance(steps[0], Step)


def test_calls_do_not_share_state() -> None:
    assert progress_steps("running", "records") == progress_steps("running", "records")
    assert progress_steps("running", "files") != progress_steps("running", "records")
