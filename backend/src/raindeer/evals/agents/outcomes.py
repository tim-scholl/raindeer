"""What a recorded agent eval run keeps for its replay to reproduce (task 7.16), as the extraction
eval's `outcomes.json` does.

Per run: its kind, language, how many claims it showed and removed, its referral and failure, and
a fingerprint of the claims shown. Per labelled claim: the verifier's verdict. Per alias: the
calls and tokens. A replay that differs means the code that calls or scores the agents changed
what the recording measured.

The fingerprint hashes each shown claim's text runs, slot names and values, and what each citation
names (a section by statute, key and validity start; an object by type; a catalog entry by code),
never the ids: every run seeds and ingests afresh, so ids differ between a recording and its
replay. The file holds no claim text.
"""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from raindeer.domain.claims import (
    CalculationCitation,
    CatalogCitation,
    CitationRef,
    ObjectCitation,
    SectionCitation,
    ShownClaim,
    TextRun,
)
from raindeer.evals.agents.runs import EvalRuns, ShownRun
from raindeer.evals.agents.usage import UsageTally

OUTCOMES_FORMAT: Final = 1

type Outcomes = dict[str, Any]


def outcomes_of(runs: EvalRuns, usage: UsageTally) -> Outcomes:
    return {
        "format": OUTCOMES_FORMAT,
        "runs": {shown.id: _run(shown) for shown in runs.shown},
        "verdicts": {
            id: None if verdict is None else verdict.value
            for id, verdict in sorted(runs.verdicts.items())
        },
        "usage": usage.as_json(),
    }


def differing(recorded: Outcomes, replayed: Outcomes) -> list[str]:
    """The entries that differ, as `runs/<id>`, `verdicts/<id>` or `usage/<alias>`, sorted."""
    found = []
    for section in ("runs", "verdicts", "usage"):
        before: dict[str, Any] = recorded.get(section, {})
        after: dict[str, Any] = replayed.get(section, {})
        for key in sorted(before.keys() | after.keys()):
            if before.get(key) != after.get(key):
                found.append(f"{section}/{key}")
    return found


def read_outcomes(path: Path) -> Outcomes | None:
    if not path.is_file():
        return None
    found: Outcomes = json.loads(path.read_text(encoding="utf-8"))
    return found


def write_outcomes(path: Path, outcomes: Outcomes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(outcomes, indent=2, ensure_ascii=False, sort_keys=True)
    path.write_text(text + "\n", encoding="utf-8")


def _run(shown: ShownRun) -> dict[str, Any]:
    run = shown.run
    return {
        "kind": shown.kind.value,
        "language": shown.language.value,
        "claims": len(run.claims),
        "removed_claims": run.removed_claims,
        "referral": run.referral,
        "failure": run.failure,
        "fingerprint": _fingerprint(shown, run.claims),
    }


def fingerprint(shown: ShownRun) -> str:
    """The run's shown claims as `outcomes.json` keeps them; the owner's rating (task 7.16b) holds
    to the answer it rated by it."""
    return _fingerprint(shown, shown.run.claims)


def _fingerprint(shown: ShownRun, claims: Sequence[ShownClaim]) -> str:
    named = [_named(shown, claim) for claim in claims]
    canonical = json.dumps(named, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _named(shown: ShownRun, claim: ShownClaim) -> dict[str, Any]:
    slots = iter(claim.slots)
    parts: list[object] = []
    for part in claim.claim.parts:
        if isinstance(part, TextRun):
            parts.append(part.text)
        else:
            slot = next(slots)
            parts.append({"slot": slot.slot, "value": slot.value.model_dump(mode="json")})
    return {
        "kind": claim.claim.kind.value,
        "parts": parts,
        "citations": [_cited(shown, c) for c in claim.claim.citations],
    }


def _cited(shown: ShownRun, citation: CitationRef) -> str:
    match citation:
        case SectionCitation():
            found = shown.run.evidence.passages.get(citation.section_version_id)
            if found is None:
                return "section not retrieved"
            return f"{found.statute_id} {found.section_key} from {found.valid_from.isoformat()}"
        case ObjectCitation():
            return citation.object.type.value
        case CatalogCitation():
            return citation.entry
        case CalculationCitation():
            # The What if assistant's (ADR-0033); the agents this eval runs write none.
            return f"{citation.result.value} of the answer"
