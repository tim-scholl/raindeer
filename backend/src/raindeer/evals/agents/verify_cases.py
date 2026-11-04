"""The verifier's recorded cases (task 7.11): a handful of the agent eval's labelled legal claims,
judged by the verify alias against their sections as the Finlex fixtures serve them.

`just record-verify` judges each case against the live gateway and writes one cassette per claim
under evals/fixtures/llm/agents/verify/; `--live` runs without writing. pytest replays them
(tests/agents/test_agents_verifier_cassettes.py). The passages are built from the fixtures, not a
database, so a request body is the same on every run. The eval's precision over the whole set is
task 7.8b's; these cases pin the verifier's requests and a few of its answers.
"""

import argparse
import asyncio
import gzip
import sys
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Final
from uuid import NAMESPACE_URL, uuid5

from raindeer.agents.claims import CheckedClaim, RunEvidence
from raindeer.agents.verifier import Judgement, judge
from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.corpus.akn import parse_statute
from raindeer.corpus.history import HistoricalWording, StatuteHistory, build_history
from raindeer.corpus.tools import Passage
from raindeer.domain.claims import Claim, ClaimKind, SectionCitation
from raindeer.domain.corpus import Language
from raindeer.evals.agents.claims import LabelledClaim, load_claims
from raindeer.evals.agents.refs import SectionCite, corpus_language
from raindeer.evals.corpus_fixtures import fixture_path, read_manifest
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "agents" / "verify"
RERECORD_HINT: Final = "rerun `just record-verify` against a live gateway"
# Supported, unsupported and partly, in Finnish and Swedish (evals/golden/agents/claims.yaml).
CASE_IDS: Final = ("c-01", "c-02", "c-03", "c-04", "c-43", "c-44")


def cases() -> list[LabelledClaim]:
    by_id = {claim.id: claim for claim in load_claims().claims}
    return [by_id[case_id] for case_id in CASE_IDS]


def cassette_path(case: LabelledClaim) -> Path:
    return CASSETTES_DIR / f"{case.id}.json"


@cache
def _history(statute_id: str, language: Language) -> StatuteHistory:
    versions = read_manifest()["statutes"][statute_id][language]["versions"]
    return build_history(
        parse_statute(
            gzip.decompress(fixture_path(statute_id, language, entry["version"]).read_bytes())
        )
        for entry in versions
    )


def _passage(cite: SectionCite, case: LabelledClaim) -> Passage:
    """The section's wording served on the claim's `as_of`, as a corpus tool returns it."""
    language = corpus_language(case.language)
    found = _history(cite.statute, language).in_force(cite.section, case.as_of)
    if not isinstance(found, HistoricalWording):
        raise ValueError(f"{case.id}: {cite.statute} § {cite.section} is not covered")
    # A fixed id: it never goes to the model, but the evidence is the same on every run.
    key = f"{cite.statute}/{cite.section}/{language}/{found.valid_from}"
    return Passage(
        section_version_id=uuid5(NAMESPACE_URL, key),
        statute_id=cite.statute,
        section_key=cite.section,
        label=found.label,
        heading=found.heading,
        subsections=found.subsections,
        valid_from=found.valid_from,
        valid_to=found.valid_to,
        repealed=found.repealed,
    )


def checked_case(case: LabelledClaim) -> tuple[CheckedClaim, RunEvidence]:
    """The labelled claim as it would pass the code checks, with the passages it cites."""
    if case.kind is not ClaimKind.LEGAL:
        raise ValueError(f"{case.id}: only legal claims are recorded here")
    evidence = RunEvidence(as_of=case.as_of, language=corpus_language(case.language))
    passages = [_passage(cite, case) for cite in case.sections]
    evidence.passages.update({p.section_version_id: p for p in passages})
    claim = Claim(
        kind=case.kind,
        parts=case.parts,
        citations=tuple(SectionCitation(section_version_id=p.section_version_id) for p in passages),
    )
    return CheckedClaim(claim=claim, slots=()), evidence


def client(settings: Settings, mode: LlmReplayMode, cassette: Path | None) -> LlmClient:
    transport = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


async def run_case(settings: Settings, mode: LlmReplayMode, case: LabelledClaim) -> Judgement:
    claim, evidence = checked_case(case)
    async with client(settings, mode, None if mode == "live" else cassette_path(case)) as llm:
        found = await judge(llm, claim, evidence)
    if found is None:
        raise RuntimeError(f"{case.id}: the judge's answer was invalid twice")
    return found


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-verify",
        description="Judge the verifier's recorded cases against the live gateway (task 7.11).",
    )
    parser.add_argument("--case", action="append", choices=CASE_IDS)
    parser.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    return parser


async def _run(settings: Settings, selected: Sequence[LabelledClaim], live: bool) -> int:
    mode: LlmReplayMode = "live" if live else "record"
    differ = 0
    for case in selected:
        found = await run_case(settings, mode, case)
        same = found.verdict.value == case.label.value
        differ += not same
        mark = "ok" if same else "differs"
        print(
            f"{case.id}: {found.verdict.value} ({found.reason.value}), label {case.label.value}"
            f" [{mark}]",
            flush=True,
        )
    return differ


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-verify: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    selected = [case for case in cases() if args.case is None or case.id in args.case]
    differ = asyncio.run(_run(settings, selected, args.live))
    # A verdict that differs from its label is reported, not a failure: the cassette pins it.
    if differ:
        print(f"record-verify: {differ} verdict(s) differ from their labels", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
