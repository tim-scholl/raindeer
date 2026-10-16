"""Legal sources of the deadline rules, cited as text (ADR-0018).

Linking them to corpus section versions comes with phase 5; until then each rule carries the
statute, the section, the Finlex URL, the date it was checked and the wording it relies on.
Every source here is listed under "Needs owner review" in `STATUS.md` until signed off.
"""

from datetime import date

from raindeer.domain.base import DomainModel

FINLEX_150_1930 = "https://www.finlex.fi/fi/laki/ajantasa/1930/19300150"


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
