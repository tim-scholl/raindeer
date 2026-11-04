"""A decision's stored explanation (ADR-0024, task 7.12): four modes of verified claims.

Only claims the verifier kept are stored, each with the values its slots had when it was judged.
The headline is one claim; without it there is no explanation (`failed`). Each other mode
records how many of its claims were removed, so the UI can say some statements were left out.
"""

from collections.abc import Iterator
from typing import Annotated, Final

from pydantic import Field, NonNegativeInt, StringConstraints

from raindeer.domain.base import DomainModel
from raindeer.domain.claims import ShownClaim

# The prompt an explanation was written with, as `<name>/<version>`: a new version means a new
# explanation on the next request (ADR-0024).
ExplainPromptVersion = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*/v[0-9]+$")]
MAX_LEGAL_BASIS_LENGTH: Final = 500
MAX_UNRESOLVED: Final = 50
# A decision's `legal_basis` string, as the letter printed it.
LegalBasisText = Annotated[str, StringConstraints(min_length=1, max_length=MAX_LEGAL_BASIS_LENGTH)]


class ExplainedMode(DomainModel):
    claims: tuple[ShownClaim, ...] = ()
    removed_claims: NonNegativeInt = 0


class ExplanationContent(DomainModel):
    """The four modes of the decision view (prototype `Decision.dc.html`)."""

    headline: ShownClaim
    plain_language: ExplainedMode
    # Selkokieli in Finnish, lättläst svenska in Swedish, plain English in English.
    easy_language: ExplainedMode
    legal_detail: ExplainedMode
    # Legal basis strings that matched no section served on the explanation's `as_of`: the view
    # says the provision couldn't be found in the corpus instead of citing it.
    unresolved_legal_basis: Annotated[
        tuple[LegalBasisText, ...], Field(max_length=MAX_UNRESOLVED)
    ] = ()

    @property
    def modes(self) -> tuple[ExplainedMode, ...]:
        return (self.plain_language, self.easy_language, self.legal_detail)

    @property
    def removed_claims(self) -> int:
        return sum(mode.removed_claims for mode in self.modes)

    def claims(self) -> Iterator[ShownClaim]:
        """Every stored claim, the headline first, then each mode's in order."""
        yield self.headline
        for mode in self.modes:
            yield from mode.claims
