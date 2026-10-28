"""The references stage (`corpus.ingest_refs`, task 5.8): rows for hand-built wordings (texts
marked TEST), and the references of every fixture wording with their counts pinned; the counts
are task 5.8's Notes."""

from collections import Counter
from datetime import UTC, date, datetime

import pytest
from test_corpus_history import ACTS, recorded_history

from corpus_support import amendment, parsed_section, parsed_version
from raindeer.commands.corpus.ingest_statute import (
    FetchedVersion,
    IngestStatute,
    Stored,
    plan_ingest,
)
from raindeer.corpus.akn import ActRef, ParsedSection
from raindeer.corpus.history import build_history
from raindeer.corpus.ingest_refs import key_order, stage, wording_references
from raindeer.corpus.references import ResolvedKind, Unresolved
from raindeer.domain.corpus import Language, RefKind

NOW = datetime(2026, 10, 28, 12, 0, tzinfo=UTC)
ACT = amendment("20160100", date(2016, 7, 1))


def section(key: str, text: str, refs: tuple[ActRef, ...] = ()) -> ParsedSection:
    return parsed_section(key, text).evolve(refs=refs)


def command(*sections: ParsedSection) -> IngestStatute:
    version = parsed_version("20160100", sections, [ACT])
    return IngestStatute(
        statute_id="938/2014",
        language=Language.FIN,
        versions=(
            FetchedVersion(
                version_number="20160100",
                date_consolidated=None,
                source_hash="0" * 64,
                snapshot_key="finlex/2014/938/fin@20160100/TEST.xml",
                fetched_at=NOW,
            ),
        ),
        history=build_history([version]),
    )


async def test_the_stage_returns_a_row_per_target_of_each_new_wording() -> None:
    rikoslaki = ActRef(
        href="https://finlex.fi/TEST/39/1889",
        text="rikoslain 40 luvun 5 §:n",
        statute_id="39/1889",
        chapter=None,
        section=None,
    )
    ingest = command(
        section("7", "TEST 8 §:ssä ja hallintolain (434/2003) 50 §:n 2 momentissa"),
        section("8", "TEST 1 momentissa ja 8 §:ssä; 7\u20139 §:ssä"),
        section("8a", "TEST rikoslain 40 luvun 5 §:n mukaan", (rikoslaki,)),
        section("9", "TEST ilman viittauksia"),
    )
    new = plan_ingest(Stored(), ingest, NOW).new
    rows = (await stage(ingest, new)).refs
    by_key = {n.section_version.id: n.wording.id.key for n in new}
    found = [
        (
            by_key[r.from_section_version_id],
            r.target_statute_id,
            r.target_section_key,
            r.target_subsection,
            r.kind,
            r.in_corpus,
        )
        for r in rows
    ]
    assert found == [
        ("7", "938/2014", "8", None, RefKind.SAME_ACT, True),
        ("7", "434/2003", "50", 2, RefKind.OTHER_ACT, True),
        # The citing section isn't a row; the range takes the act's keys, 8 a included.
        ("8", "938/2014", "7", None, RefKind.SAME_ACT, True),
        ("8", "938/2014", "8a", None, RefKind.SAME_ACT, True),
        ("8", "938/2014", "9", None, RefKind.SAME_ACT, True),
        # The Finlex `<ref>` gives the act a name alone doesn't.
        ("8a", "39/1889", "40:5", None, RefKind.OTHER_ACT, False),
    ]
    created = {n.section_version.id: n.section_version.created_at for n in new}
    assert all(r.created_at == r.updated_at == created[r.from_section_version_id] for r in rows)


async def test_no_new_wordings_no_rows() -> None:
    ingest = command(section("1", "TEST 2 §:ssä"))
    assert (await stage(ingest, ())).refs == ()


# --- Every fixture -------------------------------------------------------------------------------


def fixture_counts(language: Language) -> tuple[int, Counter[str]]:
    """Rows the stage would store for every wording of one language, and references per kind."""
    rows = 0
    counts: Counter[str] = Counter()
    for statute_id, act_language in ACTS:
        if act_language is not language:
            continue
        history = recorded_history(statute_id, language)
        order = key_order(history)
        for wording in history.wordings:
            parsed = wording_references(history, wording, order)
            rows += len(parsed.targets)
            counts.update({kind.value: n for kind, n in parsed.resolved.items()})
            counts.update(u.kind.value for u in parsed.unresolved)
    return rows, counts


# Pinned 2026-10-28 (task 5.8 Notes): a parser change that moves these needs the Notes updated.
FIXTURE_COUNTS = {
    Language.FIN: (
        925,
        {
            "section": 502,
            "act": 294,
            "own_section": 335,
            "own_chapter": 1,
            "named_act": 145,
            "anaphora": 29,
        },
    ),
    Language.SWE: (
        852,
        {
            "section": 482,
            "act": 263,
            "own_section": 330,
            "own_chapter": 1,
            "named_act": 93,
            "anaphora": 73,
            "no_section": 2,
        },
    ),
}


@pytest.mark.parametrize(("statute_id", "language"), ACTS)
def test_every_citing_act_target_is_a_key_of_that_act(statute_id: str, language: Language) -> None:
    history = recorded_history(statute_id, language)
    order = key_order(history)
    for wording in history.wordings:
        for target in wording_references(history, wording, order).targets:
            if target.statute_id == statute_id:
                assert target.section_key is None or target.section_key in order


@pytest.mark.parametrize("language", list(Language))
def test_references_over_every_fixture(language: Language) -> None:
    rows, counts = fixture_counts(language)
    assert (rows, dict(counts)) == FIXTURE_COUNTS[language]
    assert set(counts) <= {k.value for k in ResolvedKind} | {k.value for k in Unresolved}
