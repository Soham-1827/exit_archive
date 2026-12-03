"""Map a job's status and stage to the five steps shown on the progress page."""

from dataclasses import dataclass

LABELS: tuple[str, ...] = (
    "Connect to Harvest",
    "Copy records",
    "Download receipts and PDFs",
    "Pack the zip",
    "Ready",
)
_STAGE_INDEX = {
    "accounts": 0,
    "company": 0,
    "records": 1,
    "files": 2,
    "archive": 3,
    "done": 4,
}


@dataclass(frozen=True)
class Step:
    label: str
    state: str  # "done", "current", "todo" or "failed"


def _build(index: int, marked: str) -> tuple[Step, ...]:
    """Steps before ``index`` are done, ``index`` gets ``marked``, the rest are todo."""
    return tuple(
        Step(label, "done" if i < index else marked if i == index else "todo")
        for i, label in enumerate(LABELS)
    )


def progress_steps(status: str, stage: str | None) -> tuple[Step, ...]:
    """Never raises: an unknown stage counts as the first step."""
    if status == "queued":
        return tuple(Step(label, "todo") for label in LABELS)
    if status == "done":
        return tuple(Step(label, "done") for label in LABELS)
    if status not in ("running", "failed"):
        return ()
    index = _STAGE_INDEX.get(stage or "", 0)
    return _build(index, "current" if status == "running" else "failed")
