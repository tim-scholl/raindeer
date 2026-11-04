"""Kela decision letter: letterhead, decision box, periods table, reasoning, appeal page.

The layout follows the co-developer's reference letters (task 3.3a): sender with its unit,
"Päätöksen tunniste", an applicant block, and an appeal section with the channels, the service
rule and the next step. Every value of the golden extraction is printed from `values`. The
appeal texts are illustrative, not checked against Kela's. A valitus names the board the act
gives and is sent to Kela (task 7.5).
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, PageBreak

from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.kinds import AppealType, Authority, BenefitCode, DeliveryMethod
from raindeer.evals.documents.formatting import (
    EN_DASH,
    MISSING,
    SPACED_HYPHEN,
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
from raindeer.evals.documents.sources import HardCase, Source, SourceError


class KelaDecisionLayout(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Names the benefit; must contain one of its grounding terms (checked by the tests).
    title: str
    subtitle: str | None = None
    # The sender's unit, printed under the letterhead.
    unit: str
    reference: str
    application_received: date | None = None
    period_separator: Literal["dash", "hyphen"] = "dash"
    # Prints "Tämä päätös on tehty automaattisesti." at the end.
    automated: bool = False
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
        "reference": "Päätöksen tunniste",
        "applicant": "Hakija",
        "hetu": "Henkilötunnus",
        "application_received": "Hakemus saapunut",
        "decision_heading": "Päätös",
        "period": "Ajanjakso",
        "income": "Huomioitu tulo kuukaudessa",
        "reasoning": "Perustelut",
        "legal_basis": "Sovelletut säännökset",
        "appeal_title": "MUUTOKSENHAKUOHJE",
        "automated": "Tämä päätös on tehty automaattisesti.",
    },
    "sv": {
        "decision": "BESLUT",
        "decision_date": "Beslutsdatum",
        "sent_date": "Avsändningsdatum",
        "reference": "Beslutets identifierare",
        "applicant": "Sökande",
        "hetu": "Personbeteckning",
        "application_received": "Ansökan inkommen",
        "decision_heading": "Beslut",
        "period": "Period",
        "income": "Beaktad inkomst per månad",
        "reasoning": "Motivering",
        "legal_basis": "Tillämpade bestämmelser",
        "appeal_title": "ANVISNING OM ÄNDRINGSSÖKANDE",
        "automated": "Detta beslut har fattats automatiskt.",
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
            "Jos olet tyytymätön päätökseen, voit hakea siihen muutosta valittamalla {board}. "
            "Valitus on toimitettava Kelaan {days} päivän kuluessa siitä, kun olet saanut "
            "päätöksestä tiedon."
        ),
    },
    "sv": {
        AppealType.RECONSIDERATION: (
            "Om du är missnöjd med beslutet kan du begära omprövning. Begäran om omprövning "
            "ska göras inom {days} dagar från det att du fick del av beslutet."
        ),
        AppealType.APPEAL: (
            "Om du är missnöjd med beslutet kan du söka ändring i det genom besvär hos {board}. "
            "Besvären ska lämnas in till FPA inom {days} dagar från det att du fick del av "
            "beslutet."
        ),
    },
}

# The board a valitus goes to, as each act names it: (to appeal from it, to send to it).
# 938/2014 § 34 and 48/2026 § 35 differ in Finnish; the Swedish texts agree.
_BOARD: dict[Language, dict[BenefitCode, tuple[str, str]]] = {
    "fi": {
        BenefitCode.HOUSING_ALLOWANCE: (
            "sosiaaliturvan muutoksenhakulautakunnalta",
            "sosiaaliturvan muutoksenhakulautakunnalle",
        ),
        BenefitCode.YLEISTUKI: (
            "sosiaaliturva-asioiden muutoksenhakulautakunnalta",
            "sosiaaliturva-asioiden muutoksenhakulautakunnalle",
        ),
    },
    "sv": {
        BenefitCode.HOUSING_ALLOWANCE: ("besvärsnämnden för social trygghet",) * 2,
        BenefitCode.YLEISTUKI: ("besvärsnämnden för social trygghet",) * 2,
    },
}


# When the letter counts as received; only for the delivery methods the letter names.
_SERVICE_RULE: dict[Language, dict[DeliveryMethod, str]] = {
    "fi": {
        DeliveryMethod.POST: (
            "Ellei muuta näytetä, katsotaan, että olet saanut postitse lähetetyn päätöksen "
            "tiedoksi seitsemäntenä päivänä sen lähettämisestä."
        ),
        DeliveryMethod.ELECTRONIC: (
            "Ellei muuta näytetä, katsotaan, että olet saanut sähköisesti lähetetyn päätöksen "
            "tiedoksi kolmantena päivänä sen lähettämisestä."
        ),
    },
    "sv": {
        DeliveryMethod.POST: (
            "Om inte något annat visas anses du ha fått del av ett beslut som skickats per post "
            "den sjunde dagen efter att det skickades."
        ),
        DeliveryMethod.ELECTRONIC: (
            "Om inte något annat visas anses du ha fått del av ett elektroniskt skickat beslut "
            "den tredje dagen efter att det skickades."
        ),
    },
}

# Where to send it; the recipient (a golden value) follows on its own line.
_CHANNELS: dict[Language, dict[AppealType, str]] = {
    "fi": {
        AppealType.RECONSIDERATION: (
            "Voit tehdä oikaisuvaatimuksen OmaKelassa tai kirjallisesti osoitteeseen:"
        ),
        AppealType.APPEAL: "Voit tehdä valituksen OmaKelassa tai kirjallisesti osoitteeseen:",
    },
    "sv": {
        AppealType.RECONSIDERATION: (
            "Du kan begära omprövning i MittFPA eller skriftligen på adressen:"
        ),
        AppealType.APPEAL: "Du kan anföra besvär i MittFPA eller skriftligen på adressen:",
    },
}

_CONTENT: dict[Language, dict[AppealType, str]] = {
    "fi": {
        AppealType.RECONSIDERATION: (
            "Kerro, mihin päätökseen haet oikaisua, millaista muutosta vaadit ja millä perusteella."
        ),
        AppealType.APPEAL: (
            "Kerro, mihin päätökseen haet muutosta, millaista muutosta vaadit ja millä perusteella."
        ),
    },
    "sv": {
        AppealType.RECONSIDERATION: (
            "Ange vilket beslut du begär omprövning av, vilken ändring du kräver och på vilka "
            "grunder."
        ),
        AppealType.APPEAL: (
            "Ange vilket beslut du söker ändring i, vilken ändring du kräver och på vilka grunder."
        ),
    },
}

# What follows the request; for a valitus, Kela's self-rectification (938/2014 § 36, 48/2026 § 38).
_NEXT_STEP: dict[Language, dict[AppealType, str]] = {
    "fi": {
        AppealType.RECONSIDERATION: (
            "Kela antaa oikaisuvaatimukseen päätöksen. Siihen voi hakea muutosta valittamalla. "
            "Ohje valituksen tekemisestä annetaan oikaisuvaatimukseen annetun päätöksen "
            "yhteydessä."
        ),
        AppealType.APPEAL: (
            "Jos Kela hyväksyy valituksesi vaatimukset kaikilta osin, se oikaisee päätöksen "
            "itse. Muuten Kela toimittaa valituksen ja lausuntonsa {board} käsiteltäväksi."
        ),
    },
    "sv": {
        AppealType.RECONSIDERATION: (
            "FPA ger ett beslut med anledning av begäran om omprövning. I det beslutet får "
            "ändring sökas genom besvär. Anvisning om besvär ges i samband med beslutet om "
            "omprövning."
        ),
        AppealType.APPEAL: (
            "Om FPA godkänner alla yrkanden i dina besvär rättar FPA själv beslutet. Annars "
            "sänder FPA besvären och sitt utlåtande till {board} för behandling."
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

    applicant = [(labels["applicant"], recipient.name)]
    if recipient.hetu:
        applicant.append((labels["hetu"], recipient.hetu))
    if layout.application_received is not None:
        received = format_date(layout.application_received, language)
        applicant.append((labels["application_received"], received))

    logo, long_name = _LETTERHEAD[language]
    flowables: list[Flowable] = [
        columns(
            [text(logo, LOGO), lines([long_name, layout.unit], SMALL)],
            [text(labels["decision"], TITLE), key_values(box, (45 * mm, 45 * mm))],
            (80 * mm, 90 * mm),
        ),
        space(8),
        lines(address_lines(recipient)),
        space(10),
        text(layout.title, TITLE),
    ]
    if layout.subtitle:
        flowables.append(text(layout.subtitle, BOLD))
    split = HardCase.PERIOD_LINE_BREAK in source.hard_cases
    if split and not any(r.period and r.period.start and r.period.end for r in values.periods):
        raise SourceError(f"{source.id}: period_line_break needs a period with both dates")
    flowables += [
        key_values(applicant, (40 * mm, 130 * mm)),
        space(3),
        text(layout.summary),
        text(labels["decision_heading"], HEADING),
        _periods_table(values, layout, language, width, split=split),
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
    if layout.automated:
        flowables += [space(4), text(labels["automated"], BOLD)]
    return Document(flowables=flowables, language=language, title=source.id)


def _periods_table(
    values: KelaDecisionExtraction,
    layout: KelaDecisionLayout,
    language: Language,
    width: float,
    *,
    split: bool,
) -> Flowable:
    """The periods; with `split`, the first closed period wraps after its separator."""
    separator = SPACED_HYPHEN if layout.period_separator == "hyphen" else EN_DASH
    with_income = any(row.income_basis_monthly is not None for row in values.periods)
    header = [_LABELS[language]["period"], layout.amount_heading]
    if with_income:
        header.append(_LABELS[language]["income"])
    rows: list[list[str | Flowable]] = []
    for row in values.periods:
        period: str | Flowable = MISSING
        if row.period is not None:
            period = format_period(row.period, language, separator)
            if split and row.period.start is not None and row.period.end is not None:
                start = format_date(row.period.start, language)
                end = format_date(row.period.end, language)
                period = lines([f"{start}{separator.rstrip()}", end])
                split = False
        cells: list[str | Flowable] = [
            period,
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
    board_from, board_to = "", ""
    if appeal.type is AppealType.APPEAL:
        boards = _BOARD[language]
        if values.benefit not in boards:
            raise SourceError(f"no appeals board for {values.benefit} in {language}")
        board_from, board_to = boards[values.benefit]
    flowables: list[Flowable] = [
        PageBreak(),
        text(labels["appeal_title"], TITLE),
        text(_APPEAL[language][appeal.type].format(days=appeal.period_days, board=board_from)),
    ]
    if values.delivery_method in _SERVICE_RULE[language]:
        flowables.append(text(_SERVICE_RULE[language][values.delivery_method]))
    flowables += [
        space(2),
        text(_CHANNELS[language][appeal.type]),
        text(appeal.recipient, BOLD),
        text(_CONTENT[language][appeal.type]),
        text(_NEXT_STEP[language][appeal.type].format(board=board_to)),
    ]
    return flowables
