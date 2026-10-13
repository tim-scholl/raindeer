"""Employment contract after the reference set (task 3.3b): numbered clauses between the
parties and the signatures. Not a catalog type: intake classifies it as not recognized; a draft
attached to a job offer ends `unsupported_type` (ADR-0016, 2026-10-13).
"""

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from raindeer.evals.documents.formatting import format_date
from raindeer.evals.documents.layout import (
    DRAFT_NOTE,
    DRAFT_TITLE,
    HEADING,
    SMALL,
    TITLE,
    Document,
    columns,
    lines,
    space,
    text,
)
from raindeer.evals.documents.sources import Source, SourceError


class _Layout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Clause(_Layout):
    heading: str
    text: str


class EmploymentContractLayout(_Layout):
    contract_number: str
    business_id: str
    # Between the parties (clause 1) and the signatures (the last clause).
    clauses: list[Clause]
    signed_place: str
    # None on a draft.
    signed: date | None = None


def render(source: Source) -> Document:
    layout = _checked(source, source.layout)
    if layout.signed is None:
        raise SourceError(f"{source.id}: a contract outside an offer is signed")
    flowables = _flowables(source, layout, draft=False)
    return Document(flowables=flowables, language="fi", title=source.id)


def draft_flowables(source: Source, layout_data: dict[str, Any]) -> list[Flowable]:
    """The draft contract a job offer carries: marked, without a signing date."""
    layout = _checked(source, layout_data)
    if layout.signed is not None:
        raise SourceError(f"{source.id}: a draft contract is unsigned")
    return _flowables(source, layout, draft=True)


def _checked(source: Source, layout_data: dict[str, Any]) -> EmploymentContractLayout:
    if source.language != "fi":
        raise SourceError(f"{source.id}: contracts are rendered in Finnish only")
    return EmploymentContractLayout.model_validate(layout_data)


def _flowables(source: Source, layout: EmploymentContractLayout, *, draft: bool) -> list[Flowable]:
    employer = source.party("employer")
    employee = source.party("employee")
    employee_parts = [employee.name]
    if employee.hetu:
        employee_parts.append(f"henkilötunnus {employee.hetu}")
    employee_parts += [v for v in (employee.street, employee.postal_city) if v]
    employer_parts = [employer.name, f"Y-tunnus {layout.business_id}"]
    employer_parts += [v for v in (employer.street, employer.postal_city) if v]

    flowables: list[Flowable] = [text("TYÖSOPIMUS" + (DRAFT_TITLE if draft else ""), TITLE)]
    if draft:
        flowables.append(text(f"{DRAFT_NOTE} {layout.contract_number}"))
    else:
        flowables.append(text(layout.contract_number))
    flowables += [
        text("1. Sopijapuolet", HEADING),
        text(f"Työnantaja: {', '.join(employer_parts)}."),
        text(f"Työntekijä: {', '.join(employee_parts)}."),
    ]
    for number, clause in enumerate(layout.clauses, start=2):
        flowables += [text(f"{number}. {clause.heading}", HEADING), text(clause.text)]

    signed = format_date(layout.signed, "fi") if layout.signed else "____________"
    # A signed contract names who signed for the employer; a draft has no names yet.
    employer_sign = ["________________________"]
    employee_sign = ["________________________"]
    if not draft:
        employer_sign.append(source.party("signatory").name)
        employee_sign.append(employee.name)
    flowables += [
        text(f"{len(layout.clauses) + 2}. Allekirjoitukset", HEADING),
        text(f"{layout.signed_place} {signed}"),
        space(10),
        columns(
            [lines(employer_sign), text(f"Työnantaja, {employer.name}", SMALL)],
            [lines(employee_sign), text("Työntekijä", SMALL)],
            (85 * mm, 85 * mm),
        ),
    ]
    return flowables
