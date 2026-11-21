"""Legal sources of the deadline rules (ADR-0018).

Each carries the statute, the section, the URL (Finlex, or EUR-Lex for an EU regulation), the
date it was checked and the wording it relies on. A Finlex source also has an anchor into the
corpus (task 6.3): plain data, resolved to a section version by `get_section` where it is read,
never here (the engine stays pure). The EU sources aren't in the corpus and stay text.
Every source here is listed under "Needs owner review" in `STATUS.md` until signed off.

One source is an authority's published instruction, not a statute (ADR-0034, 5): Kela's page on
returning study aid, with no anchor into the corpus (the act isn't in it).
"""

from datetime import date

from pydantic import Field

from raindeer.domain.base import DomainModel

FINLEX_150_1930 = "https://www.finlex.fi/fi/laki/ajantasa/1930/19300150"
FINLEX_434_2003 = "https://www.finlex.fi/fi/laki/ajantasa/2003/20030434"
FINLEX_13_2003 = "https://www.finlex.fi/fi/laki/ajantasa/2003/20030013"
FINLEX_731_2001 = "https://www.finlex.fi/fi/laki/ajantasa/2001/20010731"
FINLEX_938_2014 = "https://www.finlex.fi/fi/laki/ajantasa/2014/20140938"
FINLEX_48_2026 = "https://www.finlex.fi/fi/laki/ajantasa/2026/20260048"
FINLEX_1412_1997 = "https://www.finlex.fi/fi/laki/ajantasa/1997/19971412"
EUR_LEX_2016_679 = "https://eur-lex.europa.eu/legal-content/FI/TXT/?uri=CELEX:32016R0679"
EUR_LEX_1182_71 = "https://eur-lex.europa.eu/legal-content/FI/TXT/?uri=CELEX:31971R1182"


class CorpusAnchor(DomainModel):
    """Where a Finlex source sits in the corpus: the act, the section key as the corpus keys it
    (`49c`, not `49 c §`) and, where the quote is one subsection, its number counted from 1."""

    statute_id: str
    section_key: str
    subsection: int | None = Field(default=None, ge=1)


class LegalSource(DomainModel):
    """A statute section a rule follows: `statute_id` as Finlex numbers it (`150/1930`) or the
    EU regulation's number (`2016/679`), the section (`5 §`, `12 artikla 3 kohta`), the text's
    URL, when it was read, and the words relied on. `anchor` is None for an EU source and for an
    authority's own page (`statute` is its title, `statute_id` its host)."""

    statute: str
    statute_id: str
    section: str
    url: str
    anchor: CorpusAnchor | None = None
    checked_on: date
    text: str


COUNTING_RULE = LegalSource(
    statute="Laki säädettyjen määräaikain laskemisesta",
    statute_id="150/1930",
    section="2 §",
    url=FINLEX_150_1930,
    anchor=CorpusAnchor(statute_id="150/1930", section_key="2", subsection=1),
    checked_on=date(2026, 10, 16),
    text=(
        "Jos ajanmääräyksenä on jokin määrä päiviä nimitetyn päivän jälkeen, niin tätä päivää ei "
        "lueta määräaikaan."
    ),
)

# Wording as amended by 358/1966. "Pyhäpäivä" isn't defined in the act: the church holidays
# (kirkolliset juhlapäivät, kirkkolaki) and Sundays, as the Almanac Office of the University of
# Helsinki lists them; `holidays.Finland` supplies their dates.
DEADLINE_HOLIDAYS = LegalSource(
    statute="Laki säädettyjen määräaikain laskemisesta",
    statute_id="150/1930",
    section="5 §",
    url=FINLEX_150_1930,
    anchor=CorpusAnchor(statute_id="150/1930", section_key="5", subsection=1),
    checked_on=date(2026, 10, 16),
    text=(
        "Kun määräpäivä tai määräajan viimeinen päivä on pyhäpäivä, itsenäisyyspäivä, "
        "vapunpäivä, joulu- tai juhannusaatto tahi arkilauantai, saa tehtävän toimittaa "
        "ensimmäisenä arkipäivänä sen jälkeen."
    ),
)

# Delivery: the deemed day of service (task 4.3). The texts quote the subsection relied on.

ORDINARY_SERVICE = LegalSource(
    statute="Hallintolaki",
    statute_id="434/2003",
    section="59 §",
    url=FINLEX_434_2003,
    anchor=CorpusAnchor(statute_id="434/2003", section_key="59"),
    checked_on=date(2026, 10, 16),
    text=(
        "Tavallinen tiedoksianto toimitetaan postitse kirjeellä vastaanottajalle. "
        "Vastaanottajan katsotaan saaneen asiasta tiedon seitsemäntenä päivänä kirjeen "
        "lähettämisestä, jollei muuta näytetä."
    ),
)

HANDED_OVER = LegalSource(
    statute="Hallintolaki",
    statute_id="434/2003",
    section="60 §",
    url=FINLEX_434_2003,
    anchor=CorpusAnchor(statute_id="434/2003", section_key="60", subsection=2),
    checked_on=date(2026, 10, 16),
    text=(
        "Asiakirja voidaan myös luovuttaa tiedoksiannon vastaanottajalle tai tämän edustajalle. "
        "Tiedoksiannosta on tällöin laadittava kirjallinen todistus, josta on käytävä ilmi "
        "tiedoksiannon toimittaja ja vastaanottaja sekä tiedoksiannon ajankohta."
    ),
)

ELECTRONIC_SERVICE = LegalSource(
    statute="Laki sähköisestä asioinnista viranomaistoiminnassa",
    statute_id="13/2003",
    section="19 §",
    url=FINLEX_13_2003,
    anchor=CorpusAnchor(statute_id="13/2003", section_key="19", subsection=3),
    checked_on=date(2026, 10, 16),
    text=(
        "Asiakirja katsotaan annetun tiedoksi kolmantena päivänä viestin lähettämisestä, jollei "
        "muuta näytetä."
    ),
)

KELA_POSTED_DECISION = LegalSource(
    statute="Laki Kansaneläkelaitoksesta",
    statute_id="731/2001",
    section="20 a §",
    url=FINLEX_731_2001,
    anchor=CorpusAnchor(statute_id="731/2001", section_key="20a", subsection=1),
    checked_on=date(2026, 10, 16),
    text=(
        "Kansaneläkelaitoksen toimeenpantavaksi säädettyä etuutta koskeva päätös lähetetään "
        "postitse kirjeellä. Vastaanottajan katsotaan saaneen päätöksestä tiedon seitsemäntenä "
        "päivänä kirjeen lähettämisestä, jollei muuta näytetä."
    ),
)

# The subsection refers to 13/2003 § 19(2); the 3rd-day rule it sets aside is now § 19(3).
KELA_ELECTRONIC_DECISION = LegalSource(
    statute="Laki Kansaneläkelaitoksesta",
    statute_id="731/2001",
    section="20 a §",
    url=FINLEX_731_2001,
    anchor=CorpusAnchor(statute_id="731/2001", section_key="20a", subsection=2),
    checked_on=date(2026, 10, 16),
    text=(
        "Päätöksen sähköisestä tiedoksiannosta säädetään sähköisestä asioinnista "
        "viranomaistoiminnasta annetussa laissa. Mainitun lain 19 §:n 2 momentissa säädetystä "
        "poiketen päätös katsotaan kuitenkin annetun tiedoksi seitsemäntenä päivänä viestin "
        "lähettämisestä, jollei muuta näytetä."
    ),
)

# Appeal windows (task 4.3): who hears the appeal, and the period from service.

RECONSIDERATION_PERIOD = LegalSource(
    statute="Hallintolaki",
    statute_id="434/2003",
    section="49 c §",
    url=FINLEX_434_2003,
    anchor=CorpusAnchor(statute_id="434/2003", section_key="49c", subsection=1),
    checked_on=date(2026, 10, 16),
    text="Oikaisuvaatimus on tehtävä 30 päivän kuluessa päätöksen tiedoksisaannista.",
)

# Quoted as the consolidated text reads: it names the board by its earlier name; 48/2026 § 35
# names the sosiaaliturva-asioiden muutoksenhakulautakunta.
HOUSING_ALLOWANCE_APPEAL = LegalSource(
    statute="Laki yleisestä asumistuesta",
    statute_id="938/2014",
    section="34 §",
    url=FINLEX_938_2014,
    anchor=CorpusAnchor(statute_id="938/2014", section_key="34", subsection=2),
    checked_on=date(2026, 10, 16),
    text=(
        "Kansaneläkelaitoksen tämän lain nojalla antamaan päätökseen tyytymätön saa hakea siihen "
        "muutosta sosiaaliturvan muutoksenhakulautakunnalta kirjallisella valituksella."
    ),
)

HOUSING_ALLOWANCE_APPEAL_PERIOD = LegalSource(
    statute="Laki yleisestä asumistuesta",
    statute_id="938/2014",
    section="35 §",
    url=FINLEX_938_2014,
    anchor=CorpusAnchor(statute_id="938/2014", section_key="35", subsection=1),
    checked_on=date(2026, 10, 16),
    text=(
        "Valituskirjelmä on toimitettava Kansaneläkelaitokselle viimeistään 30 päivänä sen "
        "päivän jälkeen, jona asianosaisen katsotaan saaneen päätöksestä tiedon. Asianosaisen "
        "katsotaan saaneen päätöksestä tiedon seitsemäntenä päivänä sen päivän jälkeen, jona "
        "päätös on postitettu hänen ilmoittamaansa osoitteeseen, jos muutoksenhaun yhteydessä ei "
        "muuta näytetä."
    ),
)

YLEISTUKI_APPEAL = LegalSource(
    statute="Yleistukilaki",
    statute_id="48/2026",
    section="35 §",
    url=FINLEX_48_2026,
    anchor=CorpusAnchor(statute_id="48/2026", section_key="35", subsection=1),
    checked_on=date(2026, 10, 16),
    text=(
        "Kansaneläkelaitoksen tämän lain nojalla antamaan päätökseen tyytymätön saa hakea siihen "
        "muutosta sosiaaliturva-asioiden muutoksenhakulautakunnalta."
    ),
)

YLEISTUKI_APPEAL_PERIOD = LegalSource(
    statute="Yleistukilaki",
    statute_id="48/2026",
    section="36 §",
    url=FINLEX_48_2026,
    anchor=CorpusAnchor(statute_id="48/2026", section_key="36", subsection=1),
    checked_on=date(2026, 10, 16),
    text=(
        "Valituskirjelmä on toimitettava Kansaneläkelaitokselle viimeistään 30 päivänä sen "
        "päivän jälkeen, jona asianosaisen katsotaan saaneen päätöksestä tiedon."
    ),
)

TOIMEENTULOTUKI_RECONSIDERATION = LegalSource(
    statute="Laki toimeentulotuesta",
    statute_id="1412/1997",
    section="24 §",
    url=FINLEX_1412_1997,
    anchor=CorpusAnchor(statute_id="1412/1997", section_key="24", subsection=2),
    checked_on=date(2026, 10, 16),
    text=(
        "Tässä laissa tarkoitettuun Kansaneläkelaitoksen päätökseen saa vaatia oikaisua. "
        "Oikaisuvaatimuksesta säädetään hallintolaissa."
    ),
)

# Reply periods (task 4.11). The EU texts are the Finnish ones of the Official Journal (the GDPR
# also as consolidated, 4.5.2016; same wording), read through the Publications Office.

GDPR_REPLY_PERIOD = LegalSource(
    statute="Yleinen tietosuoja-asetus (EU) 2016/679",
    statute_id="2016/679",
    section="12 artikla 3 kohta",
    url=EUR_LEX_2016_679,
    checked_on=date(2026, 10, 17),
    text=(
        "Rekisterinpitäjän on toimitettava rekisteröidylle tiedot toimenpiteistä, joihin on "
        "ryhdytty 15–22 artiklan nojalla "  # noqa: RUF001 - the Official Journal's en dash
        "tehdyn pyynnön johdosta ilman aiheetonta viivytystä ja joka tapauksessa kuukauden "
        "kuluessa pyynnön vastaanottamisesta."
    ),
)

# The GDPR doesn't say how a month is counted; the EDPB counts it by 1182/71 (Guidelines 01/2022
# on the right of access, v2.1, paragraphs 160-161, read 2026-10-17).
EU_MONTH_PERIOD = LegalSource(
    statute="Neuvoston asetus (ETY, Euratom) N:o 1182/71 määräaikoihin sovellettavista säännöistä",
    statute_id="1182/71",
    section="3 artikla 2 kohta c alakohta",
    url=EUR_LEX_1182_71,
    checked_on=date(2026, 10, 17),
    text=(
        "viikkoina, kuukausina tai vuosina ilmaistu määräaika alkaa kulua määräajan ensimmäisen "
        "päivän ensimmäisen tunnin alussa ja päättyy määräajan viimeisen viikon, kuukauden tai "
        "vuoden sen päivän viimeisen tunnin kuluttua umpeen, joka nimeltään tai "
        "järjestysnumeroltaan vastaa määräajan alkamispäivää. Jos kuukausina tai vuosina "
        "ilmaistun määräajan viimeisessä kuukaudessa ei ole päivää, jona määräajan tulisi "
        "päättyä, määräaika päättyy tuon kuukauden viimeisen päivän viimeisen tunnin kuluttua "
        "umpeen."
    ),
)

EU_LAST_DAY = LegalSource(
    statute="Neuvoston asetus (ETY, Euratom) N:o 1182/71 määräaikoihin sovellettavista säännöistä",
    statute_id="1182/71",
    section="3 artikla 4 kohta",
    url=EUR_LEX_1182_71,
    checked_on=date(2026, 10, 17),
    text=(
        "Jos muina kuin tunteina ilmaistun määräajan viimeinen päivä on yleinen vapaapäivä, "
        "sunnuntai tai lauantai, määräaika päättyy seuraavan työpäivän viimeisen tunnin kuluttua "
        "umpeen."
    ),
)

# The holidays are the member state's own; the engine uses the 150/1930 § 5 days for them
# (`calendar.is_deadline_holiday`), not the list Finland reports to the Commission.
EU_PUBLIC_HOLIDAYS = LegalSource(
    statute="Neuvoston asetus (ETY, Euratom) N:o 1182/71 määräaikoihin sovellettavista säännöistä",
    statute_id="1182/71",
    section="2 artikla 1 kohta",
    url=EUR_LEX_1182_71,
    checked_on=date(2026, 10, 17),
    text=(
        "Tätä asetusta sovellettaessa `yleisillä vapaapäivillä` tarkoitetaan kaikkia siinä "
        "jäsenvaltiossa tai yhteisön toimielimessä yleisiksi vapaapäiviksi määriteltyjä päiviä, "
        "jossa toimi on määrä suorittaa."
    ),
)

# A published instruction of Kela, read 2026-11-21 (snapshot
# `evals/fixtures/reference/kela/opintotuki-palautus-korkeakoulu.txt`); the quote is verbatim.
# The page has no section headings, so `section` is the page's version as it shows it.
KELA_STUDY_AID_RETURN = LegalSource(
    statute="Kela: Opintotuen peruminen ja palauttaminen korkeakoulussa",
    statute_id="kela.fi",
    section="Sivu päivitetty 29.9.2026",
    url="https://www.kela.fi/opintotuen-peruminen-ja-palauttaminen-korkeakoulussa",
    checked_on=date(2026, 11, 21),
    text="Edelliseltä vuodelta saatu opintotuki täytyy palauttaa viimeistään huhtikuun 30. päivä.",
)
