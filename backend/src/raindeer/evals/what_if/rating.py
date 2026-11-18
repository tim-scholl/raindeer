"""The owner's rating of recorded What if answers (task 11.10a), as the agent eval's (7.16b).

`just eval what_if --rating-sheet` picks a sample of the in-scope answers that showed claims (the
suite's `owner_rating_sample`, by a hash of the case id, so every run of the same recording picks
the same) and writes `evals/golden/what_if/owner-rating.yaml`: per answer its question and a
fingerprint of what the sheet shows, each shown claim as the person reads it (a slot's value in
brackets) and what it cites: a simulation as its inputs and months, an estimate with its working
and the source of each input, a section's wording, a case-file object as the model read it. The
owner fills in each `rating` (`supported`, `partly` or `unsupported`) and may add a `note`. A new
sheet keeps the ratings of answers whose fingerprint is unchanged.

Every run reads the sheet back into the report: the share of rated claims called supported
(`partly` is not), unmeasured while a claim is unrated or an answer changed. Gated since task
11.10b (`metrics.py`): a measured rating under the suite's threshold fails the run.

TEST: the sheet holds synthetic answers over the seeded personas.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from uuid import UUID

import yaml

from raindeer.agents.claims import RunEvidence
from raindeer.domain.chat import ChatAnswerContent, ChatAnswerKind
from raindeer.domain.claims import (
    CalculationCitation,
    CatalogCitation,
    CitationRef,
    ObjectCitation,
    SectionCitation,
    ShownClaim,
    TextRun,
)
from raindeer.domain.estimates import (
    CatalogSimulation,
    Estimate,
    EstimateCaseSource,
    EstimateInput,
    EstimateMessageSource,
    EstimateParameterSource,
    EstimateSectionSource,
    EstimateSimulationSource,
    EstimateStep,
    Simulation,
)
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectRef
from raindeer.drafts.drafted import slot_text
from raindeer.evals.agents.rating import (
    OwnerRating,
    RatedAnswer,
    RatedClaim,
    Rating,
    RatingError,
    RatingSheet,
)
from raindeer.evals.agents.refs import load_file
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.what_if.chat_cases import CaseKind
from raindeer.evals.what_if.runs import CaseRun

RATING_FILE: Final = REPO_DIR / "evals" / "golden" / "what_if" / "owner-rating.yaml"

_IN_SCOPE: Final = frozenset({CaseKind.CATALOG, CaseKind.COMBINED, CaseKind.ESTIMATE})

_HEADER: Final = """\
# TEST: the rating of recorded What if eval answers (task 11.10a). Synthetic answers over the
# seeded personas; written by `just eval what_if --rating-sheet` from the recorded run.
#
# Rate every claim: `supported` when what it cites says all of it, `partly` when only some of
# it, `unsupported` when it doesn't say it. A slot's value is in [brackets]. A simulation is the
# engine's six months (amounts in euros, before tax: without the change -> with it); an estimate
# is the AI estimate as shown, with its working and where each input comes from. Only `rating`
# and the optional `note` (why a claim isn't supported) are yours to change. A re-recorded answer
# comes back unrated.
"""


@dataclass(frozen=True)
class WhatIfRating(OwnerRating):
    @property
    def reason(self) -> str | None:
        if not self.found:
            return "no rating sheet (just eval what_if --rating-sheet)"
        return super().reason


# --- the sample ----------------------------------------------------------------------------------


def sample(runs: Sequence[CaseRun], size: int) -> tuple[CaseRun, ...]:
    """Up to `size` in-scope answers that showed claims, by a hash of their id, sorted by id."""
    eligible = [run for run in runs if run.case.kind in _IN_SCOPE and _shown(run) is not None]
    eligible.sort(key=lambda run: hashlib.sha256(run.case.id.encode()).hexdigest())
    return tuple(sorted(eligible[:size], key=lambda run: run.case.id))


def _shown(run: CaseRun) -> ChatAnswerContent | None:
    outcome = run.recorded.outcome
    if (
        isinstance(outcome, ChatAnswerContent)
        and outcome.kind is ChatAnswerKind.ANSWER
        and outcome.claims
    ):
        return outcome
    return None


# --- the sheet -----------------------------------------------------------------------------------


def sheet_of(
    suite: str, sampled: Sequence[CaseRun], previous: RatingSheet | None = None
) -> RatingSheet:
    """The sheet for `sampled`, with the ratings of `previous` for unchanged answers."""
    kept = {a.id: a for a in previous.answers} if previous is not None else {}
    answers = []
    for run in sampled:
        answer = _answer(run)
        before = kept.get(run.case.id)
        if before is not None and before.fingerprint == answer.fingerprint:
            answer = answer.model_copy(update={"claims": before.claims})
        answers.append(answer)
    return RatingSheet(suite=suite, answers=tuple(answers))


def shown_answer(run: CaseRun) -> RatedAnswer | None:
    """The answer as the sheet shows it, unrated; None when it showed no claim (task Q.4's live
    runs print it)."""
    return _answer(run) if _shown(run) is not None else None


def _answer(run: CaseRun) -> RatedAnswer:
    content = _shown(run)
    if content is None:
        raise ValueError(f"{run.case.id} showed no claim to rate")
    sources = _Sources(content, run.recorded.evidence)
    claims = tuple(
        RatedClaim(
            text=_text(claim, run.case.language),
            cites=tuple(sources.key(c) for c in claim.claim.citations),
        )
        for claim in content.claims
    )
    # An estimate no claim cites is still shown (its card); the rater sees it among the sources.
    for estimate in content.estimates:
        sources.estimate(estimate.id)
    return RatedAnswer(
        id=run.case.id,
        language=run.case.language,
        question=run.case.question,
        fingerprint=_fingerprint(claims, sources.texts),
        claims=claims,
        sources=sources.texts,
    )


def _fingerprint(claims: Sequence[RatedClaim], sources: Mapping[str, str]) -> str:
    """Of what the rater reads: a changed sentence, value or source asks for a new rating."""
    shown = {"claims": [[c.text, list(c.cites)] for c in claims], "sources": dict(sources)}
    text = json.dumps(shown, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _text(shown: ShownClaim, language: Locale) -> str:
    # English answers write values as the Finnish UI does, as the agent eval's sheet.
    written = Locale.FI if language is Locale.EN else language
    slots = iter(shown.slots)
    text = "".join(
        part.text if isinstance(part, TextRun) else f"[{slot_text(next(slots), written)}]"
        for part in shown.claim.parts
    )
    return " ".join(text.split())


class _Sources:
    """The answer's cited sources by key, in the order they are first cited."""

    def __init__(self, content: ChatAnswerContent, evidence: RunEvidence | None) -> None:
        self.content = content
        self.evidence = evidence
        self.texts: dict[str, str] = {}
        self._results: dict[UUID, str] = {}
        self._objects: dict[ObjectRef, str] = {}
        self._sections: dict[UUID, str] = {}

    def key(self, citation: CitationRef) -> str:
        match citation:
            case CalculationCitation():
                found = self._result(citation.result_id)
                return found if found is not None else self._missing("result not held")
            case SectionCitation():
                return self._section(citation.section_version_id)
            case ObjectCitation():
                return self._object(citation.object)
            case CatalogCitation():
                key = f"catalog {citation.entry}"
                self.texts.setdefault(key, "A catalog entry the run offered.")
                return key

    def _missing(self, key: str) -> str:
        self.texts.setdefault(key, "The answer doesn't hold what this cites.")
        return key

    def _result(self, result_id: UUID) -> str | None:
        known = self._results.get(result_id)
        if known is not None:
            return known
        for simulation in self.content.simulations:
            if simulation.id == result_id:
                return self._simulation(simulation)
        return self.estimate(result_id)

    def _simulation(self, simulation: Simulation) -> str:
        number = sum(1 for k in self._results.values() if k.startswith("simulation ")) + 1
        key = f"simulation {number}"
        self._results[simulation.id] = key
        self.texts[key] = _simulation_text(simulation)
        return key

    def estimate(self, estimate_id: UUID) -> str | None:
        known = self._results.get(estimate_id)
        if known is not None:
            return known
        for estimate in self.content.estimates:
            if estimate.id == estimate_id:
                number = sum(1 for k in self._results.values() if k.startswith("estimate ")) + 1
                key = f"estimate {number}"
                self._results[estimate.id] = key
                self.texts[key] = self._estimate_text(estimate)
                return key
        return None

    def _estimate_text(self, estimate: Estimate) -> str:
        subject = "".join(run.text for run in estimate.subject)
        lines = [
            f"AI estimate: {subject}",
            f"Amount: {_euros(estimate.amount.cents)} {estimate.unit.value}",
            "Inputs:",
        ]
        for item in estimate.inputs:
            lines.append(f"- {_named(item)} = {item.value} {item.unit.value}, {self._from(item)}")
        lines.append("Working:")
        for step in estimate.steps:
            places = f", {step.places} places" if step.places is not None else ""
            unit = f" {step.unit.value}" if step.unit is not None else ""
            operands = ", ".join(step.operands)
            lines.append(
                f"- {_named(step)} = {step.operation.value}({operands}{places}) = "
                f"{step.result}{unit}"
            )
        if estimate.assumptions:
            lines.append("Assumptions:")
            lines += [f"- {run.text}" for run in estimate.assumptions]
        return "\n".join(lines)

    def _from(self, item: EstimateInput) -> str:
        source = item.source
        match source:
            case EstimateMessageSource():
                return "from the question"
            case EstimateCaseSource():
                field = f", its {source.field}" if source.field else ""
                return f"from the case file: {self._object(source.object)}{field}"
            case EstimateParameterSource():
                return (
                    f"from the parameter {source.name} ({source.value} {source.unit.value}, in "
                    f"force from {source.valid_from.isoformat()})"
                )
            case EstimateSectionSource():
                return f"written in {self._section(source.section_version_id)}"
            case EstimateSimulationSource():
                held = self._result(source.simulation_id) or "a simulation not held"
                return f"from {held}, {source.slot}"

    def _section(self, section_version_id: UUID) -> str:
        found = (
            self.evidence.passages.get(section_version_id) if self.evidence is not None else None
        )
        if found is None:
            key = "section not retrieved"
            self.texts.setdefault(key, "The run did not retrieve this section.")
            return key
        known = self._sections.get(section_version_id)
        if known is not None:
            return known
        key = f"{found.statute_id} {found.label}"
        if key in self.texts:
            key = f"{key} from {found.valid_from.isoformat()}"
        self._sections[section_version_id] = key
        heading = [found.heading] if found.heading else []
        served = f"In force from {found.valid_from.isoformat()}."
        self.texts[key] = "\n\n".join([served, *heading, *found.subsections])
        return key

    def _object(self, ref: ObjectRef) -> str:
        known = self._objects.get(ref)
        if known is not None:
            return known
        same_type = sum(1 for r in self._objects if r.type is ref.type)
        key = f"{ref.type.value} {same_type + 1}"
        self._objects[ref] = key
        texts = self.evidence.objects.get(ref, ()) if self.evidence is not None else ()
        self.texts[key] = (
            "\n\n".join(_readable(str(t)) for t in texts) or "Not returned by the run."
        )
        return key


def _named(item: EstimateInput | EstimateStep) -> str:
    """As the person sees it: the label, with the name the operands use."""
    return f"{item.label.text} ({item.name})" if item.label is not None else item.name


_BENEFITS: Final = ("yleistuki", "housing_allowance", "toimeentulotuki")


def _simulation_text(simulation: Simulation) -> str:
    """The simulation as its inputs and its months: without the change -> with it."""
    if isinstance(simulation, CatalogSimulation):
        head = [f"Type: {simulation.type.value}", f"Inputs: {_compact(simulation.inputs)}"]
    else:
        changes = [change.model_dump(mode="json") for change in simulation.changes]
        head = ["Type: changes", f"Changes: {_compact(changes)}"]
    months = simulation.result.get("months")
    lines = [*head, "Months (euros):"]
    for number, month in enumerate(months if isinstance(months, list) else [], start=1):
        if isinstance(month, dict):
            lines.append(f"- m{number} ({month.get('month')}): {_month_text(month)}")
    lines.append(
        f"Six months' total difference: {_money(simulation.result.get('total_difference'))}"
    )
    return "\n".join(lines)


def _month_text(month: Mapping[str, object]) -> str:
    parts = [
        f"wages {_money(month.get('baseline_wages'))} -> {_money(month.get('scenario_wages'))}"
    ]
    benefits = month.get("benefits")
    by_code = {
        b.get("benefit"): b
        for b in (benefits if isinstance(benefits, list) else [])
        if isinstance(b, dict)
    }
    for code in _BENEFITS:
        found = by_code.get(code)
        if found is None:
            continue
        before = _side(found.get("baseline"))
        after = _side(found.get("scenario"))
        parts.append(f"{code} {before} -> {after}")
    parts.append(
        f"total {_money(month.get('baseline_total'))} -> {_money(month.get('scenario_total'))}, "
        f"total difference {_money(month.get('total_difference'))}"
    )
    return "; ".join(parts)


def _side(side: object) -> str:
    if not isinstance(side, dict):
        return "-"
    return _money(side.get("amount"))


def _money(value: object) -> str:
    if isinstance(value, dict) and isinstance(value.get("cents"), int):
        return _euros(value["cents"])
    return "-"


def _euros(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def _compact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _readable(text: str) -> str:
    try:
        return json.dumps(json.loads(text), ensure_ascii=False, indent=1)
    except json.JSONDecodeError:
        return text


# --- the file ------------------------------------------------------------------------------------


class _Dumper(yaml.SafeDumper):
    pass


def _str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    # Section wording, simulations and working read as blocks.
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


def score(sheet: RatingSheet | None, sampled: Sequence[CaseRun]) -> WhatIfRating:
    if sheet is None:
        return WhatIfRating(found=False)
    current = {a.id: (a.fingerprint, len(a.claims)) for a in map(_answer, sampled)}
    rated = {a.id: (a.fingerprint, len(a.claims)) for a in sheet.answers}
    # Stale: the recording changed, or the sheet lost or gained an answer or a claim.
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
    return WhatIfRating(
        found=True,
        answers=sum(1 for a in sheet.answers if a.id not in stale),
        claims=sum(claims.values()),
        supported=sum(supported.values()),
        unrated=unrated,
        stale=stale,
        by_language={lang: (supported[lang], claims[lang]) for lang in sorted(claims)},
    )
