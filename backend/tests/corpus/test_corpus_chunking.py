"""Chunks of a section version (ADR-0021, task 5.9): the `corpus_chunk` v1 text, the split at
subsections over the budget, content hashes and the embedding batches."""

import hashlib
from collections import Counter

import pytest
from test_corpus_history import ACTS, recorded_history

from raindeer.corpus.chunking import (
    CHUNK_BUDGET_CHARS,
    ChunkSource,
    chunk_section,
    embed_batches,
    source_of,
)
from raindeer.corpus.statutes import get_statute
from raindeer.domain.corpus import Language
from raindeer.prompts.registry import load_format

CHUNK_FORMAT = load_format("corpus_chunk", "v1")


def source(*subsections: str, chapter: str = "2 luku Asumistuen määrä") -> ChunkSource:
    return ChunkSource(
        statute="Laki yleisestä asumistuesta (938/2014)",
        chapter=chapter,
        section="7 § Ruokakunta",
        subsections=subsections,
    )


def test_a_chunk_starts_with_the_act_chapter_and_section() -> None:
    (chunk,) = chunk_section(source("TEST eka momentti.", "TEST toka momentti."), CHUNK_FORMAT)

    assert chunk.ordinal == 0
    assert chunk.text == (
        "Laki yleisestä asumistuesta (938/2014)\n"
        "2 luku Asumistuen määrä\n"
        "7 § Ruokakunta\n"
        "\n"
        "TEST eka momentti.\n\nTEST toka momentti."
    )
    assert chunk.content_hash == hashlib.sha256(chunk.text.encode()).hexdigest()


def test_a_section_outside_chapters_has_no_chapter_line() -> None:
    (chunk,) = chunk_section(source("TEST momentti.", chapter=""), CHUNK_FORMAT)

    assert chunk.text.splitlines()[:3] == [
        "Laki yleisestä asumistuesta (938/2014)",
        "7 § Ruokakunta",
        "",
    ]


def test_a_section_over_the_budget_splits_at_subsections() -> None:
    header = len(chunk_section(source("x"), CHUNK_FORMAT)[0].text) - 1
    # Room for two 40-character subsections and their separator, not three.
    budget = header + 2 * 40 + 2
    parts = [f"TEST {n} ".ljust(40, "a") for n in range(5)]

    chunks = chunk_section(source(*parts), CHUNK_FORMAT, budget=budget)

    assert [chunk.ordinal for chunk in chunks] == [0, 1, 2]
    assert [chunk.text.split("\n\n", 1)[1] for chunk in chunks] == [
        f"{parts[0]}\n\n{parts[1]}",
        f"{parts[2]}\n\n{parts[3]}",
        parts[4],
    ]
    assert all(len(chunk.text) <= budget for chunk in chunks)
    assert all(chunk.text.startswith("Laki yleisestä asumistuesta") for chunk in chunks)


def test_a_subsection_over_the_budget_stays_whole() -> None:
    long = "TEST " + "a" * 200

    chunks = chunk_section(source("TEST lyhyt.", long, "TEST lyhyt."), CHUNK_FORMAT, budget=150)

    assert [chunk.text.split("\n\n", 1)[1] for chunk in chunks] == [
        "TEST lyhyt.",
        long,
        "TEST lyhyt.",
    ]


def test_source_of_a_wording_joins_labels_and_headings() -> None:
    history = recorded_history("434/2003", Language.FIN)
    wording = next(w for w in history.wordings if w.id.key == "1")

    built = source_of("434/2003", get_statute("434/2003").titles[Language.FIN], wording)

    assert built.statute == "Hallintolaki (434/2003)"
    assert built.chapter == f"{wording.chapter_label} {wording.chapter_heading}"
    assert built.section == f"{wording.label} {wording.heading}"
    assert built.subsections == wording.subsections


def test_embed_batches_are_distinct_hashes_in_order() -> None:
    hashes = ["c" * 64, "a" * 64, "b" * 64, "a" * 64, "d" * 64]

    assert embed_batches(hashes, size=2) == (("a" * 64, "b" * 64), ("c" * 64, "d" * 64))
    assert embed_batches([], size=2) == ()


def fixture_chunks(language: Language) -> tuple[int, int, int, int]:
    """(section versions, chunks, split section versions, longest chunk) over the fixtures."""
    wordings = chunks = split = longest = 0
    for statute_id, act_language in ACTS:
        if act_language is not language:
            continue
        title = get_statute(statute_id).titles[language]
        for wording in recorded_history(statute_id, language).wordings:
            made = chunk_section(source_of(statute_id, title, wording), CHUNK_FORMAT)
            wordings += 1
            chunks += len(made)
            split += len(made) > 1
            longest = max(longest, *(len(chunk.text) for chunk in made))
    return wordings, chunks, split, longest


# Pinned 2026-10-28 (task 5.9 Notes): a format or budget change that moves these needs the Notes
# updated, and a format change a new version.
FIXTURE_CHUNKS = {
    Language.FIN: (600, 600, 0, 4245),
    # 1412/1997 § 7a, 4,600 characters whole, splits in two.
    Language.SWE: (587, 588, 1, 3985),
}


@pytest.mark.parametrize("language", list(Language))
def test_chunks_over_every_fixture_wording(language: Language) -> None:
    wordings, chunks, split, longest = fixture_chunks(language)

    assert (wordings, chunks, split, longest) == FIXTURE_CHUNKS[language]
    assert longest <= CHUNK_BUDGET_CHARS


def test_seven_fixture_chunks_repeat_another_chunks_text() -> None:
    # A wording whose text another wording of the same section already has: embedded once.
    hashes: Counter[str] = Counter()
    for statute_id, language in ACTS:
        title = get_statute(statute_id).titles[language]
        for wording in recorded_history(statute_id, language).wordings:
            for chunk in chunk_section(source_of(statute_id, title, wording), CHUNK_FORMAT):
                hashes[chunk.content_hash] += 1

    assert (sum(hashes.values()), len(hashes)) == (1188, 1181)
