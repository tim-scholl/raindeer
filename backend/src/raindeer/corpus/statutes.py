"""The statutes in the corpus (owner, 2026-10-24): ids, titles and benefit tags (ADR-0020).

Titles are Finlex's `docTitle` of each act's `latest` consolidated version in Finnish and
Swedish, read 2026-10-26. Benefit tags approved by the owner at the task 5.1 plan (2026-10-26):
the deadline table's acts and hallintolaki are `procedure`.
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Self

from pydantic import model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import BenefitTag, Language, NonEmptyText, StatuteId, StatuteType


class Statute(DomainModel):
    statute_id: StatuteId
    type: StatuteType
    titles: Mapping[Language, NonEmptyText]
    benefit_tags: frozenset[BenefitTag]

    @model_validator(mode="after")
    def _both_titles(self) -> Self:
        if set(self.titles) != set(Language):
            raise ValueError("a statute needs a title in every language")
        return self


def _act(statute_id: str, fin: str, swe: str, *tags: BenefitTag) -> Statute:
    return Statute(
        statute_id=statute_id,
        type=StatuteType.ACT,
        titles={Language.FIN: fin, Language.SWE: swe},
        benefit_tags=frozenset(tags),
    )


_STATUTES = (
    _act("434/2003", "Hallintolaki", "Förvaltningslag", BenefitTag.PROCEDURE),
    _act(
        "938/2014",
        "Laki yleisestä asumistuesta",
        "Lag om allmänt bostadsbidrag",
        BenefitTag.HOUSING_ALLOWANCE,
    ),
    _act("1412/1997", "Laki toimeentulotuesta", "Lag om utkomststöd", BenefitTag.TOIMEENTULOTUKI),
    _act("48/2026", "Yleistukilaki", "Lag om allmänt stöd", BenefitTag.YLEISTUKI),
    # The deadline table's sources (phase 4): period counting, electronic service, Kela's act.
    _act(
        "150/1930",
        "Laki säädettyjen määräaikain laskemisesta",
        "Lag om beräknande av laga tid",
        BenefitTag.PROCEDURE,
    ),
    _act(
        "13/2003",
        "Laki sähköisestä asioinnista viranomaistoiminnassa",
        "Lag om elektronisk kommunikation i myndigheternas verksamhet",
        BenefitTag.PROCEDURE,
    ),
    _act(
        "731/2001",
        "Laki Kansaneläkelaitoksesta",
        "Lag om Folkpensionsanstalten",
        BenefitTag.PROCEDURE,
    ),
)

STATUTES: Mapping[StatuteId, Statute] = MappingProxyType({s.statute_id: s for s in _STATUTES})


def get_statute(statute_id: StatuteId) -> Statute:
    try:
        return STATUTES[statute_id]
    except KeyError:
        raise KeyError(f"statute {statute_id} is not in the corpus") from None
