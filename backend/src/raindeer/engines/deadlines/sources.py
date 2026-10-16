"""Legal sources of the deadline rules, cited as text (ADR-0018).

Linking them to corpus section versions comes with phase 5; until then each rule carries the
statute, the section, the Finlex URL, the date it was checked and the wording it relies on.
Every source here is listed under "Needs owner review" in `STATUS.md` until signed off.
"""

from datetime import date

from raindeer.domain.base import DomainModel

FINLEX_150_1930 = "https://www.finlex.fi/fi/laki/ajantasa/1930/19300150"
FINLEX_434_2003 = "https://www.finlex.fi/fi/laki/ajantasa/2003/20030434"
FINLEX_13_2003 = "https://www.finlex.fi/fi/laki/ajantasa/2003/20030013"
FINLEX_731_2001 = "https://www.finlex.fi/fi/laki/ajantasa/2001/20010731"
FINLEX_938_2014 = "https://www.finlex.fi/fi/laki/ajantasa/2014/20140938"
FINLEX_48_2026 = "https://www.finlex.fi/fi/laki/ajantasa/2026/20260048"
FINLEX_1412_1997 = "https://www.finlex.fi/fi/laki/ajantasa/1997/19971412"


class LegalSource(DomainModel):
    """A statute section a rule follows: `statute_id` as Finlex numbers it (`150/1930`), the
    section (`5 §`), the consolidated text's URL, when it was read, and the words relied on."""

    statute: str
    statute_id: str
    section: str
    url: str
    checked_on: date
    text: str


COUNTING_RULE = LegalSource(
    statute="Laki säädettyjen määräaikain laskemisesta",
    statute_id="150/1930",
    section="2 §",
    url=FINLEX_150_1930,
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
    checked_on=date(2026, 10, 16),
    text=(
        "Tässä laissa tarkoitettuun Kansaneläkelaitoksen päätökseen saa vaatia oikaisua. "
        "Oikaisuvaatimuksesta säädetään hallintolaissa."
    ),
)
