"""The referral catalog, `docs/catalog/referrals.yaml` (ADR-0023, ADR-0024).

An out-of-scope chat question gets one of these entries and nothing else: a fixed code, the
organisation it points to, and when to refer. The texts here are working texts in English; the
display texts are i18n strings keyed by the code (ADR-0011). The owner signs the catalog off.
"""

from pathlib import Path
from typing import Annotated, Final, Self

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from raindeer.domain.kinds import Locale
from raindeer.domain.values import Code

REFERRALS_FILE: Final = Path(__file__).resolve().parents[4] / "docs" / "catalog" / "referrals.yaml"

_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ReferralsError(ValueError):
    """The referral catalog is missing or malformed."""


class _Entry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Referral(_Entry):
    code: Code
    # The organisation's name in each locale.
    organisation: dict[Locale, _Text]
    # When the chat refers here, and the questions near it that stay in scope.
    when: _Text
    not_when: _Text
    # Working text in English for the i18n files.
    text: _Text

    @model_validator(mode="after")
    def _every_locale(self) -> Self:
        if set(self.organisation) != set(Locale):
            raise ValueError("organisation needs a name in every locale")
        return self


class ReferralCatalog(_Entry):
    version: _Text
    referrals: tuple[Referral, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_codes(self) -> Self:
        codes = [r.code for r in self.referrals]
        if len(set(codes)) != len(codes):
            raise ValueError("referral codes must be unique")
        return self

    def codes(self) -> set[str]:
        return {r.code for r in self.referrals}

    def get(self, code: str) -> Referral:
        for referral in self.referrals:
            if referral.code == code:
                return referral
        raise KeyError(code)


def load_referrals(path: Path = REFERRALS_FILE) -> ReferralCatalog:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return ReferralCatalog.model_validate(data)
    except (OSError, yaml.YAMLError) as error:
        raise ReferralsError(f"{path}: cannot read ({type(error).__name__})") from None
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors(include_url=False, include_context=False)
        )
        raise ReferralsError(f"{path}: {problems}") from None
