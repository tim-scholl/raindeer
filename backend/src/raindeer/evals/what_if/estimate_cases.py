"""The estimate judge's recorded cases (task 11.5): labelled AI estimates on the TEST personas,
`evals/golden/what_if/estimates.yaml`, each judged three times by `verify_estimate` on the verify
alias.

Each case's run is built without a database, so a request body is the same on every run: the
persona's onboarding facts as `list_facts` returns them, the reviewed parameters of the cited
benefits as `get_parameters` returns them (`corpus/parameters.yaml`), the cited sections as the
Finlex fixtures serve them on `as_of`, and a simulation by the scenario engine on the persona's
file in memory. Ids are fixed (uuid5).

`just record-estimates` judges each case against the live gateway, writes one cassette per case
under evals/fixtures/llm/what_if/estimates/ and the recorded judgements to `outcomes.json` there;
`--case ID` records only that case, `--live` runs without writing. pytest replays them
(tests/agents/test_agents_estimates_cassettes.py).
"""

import argparse
import asyncio
import gzip
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from functools import cache
from pathlib import Path
from typing import Annotated, Final, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import Field, JsonValue

from raindeer.agents.claims import RunEvidence
from raindeer.agents.estimates import (
    EstimateReason,
    EstimateRefusal,
    EstimateSources,
    EstimateVerification,
    ModelEstimate,
    ModelEstimateStep,
    PersonMessage,
    check_estimate,
    verify_estimate,
)
from raindeer.agents.handles import Handles
from raindeer.agents.tools import (
    FactList,
    ToolOutput,
    ToolParameter,
    ToolSimulation,
    parameter_id,
    redacted,
    simulation_text,
)
from raindeer.commands.corpus.seed_parameters import CorpusSourceEntry, load_seed
from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.corpus.akn import parse_statute
from raindeer.corpus.history import HistoricalWording, StatuteHistory, build_history
from raindeer.corpus.tools import Passage, public_parameters
from raindeer.domain.claims import SlotName
from raindeer.domain.corpus import (
    CorpusParameterSource,
    Language,
    ParameterName,
    SectionKey,
    ServedParameter,
    StatuteId,
)
from raindeer.domain.estimates import ChangesSimulation, Estimate, EstimateUnit, QuantityUnit
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, Locale
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import check_free_changes
from raindeer.domain.statuses import FactStatus
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import baseline_from_case, free_change_limits, run_changes
from raindeer.evals.agents.refs import Golden, GoldenSetError, PersonaName, Text, load_file
from raindeer.evals.corpus_fixtures import fixture_path, read_manifest
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.rules.personas import PersonaCaseFile
from raindeer.evals.rules.support import TEST_ID_PREFIX, served_parameters
from raindeer.evals.seed import load_persona
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.queries._items import fact_item
from raindeer.scenarios.catalog import scenario_specs

CASES_FILE: Final = REPO_DIR / "evals" / "golden" / "what_if" / "estimates.yaml"
CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "what_if" / "estimates"
OUTCOMES_FILE: Final = CASSETTES_DIR / "outcomes.json"
RERECORD_HINT: Final = "rerun `just record-estimates --case ID` against a live gateway"
# As `list_facts` leaves it out (agents/tools.py).
_FACTS_NOT_SHOWN: Final = {"facts": {"__all__": {"periodic"}}}


class EstimateCasesError(GoldenSetError):
    pass


# --- the labelled cases ------------------------------------------------------------------------


class FactSource(Golden):
    type: Literal["case"]
    # A key of the persona's onboarding answers.
    fact: str


class ParameterSourceRef(Golden):
    type: Literal["parameter"]
    name: ParameterName


class SectionSourceRef(Golden):
    type: Literal["section_version"]
    statute: StatuteId
    section: SectionKey


class MessageSourceRef(Golden):
    type: Literal["message"]


class SimulationSourceRef(Golden):
    type: Literal["simulation"]
    slot: SlotName


GoldenSource = Annotated[
    FactSource | ParameterSourceRef | SectionSourceRef | MessageSourceRef | SimulationSourceRef,
    Field(discriminator="type"),
]


class GoldenInput(Golden):
    name: str
    # What the person reads the input as (task 11.10a); judged from task Q.3.
    label: Text | None = None
    value: str
    unit: QuantityUnit
    source: GoldenSource


class GoldenEstimate(Golden):
    """A `ModelEstimate` with its sources named instead of by handle."""

    subject: Text
    unit: EstimateUnit
    amount: str
    benefit: Literal["yleistuki", "housing_allowance", "toimeentulotuki"] | None
    month: str | None
    inputs: tuple[GoldenInput, ...]
    steps: tuple[ModelEstimateStep, ...]
    assumptions: tuple[Text, ...]


class LabelledEstimate(Golden):
    id: str = Field(pattern=r"^e-\d{2}$")
    persona: PersonaName
    language: Locale
    as_of: date
    question: Text
    # Free-form changes as `simulate_changes` takes them; the case's simulation, if any.
    simulation: tuple[dict[str, JsonValue], ...] = ()
    estimate: GoldenEstimate
    # What the judge should answer: `stated` for an estimate to keep, else why it is wrong.
    label: EstimateReason
    # The code checks' refusal, when they refuse it before any judge.
    code: EstimateRefusal | None = None
    derivation: Text
    sources: Text


class EstimateCases(Golden):
    version: str
    cases: tuple[LabelledEstimate, ...]


@cache
def load_cases() -> EstimateCases:
    return load_file(CASES_FILE, EstimateCases, EstimateCasesError)


def cases() -> list[LabelledEstimate]:
    return list(load_cases().cases)


def cassette_path(case: LabelledEstimate) -> Path:
    return CASSETTES_DIR / f"{case.id}.json"


# --- a case's run ------------------------------------------------------------------------------


@dataclass(frozen=True)
class BuiltCase:
    """A case as `check_estimate` and `verify_estimate` get it in a What if turn."""

    written: ModelEstimate
    evidence: RunEvidence
    handles: Handles
    sources: EstimateSources
    # What the code checks give: the estimate, or their refusal.
    checked: Estimate | EstimateRefusal
    # What the judge reads: the estimate, with the engines' check set aside if it refused it.
    judged: Estimate


def _id(*parts: str) -> UUID:
    return uuid5(NAMESPACE_URL, ":".join((TEST_ID_PREFIX, "what-if-estimate", *parts)))


@cache
def _history(statute_id: str, language: Language) -> StatuteHistory:
    versions = read_manifest()["statutes"][statute_id][language]["versions"]
    return build_history(
        parse_statute(
            gzip.decompress(fixture_path(statute_id, language, entry["version"]).read_bytes())
        )
        for entry in versions
    )


def _passage(statute: str, section: str, language: Language, as_of: date) -> Passage:
    """The section's wording served on `as_of`, under the id a corpus parameter's source has in
    `served_parameters` (so a parameter's section is the passage)."""
    found = _history(statute, language).in_force(section, as_of)
    if not isinstance(found, HistoricalWording):
        raise ValueError(f"{statute} § {section} is not covered on {as_of}")
    return Passage(
        section_version_id=uuid5(NAMESPACE_URL, f"{TEST_ID_PREFIX}:{statute}:{section}"),
        statute_id=statute,
        section_key=section,
        label=found.label,
        heading=found.heading,
        subsections=found.subsections,
        valid_from=found.valid_from,
        valid_to=found.valid_to,
        repealed=found.repealed,
    )


def _facts(persona: str) -> list[Fact]:
    """The persona's onboarding answers as confirmed facts, in their order."""
    loaded = load_persona(persona)
    at = datetime.combine(loaded.seeded_on, time(9), tzinfo=UTC)
    return [
        Fact(
            id=_id(persona, answer.key),
            user_id=_id(persona),
            origin_event_id=_id(persona, "onboarding"),
            created_at=at,
            updated_at=at,
            key=answer.key,
            value=answer.value,
            status=FactStatus.CONFIRMED,
            source_type=ProvenanceKind.USER,
        )
        for answer in loaded.onboarding
    ]


def _in_force(month: date) -> list[ServedParameter]:
    return [
        p
        for p in served_parameters()
        if p.valid_from <= month and (p.valid_to is None or month < p.valid_to)
    ]


async def build_case(case: LabelledEstimate) -> BuiltCase:
    language = Language.SWE if case.language is Locale.SV else Language.FIN
    month = case.as_of.replace(day=1)
    handles = Handles()
    evidence = RunEvidence(as_of=case.as_of, language=language)

    # list_facts
    facts = _facts(case.persona)
    listed = FactList(facts=[fact_item(f) for f in facts])
    text = json.dumps(
        handles.jsonable(listed.model_dump(mode="python", exclude=_FACTS_NOT_SHOWN)),
        ensure_ascii=False,
    )
    refs = tuple(ObjectRef(type=ObjectType.FACT, id=f.id) for f in facts)
    evidence.add(ToolOutput(text=await redacted(text), objects=refs))

    # get_parameters, once per benefit an input reads a parameter of
    in_force = _in_force(month)
    named = {
        s.name
        for s in (i.source for i in case.estimate.inputs)
        if isinstance(s, ParameterSourceRef)
    }
    benefits = sorted({name.split(".")[0] for name in named})
    for benefit in benefits:
        found = [(parameter_id(p), p) for p in in_force if p.name.startswith(f"{benefit}.")]
        text_ = public_parameters(BenefitCode(benefit), month, found, handles)
        results = tuple(ToolParameter(id=id, parameter=p) for id, p in found)
        evidence.add(ToolOutput(text=text_, results=results))
    by_name = {p.name: p for p in in_force}

    # get_section: the cited sections, and those the cited parameters are written in
    sections: dict[tuple[str, str], None] = {}
    for item in case.estimate.inputs:
        if isinstance(item.source, SectionSourceRef):
            sections[(item.source.statute, item.source.section)] = None
    for name in sorted(named):
        source = by_name[name].source
        if isinstance(source, CorpusParameterSource):
            sections[_parameter_sections()[source.section_version_id]] = None
    for statute, section in sections:
        found_passage = _passage(statute, section, language, case.as_of)
        evidence.add(ToolOutput(text=await redacted("{}"), passages=(found_passage,)))

    # simulate_changes
    simulation_id = _id(case.id, "simulation")
    if case.simulation:
        baseline = baseline_from_case(
            PersonaCaseFile(case.persona).case(), month, served_parameters(), REFERENCE_TABLES
        )
        limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
        changes = check_free_changes(list(case.simulation), limits, month)
        result = run_changes(changes, baseline, served_parameters(), REFERENCE_TABLES)
        simulation = ChangesSimulation(id=simulation_id, changes=changes, result=result.to_json())
        output = await simulation_text(handles.handle(simulation_id), result)
        found_simulation = ToolSimulation(simulation=simulation, result=result, text=output)
        evidence.add(ToolOutput(text=output, results=(found_simulation,)))

    fact_ids = {f.key: f.id for f in facts}
    inputs = [
        {
            "name": item.name,
            "label": item.label,
            "value": item.value,
            "unit": item.unit.value,
            "source": _model_source(item.source, handles, fact_ids, by_name, simulation_id),
        }
        for item in case.estimate.inputs
    ]
    data = case.estimate.model_dump(mode="json") | {"inputs": inputs}
    written = ModelEstimate.model_validate(data)
    question = PersonMessage(id=_id(case.id, "question"), text=case.question)
    sources = EstimateSources(facts={f.id: f for f in facts}, messages=(question,))
    estimate_id = _id(case.id, "estimate")
    checked = check_estimate(written, evidence, handles, sources, id=estimate_id)
    judged = checked
    if checked is EstimateRefusal.ENGINE_COVERS:
        unnamed = written.model_copy(update={"benefit": None, "month": None})
        judged = check_estimate(unnamed, evidence, handles, sources, id=estimate_id)
    if not isinstance(judged, Estimate):
        raise ValueError(f"{case.id}: the code checks refuse it: {judged.value}")
    return BuiltCase(written, evidence, handles, sources, checked, judged)


@cache
def _parameter_sections() -> dict[UUID, tuple[str, str]]:
    """The statute and section each made-up corpus source id stands for (`served_parameters`)."""
    found: dict[UUID, tuple[str, str]] = {}
    for entry in load_seed().parameters:
        if isinstance(entry.source, CorpusSourceEntry):
            key = f"{TEST_ID_PREFIX}:{entry.source.statute}:{entry.source.section}"
            found[uuid5(NAMESPACE_URL, key)] = (entry.source.statute, entry.source.section)
    return found


def _model_source(
    source: FactSource
    | ParameterSourceRef
    | SectionSourceRef
    | MessageSourceRef
    | SimulationSourceRef,
    handles: Handles,
    fact_ids: dict[str, UUID],
    parameters: dict[str, ServedParameter],
    simulation_id: UUID,
) -> dict[str, JsonValue]:
    """The source as the model would write it: by the run's handles."""
    match source:
        case FactSource():
            return {"type": "case", "ref": handles.handle(fact_ids[source.fact])}
        case ParameterSourceRef():
            return {
                "type": "parameter",
                "ref": handles.handle(parameter_id(parameters[source.name])),
            }
        case SectionSourceRef():
            key = f"{TEST_ID_PREFIX}:{source.statute}:{source.section}"
            return {"type": "section_version", "ref": handles.handle(uuid5(NAMESPACE_URL, key))}
        case MessageSourceRef():
            return {"type": "message"}
        case SimulationSourceRef():
            return {"type": "simulation", "ref": handles.handle(simulation_id), "slot": source.slot}


# --- judging -----------------------------------------------------------------------------------


def client(settings: Settings, mode: LlmReplayMode, cassette: Path | None) -> LlmClient:
    transport = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


async def run_case(
    settings: Settings, mode: LlmReplayMode, case: LabelledEstimate
) -> EstimateVerification:
    built = await build_case(case)
    async with client(settings, mode, None if mode == "live" else cassette_path(case)) as llm:
        return await verify_estimate(
            llm, built.judged, built.evidence, built.handles, built.sources.messages
        )


def outcome_data(verification: EstimateVerification) -> dict[str, JsonValue]:
    """A verification as `outcomes.json` stores it."""
    return {
        "judgements": [
            None if j is None else j.model_dump(mode="json") for j in verification.judgements
        ],
        "kept": verification.kept,
    }


def read_outcomes() -> dict[str, JsonValue]:
    if not OUTCOMES_FILE.is_file():
        return {}
    data: dict[str, JsonValue] = json.loads(OUTCOMES_FILE.read_text(encoding="utf-8"))
    return data


def _write_outcomes(outcomes: dict[str, JsonValue]) -> None:
    text = json.dumps(dict(sorted(outcomes.items())), indent=2, ensure_ascii=False)
    OUTCOMES_FILE.write_text(text + "\n", encoding="utf-8")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-estimates",
        description="Judge the labelled AI estimates three times against the gateway (task 11.5).",
    )
    parser.add_argument("--case", action="append", choices=[c.id for c in cases()])
    parser.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    return parser


async def _run(settings: Settings, selected: Sequence[LabelledEstimate], live: bool) -> int:
    mode: LlmReplayMode = "live" if live else "record"
    outcomes = read_outcomes()
    differ = 0
    for case in selected:
        found = await run_case(settings, mode, case)
        if not live:
            outcomes[case.id] = outcome_data(found)
            _write_outcomes(outcomes)
        expected = case.label is EstimateReason.STATED
        same = found.kept is expected
        differ += not same
        runs = ", ".join(
            "invalid" if j is None else f"{j.verdict.value} ({j.reason.value}, {j.amount})"
            for j in found.judgements
        )
        mark = "ok" if same else "differs"
        print(
            f"{case.id}: {'kept' if found.kept else 'dropped'} [{runs}], label "
            f"{case.label.value} [{mark}]",
            flush=True,
        )
    return differ


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-estimates: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    selected = [case for case in cases() if args.case is None or case.id in args.case]
    differ = asyncio.run(_run(settings, selected, args.live))
    # An outcome that differs from its label is reported, not a failure: the cassette pins it.
    if differ:
        print(f"record-estimates: {differ} outcome(s) differ from their labels", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
