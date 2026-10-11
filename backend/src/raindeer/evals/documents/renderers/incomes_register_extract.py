"""Incomes Register extract: the person, the reporting period and one row per payment."""

from datetime import date

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable

from raindeer.domain.extraction.incomes_register_extract import (
    IncomesRegisterExtraction,
    IncomeType,
)
from raindeer.evals.documents.formatting import (
    EN_DASH,
    MISSING,
    format_date,
    format_money,
    format_period,
)
from raindeer.evals.documents.layout import (
    LOGO,
    SMALL,
    TITLE,
    Document,
    grid,
    key_values,
    space,
    text,
)
from raindeer.evals.documents.sources import Source, SourceError


class IncomesRegisterLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    printed: date
    # One label per entry, overriding the default for its income type (e.g. "Yleistuki, etuus").
    income_labels: list[str] | None = None
    note: str


_DEFAULT_LABELS = {
    IncomeType.WAGES: "Aikapalkka",
    IncomeType.BENEFIT: "Etuus",
    IncomeType.OTHER: "Muu tulo",
}


def render(source: Source) -> Document:
    if source.language != "fi":
        raise SourceError(f"{source.id}: the extract is rendered in Finnish only")
    values = IncomesRegisterExtraction.model_validate(source.values)
    layout = IncomesRegisterLayout.model_validate(source.layout)
    if layout.income_labels is not None and len(layout.income_labels) != len(values.entries):
        raise SourceError(f"{source.id}: one income label per entry")
    person = source.party("person")
    width = 170 * mm

    info = [("Henkilö", person.name)]
    if person.hetu:
        info.append(("Henkilötunnus", person.hetu))
    if values.reporting_period is not None:
        info.append(("Raportointijakso", format_period(values.reporting_period, "fi")))
    info.append(("Tuloste luotu", format_date(layout.printed, "fi")))

    rows = []
    for index, entry in enumerate(values.entries):
        if layout.income_labels is not None:
            label = layout.income_labels[index]
        else:
            label = _DEFAULT_LABELS[entry.income_type] if entry.income_type else MISSING
        rows.append(
            [
                entry.payer or MISSING,
                label,
                format_date(entry.payment_date, "fi") if entry.payment_date else MISSING,
                format_period(entry.earning_period, "fi") if entry.earning_period else MISSING,
                format_money(entry.gross, "fi") if entry.gross else MISSING,
            ]
        )

    flowables: list[Flowable] = [
        text("Tulorekisteri", LOGO),
        text("Verohallinto · Tulorekisteriyksikkö", SMALL),
        space(6),
        text(f"Ote tulorekisteristä {EN_DASH} tulotiedot", TITLE),
        key_values(info, (40 * mm, 100 * mm)),
        space(6),
        grid(
            ["Maksaja", "Tulolaji", "Maksupäivä", "Ansaintajakso", "Bruttomäärä"],
            rows,
            [width * 0.27, width * 0.2, width * 0.15, width * 0.23, width * 0.15],
            right_aligned=[4],
            style=SMALL,
        ),
        space(6),
        text(layout.note, SMALL),
    ]
    return Document(flowables=flowables, language="fi", title=source.id)
