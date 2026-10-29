"""Scoring the retrieval eval (task 5.13a, ADR-0021): where each question's accepted wordings rank
at each stage, recall@1/5/10 and MRR per language and stage, and the gate.

A hit is a section version, not a section key: the wording of an accepted section in force on the
question's `as_of`. Another wording of the same section counts as a miss (5.6's note on fi-07).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final
from uuid import UUID

from raindeer.domain.corpus import Language

RECALL_AT: Final = (1, 5, 10)
# The gate's n: recall@5 (ADR-0021).
GATE_AT: Final = 5


class Stage(StrEnum):
    FTS = "fts"
    VECTOR = "vector"
    FUSED = "fused"
    RERANKED = "reranked"


@dataclass(frozen=True)
class QuestionRun:
    """One question's results: section version ids per stage, best first."""

    question_id: str
    language: Language
    # The accepted sections' wordings in force on the question's `as_of`.
    accepted: frozenset[UUID]
    stages: Mapping[Stage, Sequence[UUID]]
    # False when the reranker didn't order the results (unavailable, or nothing to rerank).
    reranked: bool
    # Each accepted wording's section, e.g. "938/2014 § 35": the outcomes key on these, never on
    # ids, which are new on every ingest.
    labels: Mapping[UUID, str]

    def __post_init__(self) -> None:
        if set(self.labels) != self.accepted:
            raise ValueError(f"{self.question_id}: every accepted wording needs exactly one label")

    def rank(self, stage: Stage) -> int | None:
        """The 1-based position of the first accepted wording, or None when the stage missed."""
        for position, section_version_id in enumerate(self.stages[stage], 1):
            if section_version_id in self.accepted:
                return position
        return None

    def accepted_ranks(self, stage: Stage) -> dict[str, int | None]:
        """Each accepted wording's 1-based position by its label, None where the stage missed
        it; sorted by label."""
        positions = {id: position for position, id in enumerate(self.stages[stage], 1)}
        ranks = {self.labels[id]: positions.get(id) for id in self.accepted}
        return dict(sorted(ranks.items()))


@dataclass(frozen=True)
class StageScore:
    questions: int
    recall: dict[int, float]
    # Mean reciprocal rank over the stage's whole result list; a miss counts 0.
    mrr: float


@dataclass(frozen=True)
class Gate:
    label: str
    threshold: float
    # None when there was no Finnish question to gate.
    value: float | None

    @property
    def passed(self) -> bool | None:
        return None if self.value is None else self.value >= self.threshold


@dataclass(frozen=True)
class Metrics:
    scores: dict[Language, dict[Stage, StageScore]]
    gate: Gate
    # Questions the reranker didn't order: each one fails the run (ADR-0022 amendment 2026-10-29).
    unreranked: tuple[str, ...]

    @property
    def failed(self) -> bool:
        return self.gate.passed is False or bool(self.unreranked)


GATE_LABEL: Final = "recall@5, Finnish, reranked"


def compute(runs: Sequence[QuestionRun], threshold: float) -> Metrics:
    scores = {
        language: {stage: stage_score(of_language, stage) for stage in Stage}
        for language in Language
        if (of_language := [run for run in runs if run.language == language])
    }
    fin = scores.get(Language.FIN)
    value = None if fin is None else fin[Stage.RERANKED].recall[GATE_AT]
    return Metrics(
        scores=scores,
        gate=Gate(label=GATE_LABEL, threshold=threshold, value=value),
        unreranked=tuple(run.question_id for run in runs if not run.reranked),
    )


def stage_score(runs: Sequence[QuestionRun], stage: Stage) -> StageScore:
    ranks = [run.rank(stage) for run in runs]
    count = len(ranks)
    recall = {n: sum(rank is not None and rank <= n for rank in ranks) / count for n in RECALL_AT}
    mrr = sum(1 / rank for rank in ranks if rank is not None) / count
    return StageScore(questions=count, recall=recall, mrr=mrr)
