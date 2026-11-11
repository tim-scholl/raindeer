"""A seeded persona's case file built in memory, without a database (task 6.6; the rules eval of
task 6.14 and the rules tests share it): as the seed leaves it (task 7.2) — the onboarding
answers, then every golden document's facts and decision rows in arrival order, each confirmed
fact superseding the key's confirmed one (for its month, if periodic) — from the golden
extractions as recorded. The latest payslip gives the withholding rate (D11). TEST personas,
synthetic data.

Unlike the seed, intake's validation isn't run on the golden extractions (6.6's notes); the seed
tests (`tests/evals/test_seed_benefits.py`) show the stored file gives the same amounts.
"""

from collections.abc import Mapping
from datetime import UTC, date, datetime
from functools import cache
from typing import Final
from uuid import NAMESPACE_URL, UUID, uuid5

from raindeer.domain.extraction import EXTRACTION_MODELS, EXTRACTION_SCHEMA_VERSION
from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.fact_keys import ProvenanceKind, fact_month
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.models import Decision, Extraction, Fact
from raindeer.domain.statuses import DecisionStatus, ExtractionStatus, FactStatus
from raindeer.domain.values import FactValue
from raindeer.engines.rules.assess import Assessment, assess
from raindeer.engines.rules.case_inputs import CaseFile, withholding_rate
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.rules.support import TEST_ID_PREFIX, served_parameters
from raindeer.evals.seed import Persona, load_persona
from raindeer.intake.catalog import document_specs
from raindeer.intake.decisions import proposed_decisions
from raindeer.intake.facts import plan_facts
from raindeer.llm.aliases import Alias

# Stand-ins for the stored rows' owner, origin event and timestamps; the rules don't read them.
USER: Final = uuid5(NAMESPACE_URL, f"{TEST_ID_PREFIX}:persona-case-file:user")
EVENT: Final = uuid5(NAMESPACE_URL, f"{TEST_ID_PREFIX}:persona-case-file:event")
AT: Final = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)


@cache
def _golden() -> Mapping[str, GoldenDocument]:
    return load_golden(GOLDEN_DIR)


class PersonaCaseFile:
    """`facts` in confirmation order (superseded ones kept), `decisions` per golden document id,
    `payslips` in arrival order."""

    def __init__(self, name: str) -> None:
        self.persona: Persona = load_persona(name)
        self.facts: list[Fact] = []
        self.decisions: dict[str, list[Decision]] = {}
        self.payslips: list[Extraction] = []
        for answer in self.persona.onboarding:
            self._confirm(answer.key, answer.value, None, None, ProvenanceKind.USER, None)
        for document_id in self.persona.documents:
            self._document(document_id)

    def _confirm(
        self,
        key: str,
        value: FactValue,
        valid_from: date | None,
        valid_to: date | None,
        source_type: ProvenanceKind,
        source_id: UUID | None,
    ) -> None:
        month = fact_month(key, valid_from)
        for index, existing in enumerate(self.facts):
            same = existing.key == key and existing.status is FactStatus.CONFIRMED
            if same and fact_month(key, existing.valid_from) == month:
                self.facts[index] = existing.evolve(status=FactStatus.SUPERSEDED)
        self.facts.append(
            Fact(
                id=new_id(),
                user_id=USER,
                origin_event_id=EVENT,
                created_at=AT,
                updated_at=AT,
                key=key,
                value=value,
                valid_from=valid_from,
                valid_to=valid_to,
                status=FactStatus.CONFIRMED,
                source_type=source_type,
                source_id=source_id,
            )
        )

    def _document(self, golden_id: str) -> None:
        golden = _golden()[golden_id]
        if golden.expected_failure is not None or golden.type is None:
            return
        assert golden.extraction is not None
        document_id = uuid5(NAMESPACE_URL, f"{TEST_ID_PREFIX}:{golden_id}")
        model = EXTRACTION_MODELS[golden.type].model_validate(golden.extraction)
        plan = plan_facts(document_specs()[golden.type], model, {})
        for proposed in plan.proposed:
            self._confirm(
                proposed.key,
                proposed.value,
                proposed.valid_from,
                proposed.valid_to,
                ProvenanceKind.DOCUMENT,
                document_id,
            )
        if isinstance(model, KelaDecisionExtraction):
            self.decisions[golden_id] = [
                Decision(
                    id=new_id(),
                    user_id=USER,
                    origin_event_id=EVENT,
                    created_at=AT,
                    updated_at=AT,
                    document_id=document_id,
                    status=DecisionStatus.ACTIVE,
                    **{name: getattr(row, name) for name in row.__dataclass_fields__},
                )
                for row in proposed_decisions(model)
            ]
        if golden.type is DocumentType.PAYSLIP:
            self.payslips.append(
                Extraction(
                    id=new_id(),
                    user_id=USER,
                    origin_event_id=EVENT,
                    created_at=AT,
                    updated_at=AT,
                    document_id=document_id,
                    schema_type=golden.type.value,
                    schema_version=EXTRACTION_SCHEMA_VERSION,
                    payload=model.model_dump(mode="json"),
                    model_alias=Alias.EXTRACT,
                    prompt_version="extract_payslip/v1",
                    parse_path=ParsePath.TEXT_LAYER,
                    status=ExtractionStatus.RECORDED,
                )
            )

    def case(self) -> CaseFile:
        rate = withholding_rate(self.payslips[-1]) if self.payslips else None
        decisions = tuple(d for rows in self.decisions.values() for d in rows)
        return CaseFile(facts=tuple(self.facts), decisions=decisions, withholding_rate=rate)

    def assess(self, month: date | None = None) -> Assessment:
        """The assessment for `month`, by default the seeding day's month (the seed's
        recomputation runs on `seeded_on`)."""
        when = month or self.persona.seeded_on.replace(day=1)
        return assess(self.case(), when, served_parameters(), REFERENCE_TABLES)
