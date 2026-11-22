# /// script
# requires-python = ">=3.12"
# dependencies = ["reportlab>=4"]
# ///
"""Render the student demo documents (TEST): Finnish here, English translations in en/.

A university student in Helsinki at the end of September 2026: study grant and housing supplement
for January-April and September-December, a summer job May-August at 3 000 EUR a month, an offer of
a part-time job at 20 EUR an hour and a pricier flat under consideration. Everything is fictional
and marked TEST on every page. Run from this directory:

    uv run make_student_documents.py

Output is byte-reproducible (ReportLab invariant mode). Prints the tax card derivation.
Parameters and sources: README.md.
"""

import math
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

OUT = Path(__file__).parent
WIDTH, HEIGHT = A4
MARGIN = 20 * mm
BODY_WIDTH = WIDTH - 2 * MARGIN

LANG = "fi"  # set by render(); "en" writes the English translations into en/


def t(fi, en):
    return en if LANG == "en" else fi


_base = getSampleStyleSheet()
H1 = ParagraphStyle("h1", _base["Heading1"], fontName="Helvetica-Bold", fontSize=15, spaceAfter=4)
H2 = ParagraphStyle("h2", _base["Heading2"], fontName="Helvetica-Bold", fontSize=11, spaceBefore=8, spaceAfter=3)
P = ParagraphStyle("p", _base["Normal"], fontName="Helvetica", fontSize=9.5, leading=13, spaceAfter=4)
SMALL = ParagraphStyle("small", P, fontSize=8, leading=10.5, textColor=colors.HexColor("#444444"))
RIGHT = ParagraphStyle("right", P, alignment=TA_RIGHT)

GRID = colors.HexColor("#9A9A9A")
SHADE = colors.HexColor("#EDEDED")


# --- page layout helpers -----------------------------------------------------------------------
def _decorate(canvas, doc):
    """TEST band, footer and a light diagonal watermark on every page."""
    canvas.saveState()
    canvas.setFillColor(colors.HexColor("#B00020"))
    canvas.rect(0, HEIGHT - 9 * mm, WIDTH, 9 * mm, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawCentredString(WIDTH / 2, HEIGHT - 6 * mm, t(
        "TESTIASIAKIRJA - TEST DOCUMENT - EI OIKEA ASIAKIRJA",
        "TEST DOCUMENT - NOT A REAL DOCUMENT - UNOFFICIAL ENGLISH TRANSLATION"))

    canvas.setFillColor(colors.HexColor("#555555"))
    canvas.setFont("Helvetica", 7.5)
    footer = t("Kaikki tiedot ovat keksittyjä. All data is fictional.", "All data is fictional.")
    canvas.drawString(MARGIN, 10 * mm, f"{footer}  {doc.footer_id}")
    canvas.drawRightString(WIDTH - MARGIN, 10 * mm, f"{t('Sivu', 'Page')} {doc.page}")

    canvas.setFillColor(colors.HexColor("#000000"))
    canvas.setFillAlpha(0.06)
    canvas.setFont("Helvetica-Bold", 120)
    canvas.translate(WIDTH / 2, HEIGHT / 2)
    canvas.rotate(35)
    canvas.drawCentredString(0, -40, "TEST")
    canvas.restoreState()


def build(filename, title, footer_id, story):
    out_dir = OUT / "en" if LANG == "en" else OUT
    doc = SimpleDocTemplate(
        str(out_dir / filename),
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=18 * mm,
        title=f"{title} (TEST)",
        author="rAIndeer synthetic test fixture",
        subject="TEST DOCUMENT - all data is fictional",
        creator="evals/fixtures/documents/student-demo/make_student_documents.py",
        invariant=1,
    )
    doc.footer_id = footer_id
    doc.build(story, onFirstPage=_decorate, onLaterPages=_decorate)
    print(f"wrote {'en/' if LANG == 'en' else ''}{filename}")


def para(text, style=P):
    return Paragraph(text, style)


def table(rows, widths, *, header=True, total_rows=(), align_right_cols=(), style=None):
    cells = [[c if isinstance(c, Paragraph) else str(c) for c in row] for row in rows]
    t = Table(cells, colWidths=widths, hAlign="LEFT")
    cmds = [
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, GRID),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        cmds += [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("BACKGROUND", (0, 0), (-1, 0), SHADE)]
    for r in total_rows:
        cmds += [("FONTNAME", (0, r), (-1, r), "Helvetica-Bold"), ("LINEABOVE", (0, r), (-1, r), 0.8, colors.black)]
    for c in align_right_cols:
        cmds.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    t.setStyle(TableStyle(cmds + list(style or [])))
    return t


def key_values(pairs, label_width=55 * mm):
    return table(pairs, [label_width, BODY_WIDTH - label_width], header=False,
                 style=[("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold")])


def letter_head(sender_lines, doc_kind, doc_date, recipient_lines, extra_right=()):
    """Sender top left, document kind and date top right, recipient in the window position."""
    left = para("<br/>".join(sender_lines))
    right = para("<br/>".join([f"<b>{doc_kind}</b>", doc_date, *extra_right]), RIGHT)
    top = Table([[left, right]], colWidths=[BODY_WIDTH * 0.55, BODY_WIDTH * 0.45])
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return [top, Spacer(1, 10 * mm), para("<br/>".join(recipient_lines)), Spacer(1, 10 * mm)]


STUDENT = "Veera Testilä"
HETU = "220304A9188"  # individual number 918, test range 900-999
ADDRESS = ["Opiskelijakatu 5 C 31", "00560 HELSINKI"]
NEW_ADDRESS = ["Esimerkkitie 8 A 12", "00510 HELSINKI"]
IBAN = "FI27 9999 0000 2222 33"
UNIVERSITY = "Esimerkkiyliopisto (TEST)"


def degree():
    return t("Luonnontieteiden kandidaatin tutkinto, tietojenkäsittelytiede", "Bachelor of Science, computer science")


def po_box():
    return t("PL 999, 00000 TESTIKAUPUNKI", "P.O. Box 999, 00000 TESTIKAUPUNKI")


def kela_sender():
    return ["<b>Kela (TEST)</b>", t("Opintotuki", "Student financial aid"), po_box()]


def vero_sender():
    return [t("<b>Verohallinto (TEST)</b>", "<b>Finnish Tax Administration (TEST)</b>"), po_box()]


# Study grant 2026 (README, "Parameters").
STUDY_GRANT = 279.38
MAX_HOUSING_COST_HELSINKI = 370.00
HOUSING_SUPPLEMENT_SHARE = 0.80
LOAN_GUARANTEE = 850.00
LIMIT_SUPPORT_MONTH = 1118
LIMIT_OTHER_MONTH = 3355

SUMMER_EMPLOYER = "Datatiimi Oy (TEST)"
SUMMER_EMPLOYER_ID = "3234567-9"
SUMMER_SALARY = 3000.00
SUMMER_PAYDAYS = [("05", "29.5.2026", "1.5.2026 - 31.5.2026"), ("06", "30.6.2026", "1.6.2026 - 30.6.2026"),
                  ("07", "31.7.2026", "1.7.2026 - 31.7.2026"), ("08", "31.8.2026", "1.8.2026 - 31.8.2026")]

PART_TIME_EMPLOYER = "Koodipaja Oy (TEST)"
PART_TIME_EMPLOYER_ID = "3345678-4"
HOURLY_WAGE = 20.00
PART_TIME_MONTHLY_ESTIMATE = 1700.00  # about 20 h a week, the estimate given to Vero

TYEL = 0.0730
TVM = 0.0089


def eur(x):
    """1 234,56 in Finnish, 1,234.56 in English."""
    return t(f"{x:,.2f}".replace(",", " ").replace(".", ","), f"{x:,.2f}")


def euros(x):
    """An amount in running text: '1 234,56 euroa' or '€1,234.56'."""
    return t(f"{eur(x)} euroa", f"€{eur(x)}")


def pct(x):
    return t(f"{x:.1f}".replace(".", ","), f"{x:.1f}")


def housing_supplement(rent):
    return round(HOUSING_SUPPLEMENT_SHARE * min(rent, MAX_HOUSING_COST_HELSINKI), 2)


def annual_income_limit(support_months):
    return support_months * LIMIT_SUPPORT_MONTH + (12 - support_months) * LIMIT_OTHER_MONTH


# --- 2026 tax, Helsinki, no church tax (README, "Parameters") ------------------------------------
def _state_tax(taxable):
    scale = [(0, 0.0, 0.1264), (22000, 2780.80, 0.19), (32600, 4794.80, 0.3025),
             (40100, 7063.55, 0.3325), (52100, 11053.55, 0.375)]
    lower, base, rate = next(b for b in reversed(scale) if taxable >= b[0])
    return base + (taxable - lower) * rate


def income_tax_2026(wages, benefits, municipal_rate=0.053):
    """Taxes collected through withholding (not TyEL or TVM) on a year's earned income."""
    daily_allowance_fee = wages * 0.0088 if wages >= 17255 else 0.0
    net = wages + benefits - wages * (TYEL + TVM) - daily_allowance_fee - min(750, wages)
    # Study grant deduction: none once net earned income exceeds 7 800 EUR (all cases here).
    assert net > 7800
    basic = max(0.0, 4265 - 0.18 * max(0.0, net - 4265))
    municipal_taxable = net - min(basic, net)
    benefit_share = benefits / (wages + benefits)
    municipal = municipal_taxable * municipal_rate
    health_care_fee = municipal_taxable * (0.0110 * (1 - benefit_share) + 0.0149 * benefit_share)
    state = _state_tax(net)
    yle = min(160.0, max(0.0, 0.025 * (net - 15150)))
    work_deduction = min(3430.0, 0.18 * wages)
    left_after_state = max(0.0, work_deduction - state)
    state = max(0.0, state - work_deduction)
    municipal_and_fee = max(0.0, municipal + health_care_fee - left_after_state)
    return state + municipal_and_fee + yle + daily_allowance_fee


def round_up_half(x):
    return math.ceil(x * 2) / 2


def tax_card(wages, benefits, withheld_so_far=0.0, paid_so_far=0.0):
    total = income_tax_2026(wages, benefits)
    remaining_income = wages + benefits - paid_so_far
    base = round_up_half(100 * max(0.0, total - withheld_so_far) / remaining_income)
    income_limit = math.ceil((wages + benefits) / 100) * 100
    # Marginal rate at the limit: state 12,64 + municipal 5,30 + health care 1,10 + daily allowance 0,88.
    extra = round(2 * (12.64 + 5.30 + 1.10 + 0.88)) / 2
    return {"tax": total, "base": base, "limit": income_limit, "extra": extra}


GRANT_2026 = 8 * STUDY_GRANT  # 8 support months
SUMMER_CARD = tax_card(4 * SUMMER_SALARY, GRANT_2026)
GRANT_PAID_BY_SEPT = 5 * STUDY_GRANT  # Jan-Apr and Sep
SEPT_GRANT_WITHHELD = round(STUDY_GRANT * SUMMER_CARD["base"] / 100, 2)
WITHHELD_BY_SEPT = 4 * round(SUMMER_SALARY * SUMMER_CARD["base"] / 100, 2) + SEPT_GRANT_WITHHELD
NEW_CARD = tax_card(
    4 * SUMMER_SALARY + 3 * PART_TIME_MONTHLY_ESTIMATE,
    GRANT_2026,
    withheld_so_far=WITHHELD_BY_SEPT,
    paid_so_far=4 * SUMMER_SALARY + GRANT_PAID_BY_SEPT,
)


# --- documents --------------------------------------------------------------------------------
def signature_lines(left_name, left_role, right_name, right_role):
    return table(
        [[para(f"<i>{left_name}</i>"), para(f"<i>{right_name}</i>")], [left_role, right_role]],
        [BODY_WIDTH / 2 - 5 * mm, BODY_WIDTH / 2 - 5 * mm],
        header=False,
        style=[("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black), ("LINEBELOW", (0, 1), (-1, 1), 0, colors.white)],
    )


def section(n, title, *texts):
    return KeepTogether([para(f"{n}. {title}", H2), *[para(t) for t in texts]])


def lease(filename, footer_id, *, draft, landlord, landlord_id, landlord_iban, address, flat, start,
          rent, deposit, signed, extra_terms, review, cover=()):
    title = t("VUOKRASOPIMUS ASUINHUONEISTOSTA", "LEASE AGREEMENT FOR A RESIDENTIAL APARTMENT") + (
        t(" - LUONNOS", " - DRAFT") if draft else "")
    story = [*cover, para(title, H1), para(f"{t('Sopimusnumero', 'Agreement number')} {footer_id}", SMALL)]
    if draft:
        story.append(para(t("<b>LUONNOS - EI ALLEKIRJOITETTU.</b> Sopimus syntyy, kun molemmat osapuolet ovat "
                            "allekirjoittaneet sen.",
                            "<b>DRAFT - NOT SIGNED.</b> The agreement is concluded when both parties have signed it.")))
    story += [
        section(1, t("Sopijapuolet", "Parties"),
                t(f"<b>Vuokranantaja:</b> {landlord}, Y-tunnus {landlord_id}, Esimerkkikatu 1, 00100 Helsinki.",
                  f"<b>Landlord:</b> {landlord}, business ID {landlord_id}, Esimerkkikatu 1, 00100 Helsinki."),
                t(f"<b>Vuokralainen:</b> {STUDENT}, henkilötunnus {HETU}.",
                  f"<b>Tenant:</b> {STUDENT}, personal identity code {HETU}.")),
        section(2, t("Vuokrakohde", "Premises"),
                t(f"Osoite: {address[0]}, {address[1].title()}. {flat} Huoneistossa asuu 1 henkilö.",
                  f"Address: {address[0]}, {address[1].title()}. {flat} One person lives in the apartment.")),
        section(3, t("Sopimuksen voimassaolo", "Term"),
                t(f"Sopimus on voimassa toistaiseksi <b>{start} alkaen</b>.",
                  f"The agreement is valid until further notice <b>from {start}</b>.")),
        section(4, t("Vuokra ja sen maksaminen", "Rent and payment"),
                t(f"Vuokra on <b>{eur(rent)} euroa kuukaudessa</b>, ja siihen sisältyy vesimaksu. Vuokra maksetaan "
                  f"kuukausittain etukäteen viimeistään kuukauden 2. päivänä vuokranantajan tilille {landlord_iban}.",
                  f"The rent is <b>€{eur(rent)} a month</b>, including water. The rent is paid monthly in advance by "
                  f"the 2nd day of the month to the landlord's account {landlord_iban}.")),
        section(5, t("Vuokran tarkistaminen", "Rent review"), review),
        section(6, t("Vakuus", "Security deposit"),
                t(f"Vuokralainen maksaa vakuutena {eur(deposit)} euroa ennen avainten luovutusta. "
                  "Vakuus palautetaan, kun vuokrasuhde on päättynyt ja vuokralaisen velvoitteet on täytetty.",
                  f"The tenant pays a security deposit of €{eur(deposit)} before the keys are handed over. The "
                  "deposit is returned when the tenancy has ended and the tenant's obligations have been met.")),
        section(7, t("Irtisanominen", "Termination"),
                t("Vuokralaisen irtisanomisaika on yksi (1) kalenterikuukausi. Vuokranantajan irtisanomisaika on "
                  "kolme (3) kuukautta, jos vuokrasuhde on jatkunut alle vuoden, ja muutoin kuusi (6) kuukautta. "
                  "Irtisanomisaika lasketaan sen kalenterikuukauden viimeisestä päivästä, jonka aikana irtisanominen "
                  "on tapahtunut.",
                  "The tenant's notice period is one (1) calendar month. The landlord's notice period is three (3) "
                  "months if the tenancy has lasted less than a year, and otherwise six (6) months. The notice period "
                  "is counted from the last day of the calendar month in which notice was given.")),
        section(8, t("Muut ehdot", "Other terms"), *extra_terms,
                t("Muilta osin noudatetaan lakia asuinhuoneiston vuokrauksesta (481/1995).",
                  "Otherwise the Act on Residential Leases (481/1995) applies.")),
        section(9, t("Allekirjoitukset", "Signatures"),
                t("Tätä sopimusta on tehty kaksi samasanaista kappaletta, yksi kummallekin sopijapuolelle.",
                  "This agreement has been made in two identical copies, one for each party."),
                signed),
        Spacer(1, 10 * mm),
        signature_lines("" if draft else "Testi Vuokranantaja", f"{t('Vuokranantaja', 'Landlord')}, {landlord}",
                        "" if draft else STUDENT, t("Vuokralainen", "Tenant")),
    ]
    build(filename, t("Vuokrasopimus asuinhuoneistosta", "Lease agreement"), footer_id, story)


def current_lease():
    lease(
        t("01-vuokrasopimus-opiskelijakatu-5c31.pdf", "01-lease-opiskelijakatu-5c31.pdf"), "TEST-VS-2024-0620",
        draft=False,
        landlord="Opiskelija-asunnot Esimerkki sr (TEST)", landlord_id="3567890-3",
        landlord_iban="FI46 9999 0000 3333 44",
        address=ADDRESS,
        flat=t("Opiskelija-asunto, yksiö 1 h + kk + kph, pinta-ala 24,5 m², 4. kerros.",
               "Student apartment, studio: 1 room + kitchenette + bathroom, 24.5 m², 4th floor."),
        start="1.8.2024", rent=500.00, deposit=500.00, signed=t("Helsingissä 20.6.2024", "Helsinki, 20.6.2024"),
        review=t("Vuokraa tarkistetaan kerran vuodessa elokuun 1. päivästä alkaen. Vuokranantaja ilmoittaa uuden "
                 "vuokran kirjallisesti viimeistään kaksi kuukautta ennen muutosta.",
                 "The rent is reviewed once a year from 1 August. The landlord gives notice of the new rent in "
                 "writing at least two months before the change."),
        extra_terms=[t("Asunto on opiskelija-asunto. Vuokralaisen on opiskeltava päätoimisesti, ja hänen on "
                       "toimitettava vuokranantajalle opiskelutodistus kerran lukuvuodessa.",
                       "The apartment is a student apartment. The tenant must study full-time and give the landlord "
                       "a certificate of student status once each academic year."),
                     t("Huoneistossa tupakointi on kielletty. Vuokralaisella on oltava kotivakuutus.",
                       "Smoking is prohibited in the apartment. The tenant must have home insurance.")],
    )


def new_lease_draft():
    cover = [
        para("<b>Esimerkki Vuokrakodit Oy (TEST)</b><br/>Esimerkkikatu 1, 00100 Helsinki"),
        Spacer(1, 4 * mm),
        para(t("Vuokratarjous", "Rental offer"), H1),
        para(t(f"Hei {STUDENT.split()[0]}, kiitos kiinnostuksestasi asuntoon Esimerkkitie 8 A 12. Tarjoamme asuntoa "
               "sinulle 1.11.2026 alkaen alla olevan sopimusluonnoksen ehdoin. Tarjous on voimassa 5.10.2026 asti. "
               "Vahvista vastaanotto vastaamalla tähän viestiin, niin lähetämme sopimuksen sähköisesti "
               "allekirjoitettavaksi.",
               f"Hi {STUDENT.split()[0]}, thank you for your interest in the apartment at Esimerkkitie 8 A 12. We "
               "offer you the apartment from 1.11.2026 on the terms of the draft agreement below. The offer is valid "
               "until 5.10.2026. Confirm by replying to this message, and we will send the agreement for electronic "
               "signature.")),
        para(t("Päivämäärä 25.9.2026", "Date 25.9.2026"), SMALL),
        PageBreak(),
    ]
    lease(
        t("12-vuokrasopimusluonnos-esimerkkitie-8a12.pdf", "12-draft-lease-esimerkkitie-8a12.pdf"),
        "TEST-VS-2026-0925",
        draft=True,
        landlord="Esimerkki Vuokrakodit Oy (TEST)", landlord_id="3678901-5",
        landlord_iban="FI65 9999 0000 4444 55",
        address=NEW_ADDRESS,
        flat=t("Yksiö 1 h + kt + kph + parveke, pinta-ala 33,0 m², 2. kerros.",
               "Studio: 1 room + kitchen area + bathroom + balcony, 33.0 m², 2nd floor."),
        start="1.11.2026", rent=750.00, deposit=1500.00,
        signed=t("Helsingissä ___.___.2026", "Helsinki, ___.___.2026"),
        review=t("Vuokraa tarkistetaan kerran vuodessa tammikuun 1. päivästä alkaen, ensimmäisen kerran 1.1.2028. "
                 "Vuokra muuttuu elinkustannusindeksin muutoksen mukaisesti.",
                 "The rent is reviewed once a year from 1 January, for the first time on 1.1.2028. The rent changes "
                 "in line with the cost-of-living index."),
        extra_terms=[t("Huoneistossa ja parvekkeella tupakointi on kielletty. Vuokralaisella on oltava kotivakuutus.",
                       "Smoking is prohibited in the apartment and on the balcony. The tenant must have home "
                       "insurance.")],
        cover=cover,
    )


def study_grant_decision(filename, decision_id, *, date, sent_line, receipt_rule, period, application_date,
                         months_2026, n_2026, opening, rent=500.00):
    supplement = housing_supplement(rent)
    limit = annual_income_limit(n_2026)
    story = letter_head(kela_sender(), t("PÄÄTÖS", "DECISION"), date, [STUDENT, *ADDRESS],
                        extra_right=[f"{t('Päätöksen tunniste', 'Decision ID')}: {decision_id}"])
    story += [
        para(t("Päätös opintotuesta", "Decision on student financial aid"), H1),
        key_values([
            [t("Hakija", "Applicant"), STUDENT], [t("Henkilötunnus", "Personal identity code"), HETU],
            [t("Oppilaitos", "Educational institution"), UNIVERSITY], [t("Koulutus", "Programme"), degree()],
            [t("Hakemus saapunut", "Application received"), application_date], [t("Lähetetty", "Sent"), sent_line],
        ]),
        para(t("Päätös", "Decision"), H2),
        para(t(f"{opening} Kela myöntää sinulle opintotukea ajalle <b>{period}</b>.",
               f"{opening} Kela grants you student financial aid for <b>{period}</b>.")),
        table(
            [[t("Etuus", "Benefit"), t("Aika", "Period"), t("Euroa kuukaudessa", "€ a month")],
             [t("Opintoraha", "Study grant"), period, eur(STUDY_GRANT)],
             [t("Asumislisä", "Housing supplement"), period, eur(supplement)],
             [t("Opintolainan valtiontakaus", "State guarantee for a student loan"), period, eur(LOAN_GUARANTEE)]],
            [60 * mm, 60 * mm, 50 * mm], align_right_cols=(2,),
        ),
        Spacer(1, 2 * mm),
        para(t(f"Opintoraha ja asumislisä maksetaan tilillesi {IBAN} kuukauden 1. päivänä tai sitä seuraavana "
               "pankkipäivänä. Opintolainan voit nostaa pankista, jonka kanssa teet lainasopimuksen.",
               f"The study grant and housing supplement are paid to your account {IBAN} on the 1st of the month or "
               "the next banking day. You can draw the student loan from the bank with which you make a loan "
               "agreement.")),
        para(t("Perustelut", "Grounds"), H2),
        para(t("Opiskelet päätoimisesti korkeakoulututkintoon johtavassa koulutuksessa Esimerkkiyliopistossa (TEST). "
               f"Olet täyttänyt 18 vuotta ja asut itsenäisesti vuokra-asunnossa, joten opintoraha on "
               f"{eur(STUDY_GRANT)} euroa kuukaudessa.",
               "You study full-time in a programme leading to a higher education degree at Esimerkkiyliopisto "
               "(TEST). You are over 18 and live independently in rented accommodation, so your study grant is "
               f"€{eur(STUDY_GRANT)} a month.")),
        para(t(f"Asumislisä on 80 prosenttia asumismenoista, kuitenkin enintään 80 prosenttia kuntaryhmän "
               f"enimmäisasumismenoista. Asumismenosi ovat {eur(rent)} euroa kuukaudessa ({ADDRESS[0]}). "
               f"Helsingissä asumismenot otetaan huomioon enintään {eur(MAX_HOUSING_COST_HELSINKI)} euroon "
               f"kuukaudessa asti, joten asumislisäsi on {eur(supplement)} euroa kuukaudessa.",
               "The housing supplement is 80 per cent of your housing costs, but no more than 80 per cent of the "
               f"maximum housing costs for your municipality group. Your housing costs are €{eur(rent)} a month "
               f"({ADDRESS[0]}). In Helsinki, housing costs are taken into account up to "
               f"€{eur(MAX_HOUSING_COST_HELSINKI)} a month, so your housing supplement is €{eur(supplement)} a "
               "month.")),
        KeepTogether([
            para(t("Tulot ja opintotuki vuonna 2026", "Income and student financial aid in 2026"), H2),
            para(t(f"Vuonna 2026 sinulle on myönnetty opintotukea {n_2026} kuukaudelle ({months_2026}). Kun "
                   f"tukikuukausia on {n_2026}, vuositulosi saavat olla vuonna 2026 enintään <b>{eur(limit)} euroa</b> "
                   f"({n_2026} x 1 118 euroa + {12 - n_2026} x 3 355 euroa).",
                   f"In 2026 you have been granted student financial aid for {n_2026} months ({months_2026}). With "
                   f"{n_2026} support months, your income in 2026 may be at most <b>€{eur(limit)}</b> "
                   f"({n_2026} x €1,118 + {12 - n_2026} x €3,355).")),
            para(t("Tuloihin luetaan veronalaiset tulot, esimerkiksi palkka. Opintotukea ja asumisen tukia ei lasketa "
                   "tuloiksi. Tulot lasketaan sen vuoden tuloiksi, jona ne on maksettu.",
                   "Income means taxable income, such as wages. Student financial aid and housing benefits are not "
                   "counted as income. Income counts for the year in which it is paid.")),
            para(t("Jos vuositulosi ylittävät tulorajan, Kela perii liikaa maksetun opintotuen, myös asumislisän, "
                   "takaisin ja lisää perittävään määrään 7,5 prosentin korotuksen. Voit välttää takaisinperinnän "
                   "peruuttamalla tukea tai palauttamalla sitä vapaaehtoisesti. Vuoden 2026 tuet voit palauttaa "
                   "30.4.2027 mennessä.",
                   "If your annual income exceeds the limit, Kela recovers the aid paid in excess, including the "
                   "housing supplement, and adds a 7.5 per cent surcharge to the amount recovered. You can avoid "
                   "recovery by cancelling aid or returning it voluntarily. You can return aid for 2026 by "
                   "30.4.2027.")),
        ]),
        para(t("Ilmoita muutoksista", "Report changes"), H2),
        para(t("Ilmoita Kelalle, jos osoitteesi tai asumismenosi muuttuvat, jos opintosi keskeytyvät tai jos tulosi "
               "muuttuvat niin, että vuoden tuloraja voi ylittyä. Voit ilmoittaa muutoksista OmaKelassa.",
               "Tell Kela if your address or housing costs change, if your studies are interrupted, or if your "
               "income changes so that the annual income limit may be exceeded. You can report changes in "
               "OmaKela.")),
        para(t("Sovelletut säännökset", "Provisions applied"), H2),
        para(t("Opintotukilaki (65/1994)", "Opintotukilaki (65/1994), the Student Financial Aid Act")),
        KeepTogether([
            para(t("Muutoksenhakuohje", "How to appeal"), H2),
            para(t(f"Jos olet tyytymätön päätökseen, voit hakea siihen oikaisua tekemällä oikaisuvaatimuksen. "
                   f"Oikaisuvaatimus on tehtävä <b>30 päivän kuluessa</b> siitä, kun olet saanut päätöksen tiedoksi. "
                   f"{receipt_rule}",
                   "If you are not satisfied with the decision, you can request a reconsideration. The request must "
                   f"be made <b>within 30 days</b> of the day you were notified of the decision. {receipt_rule}")),
            para(t("Voit tehdä oikaisuvaatimuksen OmaKelassa tai kirjallisesti osoitteeseen Kela (TEST), "
                   "Oikaisuvaatimukset, PL 999, 00000 TESTIKAUPUNKI. Kerro, mihin päätökseen haet oikaisua, millaista "
                   "muutosta vaadit ja millä perusteella.",
                   "You can make the request in OmaKela or in writing to Kela (TEST), Reconsideration requests, "
                   "P.O. Box 999, 00000 TESTIKAUPUNKI. State which decision you want reconsidered, what change you "
                   "seek and on what grounds.")),
            para(t("Kela antaa oikaisuvaatimukseen päätöksen. Siihen voi hakea muutosta valittamalla. Ohje valituksen "
                   "tekemisestä annetaan oikaisuvaatimukseen annetun päätöksen yhteydessä.",
                   "Kela issues a decision on the request for reconsideration. That decision can be appealed. "
                   "Instructions for appealing are given with the decision on the request.")),
        ]),
        Spacer(1, 4 * mm),
        para(t("Tämä päätös on tehty automaattisesti.", "This decision was made automatically."), SMALL),
    ]
    build(filename, t("Päätös opintotuesta", "Decision on student financial aid"), decision_id, story)


def study_grant_decision_spring():
    study_grant_decision(
        t("02-kela-opintotukipaatos-2025-12-10.pdf", "02-kela-study-grant-decision-2025-12-10.pdf"),
        "TEST-OT-2025-1210",
        date="10.12.2025", sent_line=t("10.12.2025 kirjeenä", "10.12.2025 by letter"),
        receipt_rule=t("Ellei muuta näytetä, katsotaan, että olet saanut kirjeenä lähetetyn päätöksen tiedoksi "
                       "seitsemäntenä päivänä sen lähettämisestä. Tämä päätös on lähetetty kirjeenä 10.12.2025.",
                       "Unless otherwise shown, you are deemed to have been notified of a decision sent by letter on "
                       "the seventh day after it was sent. This decision was sent by letter on 10.12.2025."),
        period="1.1.2026 - 30.4.2026", application_date="1.12.2025",
        months_2026=t("tammi-huhtikuu", "January-April"), n_2026=4,
        opening=t("Olet hakenut opintotukea kevätlukukaudelle 2026.",
                  "You have applied for student financial aid for the spring term 2026."),
    )


def study_grant_decision_autumn():
    study_grant_decision(
        t("09-kela-opintotukipaatos-2026-08-12.pdf", "09-kela-study-grant-decision-2026-08-12.pdf"),
        "TEST-OT-2026-0812",
        date="12.8.2026", sent_line=t("12.8.2026 OmaKelaan", "12.8.2026 to OmaKela"),
        receipt_rule=t("Ellei muuta näytetä, katsotaan, että olet saanut sähköisesti lähetetyn päätöksen tiedoksi "
                       "kolmantena päivänä sen lähettämisestä. Tämä päätös on lähetetty OmaKelaan 12.8.2026.",
                       "Unless otherwise shown, you are deemed to have been notified of a decision sent electronically "
                       "on the third day after it was sent. This decision was sent to OmaKela on 12.8.2026."),
        period="1.9.2026 - 31.12.2026", application_date="3.8.2026",
        months_2026=t("tammi-huhtikuu ja syys-joulukuu", "January-April and September-December"), n_2026=8,
        opening=t("Olet hakenut opintotukea syyslukukaudelle 2026. Lisäksi sinulle on myönnetty opintotukea ajalle "
                  "1.1.2026 - 30.4.2026 (päätös 10.12.2025).",
                  "You have applied for student financial aid for the autumn term 2026. You have also been granted "
                  "aid for 1.1.2026 - 30.4.2026 (decision of 10.12.2025)."),
    )


def summer_contract():
    story = [
        para(t("TYÖSOPIMUS", "EMPLOYMENT CONTRACT"), H1),
        para(t("Määräaikainen työsopimus - TEST-TS-2026-0312", "Fixed-term employment contract - TEST-TS-2026-0312"),
             SMALL),
        section(1, t("Sopijapuolet", "Parties"),
                t(f"<b>Työnantaja:</b> {SUMMER_EMPLOYER}, Y-tunnus {SUMMER_EMPLOYER_ID}, Datakatu 3, 00180 Helsinki.",
                  f"<b>Employer:</b> {SUMMER_EMPLOYER}, business ID {SUMMER_EMPLOYER_ID}, Datakatu 3, 00180 "
                  "Helsinki."),
                t(f"<b>Työntekijä:</b> {STUDENT}, henkilötunnus {HETU}, {ADDRESS[0]}, 00560 Helsinki.",
                  f"<b>Employee:</b> {STUDENT}, personal identity code {HETU}, {ADDRESS[0]}, 00560 Helsinki.")),
        section(2, t("Työsuhteen kesto", "Duration"),
                t("Työsuhde on määräaikainen ajalle <b>1.5.2026 - 31.8.2026</b>. Määräaikaisuuden peruste on kesätyö. "
                  "Koeaika on yksi (1) kuukausi.",
                  "The employment is fixed-term for <b>1.5.2026 - 31.8.2026</b>. The reason for the fixed term is "
                  "summer work. The trial period is one (1) month.")),
        section(3, t("Työtehtävät ja työpaikka", "Duties and place of work"),
                t("Kesätyöntekijä, ohjelmistokehitys. Työpaikka on työnantajan toimisto Helsingissä; etätyöstä voidaan "
                  "sopia erikseen.",
                  "Summer employee, software development. The place of work is the employer's office in Helsinki; "
                  "remote work can be agreed separately.")),
        section(4, t("Työaika", "Working hours"),
                t("Säännöllinen työaika on 37,5 tuntia viikossa.", "Regular working hours are 37.5 hours a week.")),
        section(5, t("Palkka", "Pay"),
                t(f"Kuukausipalkka on <b>{eur(SUMMER_SALARY)} euroa</b>. Palkka maksetaan kerran kuukaudessa "
                  "kuukauden viimeisenä pankkipäivänä työntekijän ilmoittamalle tilille.",
                  f"The monthly salary is <b>€{eur(SUMMER_SALARY)}</b>. It is paid once a month on the last banking "
                  "day of the month to the account the employee has given.")),
        section(6, t("Vuosiloma", "Annual leave"),
                t("Vuosiloma ja lomakorvaus määräytyvät vuosilomalain mukaan.",
                  "Annual leave and holiday compensation are determined under the Annual Holidays Act.")),
        section(7, t("Muut ehdot", "Other terms"),
                t("Työntekijä toimittaa verokortin työnantajalle ennen ensimmäistä palkanmaksua. Muilta osin "
                  "noudatetaan työsopimuslakia (55/2001).",
                  "The employee gives the employer a tax card before the first payday. Otherwise the Employment "
                  "Contracts Act (55/2001) applies.")),
        section(8, t("Allekirjoitukset", "Signatures"), t("Helsingissä 12.3.2026", "Helsinki, 12.3.2026")),
        Spacer(1, 10 * mm),
        signature_lines("Testi Esihenkilö", f"{t('Työnantaja', 'Employer')}, {SUMMER_EMPLOYER}", STUDENT,
                        t("Työntekijä", "Employee")),
    ]
    build(t("03-tyosopimus-kesatyo-datatiimi-2026.pdf", "03-employment-contract-summer-job-datatiimi-2026.pdf"),
          t("Työsopimus", "Employment contract"), "TEST-TS-2026-0312", story)


def tax_card_document(filename, footer_id, *, date, valid, card, kind_note, estimates, paid_so_far):
    def card_rows():
        return [
            [t("Ennakonpidätysprosentti (perusprosentti)", "Withholding rate (base rate)"), f"{pct(card['base'])} %"],
            [t("Tuloraja 1.1.2026 - 31.12.2026", "Income limit 1.1.2026 - 31.12.2026"), euros(card["limit"])],
            [t("Lisäprosentti", "Additional rate"), f"{pct(card['extra'])} %"],
            [t("Voimassa", "Valid"), valid],
        ]

    rows_style = [("FONTNAME", (1, 0), (1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, 0), (-1, -1), SHADE)]
    story = letter_head(vero_sender(), t("VEROKORTTI 2026", "TAX CARD 2026"), date, [STUDENT, *ADDRESS],
                        extra_right=[t("Muutosverokortti", "Revised tax card")])
    story += [
        para(t("Verokortti palkkaa ja etuuksia varten", "Tax card for wages and benefits"), H1),
        para(kind_note),
        key_values([[t("Nimi", "Name"), STUDENT], [t("Henkilötunnus", "Personal identity code"), HETU],
                    [t("Kotikunta 2026", "Municipality of residence 2026"), "Helsinki"]]),
        para(t("Verokorttisi", "Your tax card"), H2),
        table(card_rows(), [100 * mm, 70 * mm], header=False, style=rows_style),
        Spacer(1, 2 * mm),
        para(t("Perusprosentin mukaan pidätetään veroa tuloista siihen asti, kunnes tulosi ylittävät tulorajan. "
               "Tulorajan ylittävästä osasta pidätetään veroa lisäprosentin mukaan. Tuloraja koskee kaikkia tuloja, "
               "jotka saat vuoden aikana kaikilta maksajilta. Tämä verokortti korvaa aiemmat vuoden 2026 verokorttisi.",
               "Tax is withheld at the base rate until your income exceeds the income limit. On income above the "
               "limit, tax is withheld at the additional rate. The income limit covers all income you receive during "
               "the year from all payers. This tax card replaces your earlier 2026 tax cards.")),
        para(t("Verokortin laskennassa käytetyt tiedot", "Information used to calculate the tax card"), H2),
        table([[t("Tieto", "Item"), t("Euroa", "€")], *estimates], [120 * mm, 50 * mm], align_right_cols=(1,),
              total_rows=(len(estimates),)),
        Spacer(1, 2 * mm),
        para(paid_so_far),
        para(t(f"Arvioidut verot vuodelta 2026 yhteensä noin {round(card['tax'])} euroa. Laskelmassa on otettu huomioon "
               "Helsingin tuloveroprosentti 5,30 % ja automaattiset vähennykset. Et ole kirkon jäsen. Palkastasi "
               "pidätetään lisäksi työntekijän työeläkemaksu ja työttömyysvakuutusmaksu; ne eivät sisälly "
               "ennakonpidätysprosenttiin.",
               f"Your estimated taxes for 2026 total about €{round(card['tax'])}. The calculation takes into account "
               "Helsinki's municipal tax rate of 5.30% and automatic deductions. You are not a member of a church. "
               "The employee pension contribution and unemployment insurance contribution are also withheld from "
               "your pay; they are not included in the withholding rate."), SMALL),
        para(t("Jos tulosi muuttuvat, voit tehdä uuden verokortin OmaVerossa.",
               "If your income changes, you can request a new tax card in OmaVero."), SMALL),
        PageBreak(),
        para(t("VEROKORTTI PALKANMAKSAJALLE 2026", "TAX CARD FOR THE PAYER 2026"), H1),
        para(t("Anna tämä sivu palkanmaksajallesi. Palkanmaksaja ei tarvitse verokortin muita sivuja.",
               "Give this page to your employer. The payer does not need the other pages of the tax card.")),
        key_values([[t("Nimi", "Name"), STUDENT], [t("Henkilötunnus", "Personal identity code"), HETU]]),
        Spacer(1, 3 * mm),
        table(card_rows(), [100 * mm, 70 * mm], header=False, style=rows_style),
        Spacer(1, 4 * mm),
        para(t("Palkanmaksaja: pidätä veroa perusprosentin mukaan, kunnes tulorajaan asti maksetut tulot ylittyvät, "
               "ja sen jälkeen lisäprosentin mukaan.",
               "Payer: withhold tax at the base rate until the income paid exceeds the income limit, and at the "
               "additional rate after that."), SMALL),
    ]
    build(filename, t("Verokortti 2026", "Tax card 2026"), footer_id, story)


def summer_tax_card():
    tax_card_document(
        t("04-vero-muutosverokortti-2026-04-14.pdf", "04-vero-revised-tax-card-2026-04-14.pdf"), "TEST-VK-2026-0414",
        date="14.4.2026", valid="14.4.2026 - 31.1.2027", card=SUMMER_CARD,
        kind_note=t("Olet tehnyt uuden verokortin OmaVerossa 14.4.2026, koska arvioit tulojesi muuttuvan "
                    "kesätyön vuoksi.",
                    "You requested a new tax card in OmaVero on 14.4.2026 because you expect your income to change "
                    "due to a summer job."),
        estimates=[[t("Arvioidut palkkatulot 2026 (kesätyö 5-8/2026)", "Estimated wages 2026 (summer job 5-8/2026)"),
                    eur(4 * SUMMER_SALARY)],
                   [t("Arvioidut etuudet 2026 (opintoraha)", "Estimated benefits 2026 (study grant)"), eur(GRANT_2026)],
                   [t("Arvioidut tulot yhteensä", "Estimated income in total"), eur(4 * SUMMER_SALARY + GRANT_2026)]],
        paid_so_far=t(f"Tuloja maksettu 1.1.-14.4.2026: {eur(4 * STUDY_GRANT)} euroa (opintoraha), josta pidätetty "
                      "veroa 0,00 euroa.",
                      f"Income paid 1.1.-14.4.2026: €{eur(4 * STUDY_GRANT)} (study grant), of which €0.00 was "
                      "withheld in tax."),
    )


def new_tax_card():
    wages_so_far = 4 * SUMMER_SALARY
    tax_card_document(
        t("13-vero-muutosverokortti-2026-09-29.pdf", "13-vero-revised-tax-card-2026-09-29.pdf"), "TEST-VK-2026-0929",
        date="29.9.2026", valid="29.9.2026 - 31.1.2027", card=NEW_CARD,
        kind_note=t("Olet tehnyt uuden verokortin OmaVerossa 29.9.2026, koska aloitat uudessa työpaikassa "
                    f"({PART_TIME_EMPLOYER}) ja arvioit tulojesi kasvavan.",
                    "You requested a new tax card in OmaVero on 29.9.2026 because you are starting a new job "
                    f"({PART_TIME_EMPLOYER}) and expect your income to grow."),
        estimates=[[t("Maksetut palkkatulot 1.1.-29.9.2026", "Wages paid 1.1.-29.9.2026"), eur(wages_so_far)],
                   [t("Arvioidut palkkatulot 1.10.-31.12.2026 (3 x 1 700,00)",
                      "Estimated wages 1.10.-31.12.2026 (3 x 1,700.00)"), eur(3 * PART_TIME_MONTHLY_ESTIMATE)],
                   [t("Arvioidut etuudet 2026 (opintoraha)", "Estimated benefits 2026 (study grant)"), eur(GRANT_2026)],
                   [t("Arvioidut tulot yhteensä", "Estimated income in total"),
                    eur(wages_so_far + 3 * PART_TIME_MONTHLY_ESTIMATE + GRANT_2026)]],
        paid_so_far=t(f"Tuloja maksettu 1.1.-29.9.2026: {eur(wages_so_far + GRANT_PAID_BY_SEPT)} euroa, josta "
                      f"pidätetty veroa {eur(WITHHELD_BY_SEPT)} euroa. Uusi perusprosentti on laskettu niin, että "
                      "jo pidätetty vero otetaan huomioon.",
                      f"Income paid 1.1.-29.9.2026: €{eur(wages_so_far + GRANT_PAID_BY_SEPT)}, of which "
                      f"€{eur(WITHHELD_BY_SEPT)} was withheld in tax. The new base rate takes the tax already withheld "
                      "into account."),
    )


def summer_payslip(index, month, payday, period):
    n = int(month) - 4  # May is the first
    withholding = round(SUMMER_SALARY * SUMMER_CARD["base"] / 100, 2)
    tyel, tvm = round(SUMMER_SALARY * TYEL, 2), round(SUMMER_SALARY * TVM, 2)
    deductions = withholding + tyel + tvm
    story = letter_head(
        [f"<b>{SUMMER_EMPLOYER}</b>", f"{t('Y-tunnus', 'Business ID')} {SUMMER_EMPLOYER_ID}",
         "Datakatu 3, 00180 HELSINKI"],
        t("PALKKALASKELMA", "PAYSLIP"), f"{t('Maksupäivä', 'Payday')} {payday}", [STUDENT, *ADDRESS],
    )
    story += [
        key_values([
            [t("Työntekijä", "Employee"), STUDENT], [t("Henkilötunnus", "Personal identity code"), HETU],
            [t("Henkilönumero", "Employee number"), "TEST-1022"],
            [t("Tehtävä", "Position"), t("Kesätyöntekijä, ohjelmistokehitys", "Summer employee, software development")],
            [t("Työsuhde", "Employment"), t("Määräaikainen 1.5.2026 - 31.8.2026", "Fixed-term 1.5.2026 - 31.8.2026")],
            [t("Palkkakausi", "Pay period"), period], [t("Maksupäivä", "Payday"), payday],
            [t("Tilinumero", "Account"), IBAN],
            [t("Verokortti", "Tax card"),
             t(f"Perusprosentti {pct(SUMMER_CARD['base'])} %, tuloraja {eur(SUMMER_CARD['limit'])} euroa",
               f"Base rate {pct(SUMMER_CARD['base'])} %, income limit €{eur(SUMMER_CARD['limit'])}")],
        ]),
        para(t("Palkanosat", "Earnings"), H2),
        table([[t("Palkkalaji", "Pay type"), t("Määrä", "Quantity"), t("Yhteensä €", "Total €")],
               [t("Kuukausipalkka", "Monthly salary"), t("1 kk", "1 month"), eur(SUMMER_SALARY)],
               [t("Bruttopalkka", "Gross pay"), "", eur(SUMMER_SALARY)]],
              [100 * mm, 35 * mm, 35 * mm], total_rows=(2,), align_right_cols=(1, 2)),
        para(t("Vähennykset", "Deductions"), H2),
        table([[t("Vähennys", "Deduction"), t("Peruste €", "Basis €"), "%", t("Yhteensä €", "Total €")],
               [t("Ennakonpidätys", "Tax withheld"), eur(SUMMER_SALARY), eur(SUMMER_CARD["base"]), eur(withholding)],
               [t("Työntekijän eläkevakuutusmaksu (TyEL)", "Employee pension contribution (TyEL)"), eur(SUMMER_SALARY),
                eur(7.30), eur(tyel)],
               [t("Työttömyysvakuutusmaksu", "Unemployment insurance contribution"), eur(SUMMER_SALARY), eur(0.89),
                eur(tvm)],
               [t("Vähennykset yhteensä", "Total deductions"), "", "", eur(deductions)]],
              [70 * mm, 30 * mm, 35 * mm, 35 * mm], total_rows=(4,), align_right_cols=(1, 2, 3)),
        Spacer(1, 3 * mm),
        table([[t("Maksetaan tilille (nettopalkka)", "Paid to your account (net pay)"),
                t(f"{eur(SUMMER_SALARY - deductions)} €", f"€{eur(SUMMER_SALARY - deductions)}")]],
              [135 * mm, 35 * mm], header=False, align_right_cols=(1,),
              style=[("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 10),
                     ("BACKGROUND", (0, 0), (-1, -1), SHADE)]),
        para(f"{t('Kertymät', 'Year to date')} 1.1.2026 - {payday}", H2),
        table([[t("Kertymä", "Item"), t("Yhteensä €", "Total €")],
               [t("Bruttopalkka", "Gross pay"), eur(n * SUMMER_SALARY)],
               [t("Ennakonpidätys", "Tax withheld"), eur(n * withholding)],
               [t("TyEL-maksu", "TyEL contribution"), eur(n * tyel)],
               [t("Työttömyysvakuutusmaksu", "Unemployment insurance contribution"), eur(n * tvm)]],
              [135 * mm, 35 * mm], align_right_cols=(1,)),
        Spacer(1, 6 * mm),
        para(t("Palkkatiedot on ilmoitettu tulorekisteriin. Kysymykset: palkat@datatiimi.test",
               "The pay data has been reported to the Incomes Register. Questions: palkat@datatiimi.test"), SMALL),
    ]
    build(t(f"{index:02d}-palkkalaskelma-2026-{month}.pdf", f"{index:02d}-payslip-2026-{month}.pdf"),
          t("Palkkalaskelma", "Payslip"), f"TEST-PL-2026-{month}-1022", story)


def incomes_register_extract():
    payer = para(f"{SUMMER_EMPLOYER}<br/>{SUMMER_EMPLOYER_ID}", SMALL)
    withholding = round(SUMMER_SALARY * SUMMER_CARD["base"] / 100, 2)
    wage_rows = [[t("Maksupäivä", "Payment date"), t("Maksaja", "Payer"), t("Tulolaji", "Income type"),
                  t("Ansaintajakso", "Earning period"), t("Määrä €", "Amount €"),
                  t("Ennakonpidätys €", "Tax withheld €")]]
    for _, payday, period in SUMMER_PAYDAYS:
        wage_rows.append([payday, payer, t("Kuukausipalkka", "Monthly salary"), period, eur(SUMMER_SALARY),
                          eur(withholding)])
    wage_rows.append(["", "", t("Palkkatulot yhteensä", "Wages in total"), "", eur(4 * SUMMER_SALARY),
                      eur(4 * withholding)])

    kela = para("Kela (TEST)", SMALL)
    supplement = housing_supplement(500.00)
    benefit_rows = [[t("Maksupäivä", "Payment date"), t("Maksaja", "Payer"), t("Etuus", "Benefit"),
                     t("Kohdistuu ajalle", "Period"), t("Määrä €", "Amount €"), t("Ennakonpidätys €", "Tax withheld €")]]
    for payday, month, tax in [("2.1.2026", "1/2026", 0.0), ("2.2.2026", "2/2026", 0.0), ("2.3.2026", "3/2026", 0.0),
                               ("1.4.2026", "4/2026", 0.0), ("1.9.2026", "9/2026", SEPT_GRANT_WITHHELD)]:
        benefit_rows.append([payday, kela, t("Opintoraha", "Study grant"), month, eur(STUDY_GRANT), eur(tax)])
        benefit_rows.append([payday, kela, t("Opintotuen asumislisä", "Housing supplement"), month, eur(supplement),
                             eur(0.0)])
    benefit_rows.append(["", "", t("Etuudet yhteensä", "Benefits in total"), "", eur(5 * (STUDY_GRANT + supplement)),
                         eur(SEPT_GRANT_WITHHELD)])

    widths = [w * mm for w in t([20, 34, 34, 32, 22, 28], [23, 31, 34, 32, 22, 28])]
    story = [
        para(t("<b>Tulorekisteri (TEST)</b>", "<b>Incomes Register (TEST)</b>")),
        para(t("Ote tulorekisteristä - tulotiedot", "Incomes Register extract - income data"), H1),
        key_values([[t("Henkilö", "Person"), STUDENT], [t("Henkilötunnus", "Personal identity code"), HETU],
                    [t("Hakuehto", "Search criteria"),
                     t("Maksupäivä 1.1.2026 - 28.9.2026", "Payment date 1.1.2026 - 28.9.2026")],
                    [t("Ote muodostettu", "Extract created"), t("28.9.2026 klo 09.15", "28.9.2026 at 09.15")]]),
        para(t("Palkkatiedot", "Wages"), H2),
        table(wage_rows, widths, total_rows=(len(wage_rows) - 1,), align_right_cols=(4, 5)),
        para(t("Etuustiedot", "Benefits"), H2),
        table(benefit_rows, widths, total_rows=(len(benefit_rows) - 1,), align_right_cols=(4, 5)),
        Spacer(1, 5 * mm),
        para(t("Otteella näkyvät tiedot, jotka maksajat ovat ilmoittaneet tulorekisteriin hakuehdon mukaiselta ajalta. "
               "Tulot näytetään maksupäivän mukaan. Jos tiedoissa on virhe, ota yhteyttä tulon maksajaan.",
               "The extract shows the data that payers have reported to the Incomes Register for the period in the "
               "search criteria. Income is shown by payment date. If the data is wrong, contact the payer."), SMALL),
    ]
    build(t("10-tulorekisteriote-2026-01-09.pdf", "10-incomes-register-extract-2026-01-09.pdf"),
          t("Ote tulorekisteristä", "Incomes Register extract"), "TEST-TR-20260928", story)


def part_time_offer():
    story = letter_head(
        [f"<b>{PART_TIME_EMPLOYER}</b>", f"{t('Y-tunnus', 'Business ID')} {PART_TIME_EMPLOYER_ID}",
         "Koodikuja 2, 00150 HELSINKI"],
        t("TYÖTARJOUS", "JOB OFFER"), "24.9.2026", [STUDENT, *ADDRESS],
    )
    story += [
        para(t("Työtarjous: osa-aikainen ohjelmistokehittäjä", "Job offer: part-time software developer"), H1),
        para(t(f"Hei {STUDENT.split()[0]}, kiitos haastattelusta. Tarjoamme sinulle osa-aikaista, toistaiseksi "
               "voimassa olevaa työtä ohjelmistokehittäjänä <b>1.10.2026 alkaen</b>.",
               f"Hi {STUDENT.split()[0]}, thank you for the interview. We offer you a permanent part-time position "
               "as a software developer <b>from 1.10.2026</b>.")),
        key_values([
            [t("Tuntipalkka", "Hourly wage"), euros(HOURLY_WAGE)],
            [t("Työaika", "Working hours"), t("Vaihteleva, 10-25 tuntia viikossa opintojesi mukaan",
                                              "Variable, 10-25 hours a week to fit your studies")],
            [t("Palkanmaksu", "Pay"), t("Kerran kuukaudessa, kuukauden viimeisenä pankkipäivänä",
                                        "Once a month, on the last banking day of the month")],
            [t("Koeaika", "Trial period"), t("3 kuukautta", "3 months")],
        ]),
        Spacer(1, 3 * mm),
        para(t("Vastaathan tarjoukseen viimeistään <b>2.10.2026</b>. Jos hyväksyt tarjouksen, toimita meille "
               "verokorttisi ennen ensimmäistä palkanmaksua. Ilman verokorttia joudumme pidättämään palkasta veroa "
               "60 prosenttia.",
               "Please reply to the offer by <b>2.10.2026</b>. If you accept, give us your tax card before the first "
               "payday. Without a tax card we have to withhold 60 per cent tax from your pay.")),
        para(t("Sopimusluonnos on seuraavalla sivulla.", "The draft contract is on the next page.")),
        Spacer(1, 6 * mm),
        para(t("Ystävällisin terveisin", "Kind regards") + "<br/>Testi Rekrytoija, " + PART_TIME_EMPLOYER),
        PageBreak(),
        para(t("TYÖSOPIMUS - LUONNOS", "EMPLOYMENT CONTRACT - DRAFT"), H1),
        para(t("<b>LUONNOS - EI ALLEKIRJOITETTU.</b> TEST-TS-2026-0924", "<b>DRAFT - NOT SIGNED.</b> TEST-TS-2026-0924"),
             SMALL),
        section(1, t("Sopijapuolet", "Parties"),
                t(f"<b>Työnantaja:</b> {PART_TIME_EMPLOYER}, Y-tunnus {PART_TIME_EMPLOYER_ID}, Koodikuja 2, 00150 "
                  "Helsinki.",
                  f"<b>Employer:</b> {PART_TIME_EMPLOYER}, business ID {PART_TIME_EMPLOYER_ID}, Koodikuja 2, 00150 "
                  "Helsinki."),
                t(f"<b>Työntekijä:</b> {STUDENT}, henkilötunnus {HETU}.",
                  f"<b>Employee:</b> {STUDENT}, personal identity code {HETU}.")),
        section(2, t("Työsuhteen kesto", "Duration"),
                t("Työsuhde on voimassa toistaiseksi <b>1.10.2026 alkaen</b>. Koeaika on kolme (3) kuukautta.",
                  "The employment is valid until further notice <b>from 1.10.2026</b>. The trial period is three (3) "
                  "months.")),
        section(3, t("Työtehtävät", "Duties"),
                t("Ohjelmistokehittäjä (osa-aikainen). Työ tehdään työnantajan toimistossa tai etänä erikseen "
                  "sovittavalla tavalla.",
                  "Software developer (part-time). The work is done at the employer's office or remotely as agreed "
                  "separately.")),
        section(4, t("Työaika", "Working hours"),
                t("Työaika on vaihteleva, vähintään 10 ja enintään 25 tuntia viikossa. Työvuorot sovitaan "
                  "työntekijän opintojen mukaan viimeistään viikkoa etukäteen.",
                  "Working hours vary between a minimum of 10 and a maximum of 25 hours a week. Shifts are agreed "
                  "around the employee's studies at least one week in advance.")),
        section(5, t("Palkka", "Pay"),
                t(f"Tuntipalkka on <b>{eur(HOURLY_WAGE)} euroa</b>. Palkkakausi on kalenterikuukausi, ja palkka "
                  "maksetaan kuukauden viimeisenä pankkipäivänä tehtyjen tuntien mukaan.",
                  f"The hourly wage is <b>€{eur(HOURLY_WAGE)}</b>. The pay period is the calendar month, and pay for "
                  "the hours worked is paid on the last banking day of the month.")),
        section(6, t("Vuosiloma", "Annual leave"),
                t("Vuosiloma ja lomaraha määräytyvät vuosilomalain mukaan.",
                  "Annual leave and holiday pay are determined under the Annual Holidays Act.")),
        section(7, t("Muut ehdot", "Other terms"),
                t("Muilta osin noudatetaan työsopimuslakia (55/2001).",
                  "Otherwise the Employment Contracts Act (55/2001) applies.")),
        section(8, t("Allekirjoitukset", "Signatures"), t("Helsingissä ___.___.2026", "Helsinki, ___.___.2026")),
        Spacer(1, 10 * mm),
        signature_lines("", f"{t('Työnantaja', 'Employer')}, {PART_TIME_EMPLOYER}", "", t("Työntekijä", "Employee")),
    ]
    build(t("11-tyotarjous-ja-sopimusluonnos-koodipaja-2026-09-24.pdf",
            "11-job-offer-and-draft-contract-koodipaja-2026-09-24.pdf"),
          t("Työtarjous", "Job offer"), "TEST-TS-2026-0924", story)


# --- Incomes Register report (layout of the real "Raportti tulonsaajalle", ../register.pdf) -----------
REG_BLUE = colors.Color(52 / 255, 79 / 255, 121 / 255)
REG_GREY = colors.Color(148 / 255, 148 / 255, 148 / 255)
REG_TEXT = colors.Color(60 / 255, 60 / 255, 61 / 255)
REG_BAR = colors.Color(137 / 255, 196 / 255, 221 / 255)
REG_HEADER_BG = colors.Color(230 / 255, 235 / 255, 240 / 255)
REG_STRIPE = colors.Color(245 / 255, 247 / 255, 248 / 255)
REG_BOX = colors.Color(229 / 255, 234 / 255, 239 / 255)
REG_DARK = colors.Color(51 / 255, 78 / 255, 119 / 255)
REG_MID = colors.Color(128 / 255, 142 / 255, 171 / 255)
REG_LEFT, REG_RIGHT = 27.0, 568.0  # table edges on A4, in points

REG_CELL = ParagraphStyle("reg_cell", fontName="Helvetica", fontSize=9, leading=10.6, textColor=REG_TEXT)
REG_CELL_RIGHT = ParagraphStyle("reg_cell_right", REG_CELL, alignment=TA_RIGHT)
REG_MONTH = ParagraphStyle("reg_month", REG_CELL, fontName="Helvetica-Bold", textColor=REG_BLUE)
REG_HEAD = ParagraphStyle("reg_head", REG_CELL, fontName="Helvetica-Bold", fontSize=11, leading=13, textColor=REG_BLUE)
REG_HEAD_RIGHT = ParagraphStyle("reg_head_right", REG_HEAD, alignment=TA_RIGHT)
REG_TITLE = ParagraphStyle("reg_title", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=REG_BLUE)
REG_PAYER = ParagraphStyle("reg_payer", fontName="Helvetica-Bold", fontSize=12.5, leading=15, textColor=REG_BLUE,
                           spaceBefore=15)


def _month_name(payday):
    month = int(payday.split(".")[1])
    return t(["Tammikuu", "Helmikuu", "Maaliskuu", "Huhtikuu", "Toukokuu", "Kesäkuu", "Heinäkuu", "Elokuu",
              "Syyskuu", "Lokakuu", "Marraskuu", "Joulukuu"],
             ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December"])[month - 1] + " 2026"


def _income_types():
    return t(["Suoritukset yhteensä",
              "Työeläkevakuutusmaksun perusteena olevat tulot",
              "Työtapaturma- ja ammattitautivakuutusmaksun perusteena olevat tulot",
              "Työttömyysvakuutusmaksun perusteena olevat tulot",
              "Sairausvakuutusmaksun perusteena olevat tulot",
              "Työntekijän työeläkevakuutusmaksut",
              "Työntekijän työttömyysvakuutusmaksut",
              "Ennakonpidätykset"],
             ["Payments in total",
              "Income subject to earnings-related pension insurance contribution",
              "Income subject to accident and occupational disease insurance contribution",
              "Income subject to unemployment insurance contribution",
              "Income subject to health insurance contribution",
              "Employee's earnings-related pension insurance contributions",
              "Employee's unemployment insurance contributions",
              "Tax withheld"])


def _wage_items(gross, tax):
    """The 8 income-type rows of one wage payment."""
    return list(zip(_income_types(), [gross] * 5 + [round(gross * TYEL, 2), round(gross * TVM, 2), tax]))


# Kela's spring payments (paid on the 1st or the next banking day) and the months they are for.
SPRING_GRANT_PAYMENTS = [("2.1.2026", "1.1.2026–31.1.2026"), ("2.2.2026", "1.2.2026–28.2.2026"),
                         ("2.3.2026", "1.3.2026–31.3.2026"), ("1.4.2026", "1.4.2026–30.4.2026")]


def _study_grant_items(period, grant, supplement, tax):
    """One Kela payment: the study grant, the tax-free housing supplement and the tax withheld."""
    return [(t(f"Opintoraha, ajalle {period}", f"Study grant, for {period}"), grant),
            (t(f"Opintotuen asumislisä, ajalle {period}", f"Housing supplement, for {period}"), supplement),
            (t("Ennakonpidätykset", "Tax withheld"), tax)]


def _register_table(payments):
    """One payer's payments: per month a heading row, each payment's rows and the month's total rows."""
    rows = [[para(t("Maksupäivä", "Payment date"), REG_HEAD), para(t("Tulon tai maksun tyyppi",
             "Type of income or payment"), REG_HEAD), para(t("Summa", "Amount"), REG_HEAD_RIGHT)]]
    kinds = ["header"]
    for payday, items in payments:  # one payment a month in these cases
        rows.append([para(_month_name(payday), REG_MONTH), "", ""])
        kinds.append("month")
        for first in (payday, t("Kuukausi yhteensä", "Month total")):
            for i, (label, amount) in enumerate(items):
                rows.append([para(first if i == 0 else "", REG_CELL), para(label, REG_CELL),
                             para(eur(amount), REG_CELL_RIGHT)])
                kinds.append("last" if i == len(items) - 1 else "row")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (1, 0), (1, -1), 25),
        ("BACKGROUND", (0, 0), (-1, 0), REG_HEADER_BG),
        ("TOPPADDING", (0, 0), (-1, 0), 8),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ]
    padding = {"month": (6.5, 0.5), "row": (1.3, 1.3), "last": (1.3, 4.0)}
    for r, kind in enumerate(kinds[1:], start=1):
        top, bottom = padding[kind]
        style += [("TOPPADDING", (0, r), (-1, r), top), ("BOTTOMPADDING", (0, r), (-1, r), bottom)]
        if (r - 1) % 2 == 1:  # stripes alternate over every body row, the month headings included
            style.append(("BACKGROUND", (0, r), (-1, r), REG_STRIPE))
    table_ = Table(rows, colWidths=[134, 294, 113], repeatRows=1, hAlign="LEFT")
    table_.setStyle(TableStyle(style))
    return table_


class _RegisterCanvas(Canvas):
    """Writes "n(N)" on every page after the cover once the page count is known."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._page_states = []

    def showPage(self):
        self._page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._page_states) - 1
        for number, state in enumerate(self._page_states):
            self.__dict__.update(state)
            if number:
                self.setFont("Helvetica", 9.5)
                self.setFillColor(REG_GREY)
                self.drawRightString(564, HEIGHT - 67.5, f"{number}({total})")
            super().showPage()
        super().save()


def _register_marks(c, footer_id):
    """Bottom chevron bar, TEST footer and watermark, shared by every page."""
    c.saveState()
    c.setFillColor(REG_BOX)
    c.rect(REG_LEFT, 27, REG_RIGHT - REG_LEFT, 5, stroke=0, fill=1)
    for color, points in [(REG_DARK, [(25.6, 32), (46.2, 32), (50.4, 27), (25.6, 27)]),
                          (REG_MID, [(55.4, 32), (77.8, 32), (77.8, 27), (55.4, 27)]),
                          (REG_MID, [(86.6, 32), (118.6, 32), (114.3, 27), (83.8, 27)])]:
        path = c.beginPath()
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        path.close()
        c.setFillColor(color)
        c.drawPath(path, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#B00020"))
    c.setFont("Helvetica-Bold", 6.5)
    c.drawString(REG_LEFT, 14, t("TESTIASIAKIRJA - TEST DOCUMENT - EI OIKEA ASIAKIRJA. Kaikki tiedot ovat keksittyjä.",
                                 "TEST DOCUMENT - NOT A REAL DOCUMENT - UNOFFICIAL ENGLISH TRANSLATION. "
                                 "All data is fictional.") + f"  {footer_id}")
    c.setFillColor(colors.black)
    c.setFillAlpha(0.06)
    c.setFont("Helvetica-Bold", 120)
    c.translate(WIDTH / 2, HEIGHT / 2)
    c.rotate(35)
    c.drawCentredString(0, -40, "TEST")
    c.restoreState()


def _register_header(c, lines):
    c.setFillColor(REG_BAR)
    c.rect(27, HEIGHT - 56.8, 7, 31.2, stroke=0, fill=1)
    c.setFillColor(REG_BLUE)
    c.setFont("Helvetica-Bold", 11.5)
    baselines = [38.5] if len(lines) == 1 else [37.5, 52.5]
    for line, baseline in zip(lines, baselines):
        c.drawString(40, HEIGHT - baseline, line)


def incomes_register_report(filename_fi, filename_en, footer_id, *, created_date, created_time, period, payers,
                            benefits=()):
    period_dash = period.replace("-", "–")

    def cover(c, doc):
        c.saveState()
        _register_header(c, t(["Raportti", "tulonsaajalle"], ["Report for the", "income earner"]))
        c.setFillColor(REG_GREY)
        c.setFont("Helvetica", 9.5)
        c.drawRightString(563, HEIGHT - 35.5, created_date)
        c.drawRightString(563, HEIGHT - 48, t(f"klo {created_time}", f"at {created_time}"))
        c.saveState()  # the wordmark's horizontal scale must not leak into later text
        text = c.beginText()
        text.setFont("Helvetica-Bold", 44)
        text.setHorizScale(72)
        wordmark = t("TULOREKISTERI", "INCOMES REGISTER")
        width = c.stringWidth(wordmark, "Helvetica-Bold", 44) * 0.72
        text.setTextOrigin(WIDTH / 2 - width / 2, HEIGHT - 452)
        text.setFillColor(REG_BLUE)
        text.textOut(wordmark)
        c.drawText(text)
        c.restoreState()
        c.setFillColor(REG_BLUE)
        c.setFont("Helvetica-Bold", 17)
        c.drawCentredString(WIDTH / 2, HEIGHT - 534, t("TULOREKISTERIOTE", "INCOMES REGISTER EXTRACT"))
        c.setFillColor(REG_BOX)
        c.rect(25.6, 27, 541, HEIGHT - 612 - 27, stroke=0, fill=1)
        fields = t([("Tulonsaaja:", STUDENT), ("Tunniste", HETU), ("Maakoodi:", "FI Suomi"),
                    ("Tunnisteen tyyppi:", "Henkilötunnus (suomalainen)"), ("Aikaväli:", period_dash)],
                   [("Income earner:", STUDENT), ("Identifier", HETU), ("Country code:", "FI Finland"),
                    ("Identifier type:", "Personal identity code (Finnish)"), ("Period:", period_dash)])
        c.setFillColor(REG_BLUE)
        for i, (label, value) in enumerate(fields):
            label_w = c.stringWidth(label + " ", "Helvetica-Bold", 11)
            x = WIDTH / 2 - (label_w + c.stringWidth(value, "Helvetica", 11)) / 2
            y = HEIGHT - 647.5 - i * 28.4
            c.setFont("Helvetica-Bold", 11)
            c.drawString(x, y, label + " ")
            c.setFont("Helvetica", 11)
            c.drawString(x + label_w, y, value)
        c.restoreState()
        _register_marks(c, footer_id)

    def content(c, doc):
        c.saveState()
        _register_header(c, [t("Tulorekisteriote", "Incomes Register extract")])
        c.setFillColor(REG_GREY)
        c.setFont("Helvetica", 10)
        c.drawRightString(564, HEIGHT - 37, f"{t('Aikaväli', 'Period')}: {period}")
        c.restoreState()
        _register_marks(c, footer_id)

    out_dir = OUT / "en" if LANG == "en" else OUT
    filename = t(filename_fi, filename_en)
    doc = BaseDocTemplate(
        str(out_dir / filename), pagesize=A4, leftMargin=0, rightMargin=0, topMargin=0, bottomMargin=0,
        title=t("Tulorekisteriote", "Incomes Register extract") + " (TEST)",
        author="rAIndeer synthetic test fixture", subject="TEST DOCUMENT - all data is fictional",
        creator=f"evals/fixtures/documents/{OUT.name}/make_student_documents.py", invariant=1,
    )
    frame = Frame(REG_LEFT, 36, REG_RIGHT - REG_LEFT, HEIGHT - 84 - 36, leftPadding=0, rightPadding=0,
                  topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate("cover", [frame], onPage=cover),
                          PageTemplate("content", [frame], onPage=content)])
    story = [NextPageTemplate("content"), PageBreak(), para(t("Maksetut palkat", "Wages paid"), REG_TITLE)]
    for name, business_id, payments in payers:
        story += [para(f"{t('Maksaja', 'Payer')}: {name}, {business_id}", REG_PAYER), Spacer(1, 16.5),
                  _register_table(payments)]
    if benefits:  # the section's layout is assumed: the template only shows wages (README)
        story += [PageBreak(), para(t("Maksetut etuudet", "Benefits paid"), REG_TITLE),
                  para(f"{t('Maksaja', 'Payer')}: Kela (TEST)", REG_PAYER), Spacer(1, 16.5),
                  _register_table(benefits)]
    doc.build(story, canvasmaker=_RegisterCanvas)
    print(f"wrote {'en/' if LANG == 'en' else ''}{filename}")


def register_report():
    tax = round(SUMMER_SALARY * SUMMER_CARD["base"] / 100, 2)
    incomes_register_report(
        "10b-tulorekisteriote-raportti-2026-01-08.pdf", "10b-incomes-register-report-2026-01-08.pdf",
        "TEST-TR-20260928-R", created_date="28.9.2026", created_time="9.15", period="1.1.2026-31.8.2026",
        payers=[(SUMMER_EMPLOYER, SUMMER_EMPLOYER_ID,
                 [(payday, _wage_items(SUMMER_SALARY, tax)) for _, payday, _ in SUMMER_PAYDAYS])],
        # The spring grant was paid under the basic 2026 card at 0,0 % (no tax withheld).
        benefits=[(payday, _study_grant_items(period, STUDY_GRANT, housing_supplement(500.00), 0.0))
                  for payday, period in SPRING_GRANT_PAYMENTS],
    )


def print_derivation():
    print(f"Summer tax card: tax {SUMMER_CARD['tax']:.2f} on {4 * SUMMER_SALARY + GRANT_2026:.2f} -> "
          f"base {SUMMER_CARD['base']} %, limit {SUMMER_CARD['limit']}, extra {SUMMER_CARD['extra']} %")
    print(f"New tax card: tax {NEW_CARD['tax']:.2f}, withheld so far {WITHHELD_BY_SEPT:.2f} -> "
          f"base {NEW_CARD['base']} %, limit {NEW_CARD['limit']}, extra {NEW_CARD['extra']} %")
    print(f"Income limit 2026 (8 support months): {annual_income_limit(8)}; housing supplement 500/750: "
          f"{housing_supplement(500)}/{housing_supplement(750)}")


def render(lang):
    global LANG
    LANG = lang
    if lang == "en":
        (OUT / "en").mkdir(exist_ok=True)
    current_lease()
    study_grant_decision_spring()
    summer_contract()
    summer_tax_card()
    for i, (month, payday, period) in enumerate(SUMMER_PAYDAYS, start=5):
        summer_payslip(i, month, payday, period)
    study_grant_decision_autumn()
    incomes_register_extract()
    register_report()
    part_time_offer()
    new_lease_draft()
    new_tax_card()


if __name__ == "__main__":
    render("fi")
    render("en")
    print_derivation()
