"""The agent eval's labelled claims, `evals/golden/agents/claims.yaml` (task 7.8, ADR-0024).

Claims as the verifier gets them, text runs and slots, each with what it cites and a label: is it
supported by what it cites? The labels are drafted by the agent and checked by the owner; the
eval measures the verifier's `supported` precision against them.
"""

from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, Self

from pydantic import Field, model_validator

from raindeer.domain.claims import ClaimKind, ClaimPart, SlotName, ValueSlot
from raindeer.domain.kinds import Locale
from raindeer.evals.agents.refs import (
    Golden,
    GoldenObject,
    GoldenSetError,
    PersonaName,
    SectionCite,
    Text,
    known_slots,
    load_file,
)
from raindeer.evals.documents.paths import REPO_DIR

CLAIMS_FILE: Final = REPO_DIR / "evals" / "golden" / "agents" / "claims.yaml"


class ClaimsError(GoldenSetError):
    pass


class Label(StrEnum):
    """The verifier's answers (ADR-0024); only `supported` claims are shown."""

    SUPPORTED = "supported"
    PARTLY = "partly"
    UNSUPPORTED = "unsupported"


class LabelledClaim(Golden):
    id: str = Field(pattern=r"^c-\d{2,3}$")
    kind: ClaimKind
    # The persona whose objects a `case` claim cites; None for a `legal` claim.
    persona: PersonaName | None = None
    # The answer's locale; a legal claim's sections are read in its corpus language.
    language: Locale
    as_of: date
    parts: Annotated[tuple[ClaimPart, ...], Field(min_length=1)]
    sections: tuple[SectionCite, ...] = ()
    objects: tuple[GoldenObject, ...] = ()
    label: Label
    # Why the label: what the cited source says, and where the claim departs from it.
    reason: Text

    @model_validator(mode="after")
    def _cites_its_kind(self) -> Self:
        if self.kind is ClaimKind.LEGAL:
            if self.persona is not None or self.objects:
                raise ValueError("a legal claim has no persona and cites only sections")
            if not self.sections:
                raise ValueError("a legal claim cites at least one section")
            if self.slots():
                raise ValueError("a legal claim has no slots: a slot reads an object")
            sections = [(s.statute, s.section) for s in self.sections]
            if len(set(sections)) != len(sections):
                raise ValueError("a section is cited twice")
        elif self.kind is ClaimKind.CASE:
            if self.persona is None:
                raise ValueError("a case claim names the persona whose objects it cites")
            if self.sections or not self.objects:
                raise ValueError("a case claim cites only objects, at least one")
        else:
            raise ValueError("the set holds legal or case claims")
        known_slots(frozenset(self.slots()))
        return self

    def slots(self) -> tuple[SlotName, ...]:
        return tuple(p.slot for p in self.parts if isinstance(p, ValueSlot))


class ClaimSet(Golden):
    version: Text
    claims: tuple[LabelledClaim, ...]

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        ids = [c.id for c in self.claims]
        if len(set(ids)) != len(ids):
            raise ValueError("claim ids must be unique")
        return self


def load_claims(path: Path = CLAIMS_FILE) -> ClaimSet:
    return load_file(path, ClaimSet, ClaimsError)
