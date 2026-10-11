"""Kela decision letter: letterhead, decision box, periods table, reasoning, appeal page.

The layout approximates OmaKela decision letters from memory; the owner compares it with real
ones (task 3.3). Every value of the golden extraction is printed from `values`.
"""

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, PageBreak

from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.kinds import AppealType, Authority, DeliveryMethod
from raindeer.evals.documents.formatting import (
    EN_DASH,
    MISSING,
    Language,
    format_date,
    format_money,
    format_period,
)
from raindeer.evals.documents.layout import (
    BOLD,
    HEADING,
    LOGO,
    SMALL,
    TITLE,
    Document,
    address_lines,
    columns,
    grid,
    key_values,
    lines,
    space,
    text,
)
from raindeer.evals.documents.sources import Source, SourceError


class KelaDecisionLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Names the benefit; must contain one of its grounding terms (checked by the tests).
    title: str
    subtitle: str | None = None
    reference: str
    summary: str
    amount_heading: str
    reasoning: list[str]
    contact: str


_LETTERHEAD: dict[Language, tuple[str, str]] = {
    "fi": ("Kela", "Kansaneläkelaitos"),
    "sv": ("FPA", "Folkpensionsanstalten"),
}

_LABELS: dict[Language, dict[str, str]] = {
    "fi": {
        "decision": "PÄÄTÖS",
        "decision_date": "Päätöspäivä",
        "sent_date": "Lähetyspäivä",
        "reference": "Asiakirjan tunniste",
        "hetu": "Henkilötunnus",
        "decision_heading": "Päätös",
        "period": "Ajanjakso",
        "income": "Huomioitu tulo kuukaudessa",
        "reasoning": "Perustelut",
        "legal_basis": "Sovelletut säännökset",
        "appeal_title": "MUUTOKSENHAKUOHJE",
        "appeal_recipient": "Toimitusosoite:",
    },
    "sv": {
        "decision": "BESLUT",
        "decision_date": "Beslutsdatum",
        "sent_date": "Avsändningsdatum",
        "reference": "Dokumentnummer",
        "hetu": "Personbeteckning",
        "decision_heading": "Beslut",
        "period": "Period",
        "income": "Beaktad inkomst per månad",
        "reasoning": "Motivering",
        "legal_basis": "Tillämpade bestämmelser",
        "appeal_title": "ANVISNING OM ÄNDRINGSSÖKANDE",
        "appeal_recipient": "Adress:",
    },
}

_DELIVERY: dict[Language, dict[DeliveryMethod, str]] = {
    "fi": {
        DeliveryMethod.POST: "Päätös on lähetetty sinulle postitse.",
        DeliveryMethod.ELECTRONIC: "Päätös on lähetetty sinulle sähköisesti OmaKelaan.",
        DeliveryMethod.IN_PERSON: "Päätös on annettu sinulle henkilökohtaisesti.",
    },
    "sv": {
        DeliveryMethod.POST: "Beslutet har skickats till dig per post.",
        DeliveryMethod.ELECTRONIC: "Beslutet har skickats till dig elektroniskt i MittFPA.",
        DeliveryMethod.IN_PERSON: "Beslutet har getts till dig personligen.",
    },
}

_APPEAL: dict[Language, dict[AppealType, str]] = {
    "fi": {
        AppealType.RECONSIDERATION: (
            "Jos olet tyytymätön päätökseen, voit hakea siihen muutosta tekemällä "
            "oikaisuvaatimuksen. Oikaisuvaatimus on tehtävä {days} päivän kuluessa siitä, "
            "kun olet saanut päätöksestä tiedon."
        ),
        AppealType.APPEAL: (
            "Päätökseen saa hakea muutosta valittamalla. Valitus on tehtävä {days} päivän "
            "kuluessa siitä, kun olet saanut päätöksestä tiedon."
        ),
    },
    "sv": {
        AppealType.RECONSIDERATION: (
            "Om du är missnöjd med beslutet kan du begära omprövning. Begäran om omprövning "
            "ska göras inom {days} dagar från det att du fick del av beslutet."
        ),
        AppealType.APPEAL: (
            "Ändring i beslutet får sökas genom besvär. Besvären ska anföras inom {days} dagar "
            "från det att du fick del av beslutet."
        ),
    },
}


def render(source: Source) -> Document:
    values = KelaDecisionExtraction.model_validate(source.values)
    layout = KelaDecisionLayout.model_validate(source.layout)
    if values.authority is not Authority.KELA:
        raise SourceError(f"{source.id}: only Kela letters are rendered")
    language = source.language
    labels = _LABELS[language]
    recipient = source.party("recipient")
    width = 170 * mm

    box: list[tuple[str, str]] = []
    if values.decision_date is not None:
        box.append((labels["decision_date"], format_date(values.decision_date, language)))
    if values.sent_date is not None:
        box.append((labels["sent_date"], format_date(values.sent_date, language)))
    box.append((labels["reference"], layout.reference))
    if recipient.hetu:
        box.append((labels["hetu"], recipient.hetu))

    logo, long_name = _LETTERHEAD[language]
    flowables: list[Flowable] = [
        columns(
            [text(logo, LOGO), text(long_name, SMALL)],
            [text(labels["decision"], TITLE), key_values(box, (37 * mm, 43 * mm))],
            (90 * mm, 80 * mm),
        ),
        space(8),
        lines(address_lines(recipient)),
        space(10),
        text(layout.title, TITLE),
    ]
    if layout.subtitle:
        flowables.append(text(layout.subtitle, BOLD))
    flowables += [
        text(layout.summary),
        text(labels["decision_heading"], HEADING),
        _periods_table(values, layout, language, width),
        text(labels["reasoning"], HEADING),
        *[text(paragraph) for paragraph in layout.reasoning],
    ]
    if values.legal_basis:
        flowables += [
            text(labels["legal_basis"], HEADING),
            lines([f"{EN_DASH} {item}" for item in values.legal_basis]),
        ]
    if values.delivery_method is not None:
        flowables += [space(3), text(_DELIVERY[language][values.delivery_method])]
    flowables += [space(3), text(layout.contact, SMALL)]
    flowables += _appeal_page(values, language)
    return Document(flowables=flowables, language=language, title=source.id)


def _periods_table(
    values: KelaDecisionExtraction, layout: KelaDecisionLayout, language: Language, width: float
) -> Flowable:
    with_income = any(row.income_basis_monthly is not None for row in values.periods)
    header = [_LABELS[language]["period"], layout.amount_heading]
    if with_income:
        header.append(_LABELS[language]["income"])
    rows = []
    for row in values.periods:
        cells = [
            format_period(row.period, language) if row.period else MISSING,
            format_money(row.amount, language) if row.amount else MISSING,
        ]
        if with_income:
            income = row.income_basis_monthly
            cells.append(format_money(income, language) if income else MISSING)
        rows.append(cells)
    widths = [width * 0.4, width * 0.3, width * 0.3] if with_income else [width * 0.5] * 2
    return grid(header, rows, widths, right_aligned=range(1, len(header)))


def _appeal_page(values: KelaDecisionExtraction, language: Language) -> list[Flowable]:
    appeal = values.appeal
    if appeal.type is None or appeal.period_days is None or appeal.recipient is None:
        return []
    labels = _LABELS[language]
    return [
        PageBreak(),
        text(labels["appeal_title"], TITLE),
        text(_APPEAL[language][appeal.type].format(days=appeal.period_days)),
        space(2),
        text(labels["appeal_recipient"], BOLD),
        text(appeal.recipient),
    ]
