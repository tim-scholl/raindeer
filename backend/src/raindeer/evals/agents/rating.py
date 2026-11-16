"""The owner's rating of recorded answers (task 7.16b, `owner_rated_supported`).

`just eval agents --rating-sheet` picks a sample of the in-scope answers that showed claims (the
suite's `owner_rating_sample`, by a hash of the question id, so every run of the same recording
picks the same) and writes `evals/golden/agents/owner-rating.yaml`: per answer its question and
fingerprint, each shown claim as the user reads it (a slot's stored value in brackets) with the
sources it cites, and an empty `rating`. The rater (the owner, or whom the owner names: a
Finnish-speaking co-developer for 7.16b) fills in each rating, `supported`, `partly` or
`unsupported`, and may add a `note`. A new sheet keeps the ratings of answers whose fingerprint
is unchanged.

Every run reads the sheet back. The gate is the share of rated claims the rater calls supported
(`partly` is not), and stays unmeasured while a claim is unrated or an answer in the sheet and the
sample differ: a re-recorded answer must be rated again.

TEST: the sheet holds synthetic answers over the seeded personas, with the redacted case-file
objects and the corpus wording the run read.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Final, Self
from uuid import UUID

import yaml
from pydantic import model_validator

from raindeer.domain.claims import (
    CalculationCitation,
    CatalogCitation,
    CitationRef,
    ObjectCitation,
    SectionCitation,
    ShownClaim,
    TextRun,
)
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectRef
from raindeer.drafts.drafted import slot_text
from raindeer.evals.agents.outcomes import fingerprint
from raindeer.evals.agents.questions import QuestionSet
from raindeer.evals.agents.refs import Golden, GoldenSetError, load_file
from raindeer.evals.agents.runs import EvalRuns, RunKind, ShownRun
from raindeer.evals.documents.paths import REPO_DIR

RATING_FILE: Final = REPO_DIR / "evals" / "golden" / "agents" / "owner-rating.yaml"

_HEADER: Final = """\
# TEST: the rating of recorded agent eval answers (task 7.16b). Synthetic answers over the seeded
# personas; written by `just eval agents --rating-sheet` from the recorded run.
#
# Rate every claim: `supported` when its cited sources say all of it, `partly` when they say only
# some of it, `unsupported` when they don't say it. A slot's stored value is in [brackets]; the
# sources are the corpus wording the run read and the case-file objects as the model read them.
# Only `rating` and the optional `note` (why a claim isn't supported) are yours to change. A
# re-recorded answer comes back unrated.
"""


class RatingError(GoldenSetError):
    pass


class Rating(StrEnum):
    SUPPORTED = "supported"
    PARTLY = "partly"
    UNSUPPORTED = "unsupported"


class RatedClaim(Golden):
    text: str
    # Keys of the answer's `sources`.
    cites: tuple[str, ...]
    rating: Rating | None = None
    # The owner's reason, optional; the report counts ratings only.
    note: str | None = None


class RatedAnswer(Golden):
    id: str
    language: Locale
    question: str
    fingerprint: str
    # Claims before sources: the owner reads a claim, then what it cites.
    claims: tuple[RatedClaim, ...]
    sources: dict[str, str]


class RatingSheet(Golden):
    suite: str
    answers: tuple[RatedAnswer, ...]

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [a.id for a in self.answers]
        if len(set(ids)) != len(ids):
            raise ValueError("answer ids must be unique")
        return self


@dataclass(frozen=True)
class OwnerRating:
    """The owner's rating against the run's sample; `value` is None until it can be scored."""

    found: bool
    answers: int = 0
    claims: int = 0
    supported: int = 0
    unrated: int = 0
    # Answers rated but changed or no longer sampled, or sampled but not in the sheet.
    stale: tuple[str, ...] = ()
    # Per language: (supported, rated claims).
    by_language: Mapping[str, tuple[int, int]] = field(default_factory=dict)

    @property
    def value(self) -> float | None:
        if not self.found or self.stale or self.unrated or not self.claims:
            return None
        return self.supported / self.claims

    @property
    def reason(self) -> str | None:
        """Why there is no value, in words for the report."""
        if not self.found:
            return "no rating sheet (just eval agents --rating-sheet)"
        if self.stale:
            return f"answers changed since rated: {', '.join(self.stale)}"
        if self.unrated:
            return f"{self.unrated} claim(s) unrated"
        if not self.claims:
            return "no claim to rate"
        return None


# --- the sample ----------------------------------------------------------------------------------


def sample(questions: QuestionSet, runs: EvalRuns, size: int) -> tuple[ShownRun, ...]:
    """Up to `size` in-scope answers that showed claims, by a hash of their id, sorted by id."""
    in_scope = {q.id for q in questions.questions}
    eligible = [
        s
        for s in runs.shown
        if s.kind is RunKind.ANSWER
        and s.id in in_scope
        and s.run.failure is None
        and s.run.referral is None
        and s.run.claims
    ]
    eligible.sort(key=lambda s: hashlib.sha256(s.id.encode()).hexdigest())
    return tuple(sorted(eligible[:size], key=lambda s: s.id))


# --- the sheet -----------------------------------------------------------------------------------


def sheet_of(
    suite: str,
    questions: QuestionSet,
    sampled: Sequence[ShownRun],
    previous: RatingSheet | None = None,
) -> RatingSheet:
    """The sheet for `sampled`, with the ratings of `previous` for unchanged answers."""
    asked = {q.id: q.question for q in questions.questions}
    kept = {a.id: a for a in previous.answers} if previous is not None else {}
    answers = []
    for shown in sampled:
        answer = _answer(shown, asked[shown.id])
        before = kept.get(shown.id)
        if before is not None and before.fingerprint == answer.fingerprint:
            answer = answer.model_copy(update={"claims": before.claims})
        answers.append(answer)
    return RatingSheet(suite=suite, answers=tuple(answers))


def _answer(shown: ShownRun, question: str) -> RatedAnswer:
    sources = _Sources(shown)
    claims = tuple(
        RatedClaim(
            text=_text(claim, shown.language),
            cites=tuple(sources.key(c) for c in claim.claim.citations),
        )
        for claim in shown.run.claims
    )
    return RatedAnswer(
        id=shown.id,
        language=shown.language,
        question=question,
        fingerprint=fingerprint(shown),
        sources=sources.texts,
        claims=claims,
    )


def _text(shown: ShownClaim, language: Locale) -> str:
    # English answers write values as the Finnish UI does; the letters have no English format.
    written = Locale.FI if language is Locale.EN else language
    slots = iter(shown.slots)
    text = "".join(
        part.text if isinstance(part, TextRun) else f"[{slot_text(next(slots), written)}]"
        for part in shown.claim.parts
    )
    return " ".join(text.split())


class _Sources:
    """The answer's cited sources by key, in the order its claims first cite them."""

    def __init__(self, shown: ShownRun) -> None:
        self.shown = shown
        self.texts: dict[str, str] = {}
        self._objects: dict[ObjectRef, str] = {}
        self._sections: dict[UUID, str] = {}

    def key(self, citation: CitationRef) -> str:
        match citation:
            case SectionCitation():
                return self._section(citation)
            case ObjectCitation():
                return self._object(citation.object)
            case CatalogCitation():
                key = f"catalog {citation.entry}"
                self.texts.setdefault(key, "A catalog entry the run offered.")
                return key
            case CalculationCitation():
                # The What if assistant's (ADR-0033); the agents this eval runs write none.
                key = f"calculation {citation.result.value}"
                self.texts.setdefault(key, "A simulation or an estimate of the same answer.")
                return key

    def _section(self, citation: SectionCitation) -> str:
        found = self.shown.run.evidence.passages.get(citation.section_version_id)
        if found is None:
            key = "section not retrieved"
            self.texts.setdefault(key, "The run did not retrieve this section.")
            return key
        known = self._sections.get(found.section_version_id)
        if known is not None:
            return known
        key = f"{found.statute_id} {found.label}"
        if key in self.texts:
            # Two versions of one section: the second one by its start.
            key = f"{key} from {found.valid_from.isoformat()}"
        self._sections[found.section_version_id] = key
        served = f"In force from {found.valid_from.isoformat()}."
        heading = [found.heading] if found.heading else []
        self.texts[key] = "\n\n".join([served, *heading, *found.subsections])
        return key

    def _object(self, ref: ObjectRef) -> str:
        known = self._objects.get(ref)
        if known is not None:
            return known
        same_type = sum(1 for r in self._objects if r.type is ref.type)
        key = f"{ref.type.value} {same_type + 1}"
        self._objects[ref] = key
        texts = self.shown.run.evidence.objects.get(ref, ())
        self.texts[key] = (
            "\n\n".join(_readable(str(t)) for t in texts) or "Not returned by the run."
        )
        return key


def _readable(text: str) -> str:
    try:
        return json.dumps(json.loads(text), ensure_ascii=False, indent=1)
    except json.JSONDecodeError:
        return text


# --- the file ------------------------------------------------------------------------------------


class _Dumper(yaml.SafeDumper):
    pass


def _str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    # Section wording and objects read as blocks.
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _str)


def write_sheet(path: Path, sheet: RatingSheet) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = sheet.model_dump(mode="json")
    text = yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=100)
    path.write_text(_HEADER + text, encoding="utf-8")


def read_sheet(path: Path = RATING_FILE) -> RatingSheet | None:
    """None when there is no sheet yet. Raises RatingError for a malformed one."""
    if not path.is_file():
        return None
    return load_file(path, RatingSheet, RatingError)


# --- the score -----------------------------------------------------------------------------------


def score(sheet: RatingSheet | None, sampled: Sequence[ShownRun]) -> OwnerRating:
    if sheet is None:
        return OwnerRating(found=False)
    current = {s.id: (fingerprint(s), len(s.run.claims)) for s in sampled}
    rated = {a.id: (a.fingerprint, len(a.claims)) for a in sheet.answers}
    # An answer is stale when its recording changed or the sheet lost or gained a claim of it.
    stale = tuple(
        sorted(id for id in current.keys() | rated.keys() if rated.get(id) != current.get(id))
    )
    supported: Counter[str] = Counter()
    claims: Counter[str] = Counter()
    unrated = 0
    for answer in sheet.answers:
        if answer.id in stale:
            continue
        for claim in answer.claims:
            if claim.rating is None:
                unrated += 1
                continue
            claims[answer.language.value] += 1
            supported[answer.language.value] += claim.rating is Rating.SUPPORTED
    return OwnerRating(
        found=True,
        answers=sum(1 for a in sheet.answers if a.id not in stale),
        claims=sum(claims.values()),
        supported=sum(supported.values()),
        unrated=unrated,
        stale=stale,
        by_language={lang: (supported[lang], claims[lang]) for lang in sorted(claims)},
    )
