"""The word-level diff of two wordings of a section (task 13.2, D8). Pure, on `difflib`.

The heading and each subsection are compared word by word, subsections matched by position (the
number a reader sees: the first subsection is 1). A subsection only one wording has is shown as
added or removed whole. The output is runs of equal, inserted and deleted text; the runs of a
subsection rebuild the older wording without the inserts and the newer one without the deletes.
Only the corpus's own words appear: nothing here says what a change means.
"""

import re
from collections.abc import Sequence
from difflib import SequenceMatcher
from enum import StrEnum

from raindeer.domain.base import DomainModel

# A word with the whitespace after it (leading whitespace stays with the first word), so runs
# join back to the text and a changed word doesn't match on a space.
_WORD = re.compile(r"\s*\S+\s*|\s+")


class DiffKind(StrEnum):
    EQUAL = "equal"
    INSERT = "insert"
    DELETE = "delete"


class SubsectionChange(StrEnum):
    UNCHANGED = "unchanged"
    CHANGED = "changed"
    ADDED = "added"
    REMOVED = "removed"


class DiffRun(DomainModel):
    kind: DiffKind
    text: str


class SubsectionDiff(DomainModel):
    number: int
    change: SubsectionChange
    runs: list[DiffRun]


class SectionDiff(DomainModel):
    heading: list[DiffRun]
    subsections: list[SubsectionDiff]
    changed: bool


def diff_wordings(
    old_heading: str | None,
    old_subsections: Sequence[str],
    new_heading: str | None,
    new_subsections: Sequence[str],
) -> SectionDiff:
    """The older wording's heading and subsections against the newer one's."""
    heading = _runs(old_heading or "", new_heading or "")
    subsections = [
        _subsection(
            number,
            old_subsections[number - 1] if number <= len(old_subsections) else None,
            new_subsections[number - 1] if number <= len(new_subsections) else None,
        )
        for number in range(1, max(len(old_subsections), len(new_subsections)) + 1)
    ]
    changed = any(run.kind is not DiffKind.EQUAL for run in heading) or any(
        subsection.change is not SubsectionChange.UNCHANGED for subsection in subsections
    )
    return SectionDiff(heading=heading, subsections=subsections, changed=changed)


def _subsection(number: int, old: str | None, new: str | None) -> SubsectionDiff:
    if old is None and new is not None:
        return SubsectionDiff(
            number=number,
            change=SubsectionChange.ADDED,
            runs=_runs("", new),
        )
    if new is None and old is not None:
        return SubsectionDiff(number=number, change=SubsectionChange.REMOVED, runs=_runs(old, ""))
    runs = _runs(old or "", new or "")
    changed = any(run.kind is not DiffKind.EQUAL for run in runs)
    return SubsectionDiff(
        number=number,
        change=SubsectionChange.CHANGED if changed else SubsectionChange.UNCHANGED,
        runs=runs,
    )


def _runs(old: str, new: str) -> list[DiffRun]:
    """Runs turning `old` into `new`; a replaced stretch is its deletion, then its insertion."""
    old_words, new_words = _WORD.findall(old), _WORD.findall(new)
    runs: list[DiffRun] = []
    matcher = SequenceMatcher(None, old_words, new_words, autojunk=False)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            _add(runs, DiffKind.EQUAL, "".join(old_words[old_start:old_end]))
            continue
        _add(runs, DiffKind.DELETE, "".join(old_words[old_start:old_end]))
        _add(runs, DiffKind.INSERT, "".join(new_words[new_start:new_end]))
    return runs


def _add(runs: list[DiffRun], kind: DiffKind, text: str) -> None:
    if not text:
        return
    if runs and runs[-1].kind is kind:
        runs[-1] = DiffRun(kind=kind, text=runs[-1].text + text)
    else:
        runs.append(DiffRun(kind=kind, text=text))
