"""Corpus domain: statute ids, section keys, validity and the invariants of the corpus models
(task 5.1, ADR-0020, ADR-0021)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from raindeer.domain.actors import ActorKind
from raindeer.domain.corpus import (
    EMBEDDING_DIMENSIONS,
    ORIGINAL_VERSION,
    Chunk,
    CorpusEvent,
    Language,
    LegalVersion,
    Parameter,
    ParameterNotReviewedError,
    SectionRef,
    SectionVersion,
    chapter_number,
    parse_statute_id,
    section_key,
    statute_of_version,
    statute_year_number,
    version_number_of,
)
from raindeer.domain.ids import new_id

NOW = datetime(2026, 10, 26, 9, 0, tzinfo=UTC)
HASH = "a" * 64
THIN = "\u2009"
NO_BREAK = "\u00a0"
NARROW_NO_BREAK = "\u202f"


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("8 a §", "8a"),
        ("49 c §", "49c"),
        ("38 §", "38"),
        (f"1{THIN}§", "1"),
        (f"12 e{THIN}§", "12e"),
        (f"8{NO_BREAK}a{NARROW_NO_BREAK}§", "8a"),
        ("8 A §", "8a"),
        ("  7  §  ", "7"),
        ("12", "12"),
        ("53 aa §", "53aa"),
    ],
)
def test_section_key_normalises_labels(label: str, expected: str) -> None:
    assert section_key(label) == expected


@pytest.mark.parametrize(
    ("label", "chapter", "expected"),
    [
        ("12 §", "3 luku", "3:12"),
        ("8 a §", "3 a luku", "3a:8a"),
        (f"2{THIN}§", "10 kap.", "10:2"),
        ("1 §", "2", "2:1"),
    ],
)
def test_section_key_with_a_chapter(label: str, chapter: str, expected: str) -> None:
    # Only acts that restart numbering per chapter key by chapter (ADR-0020).
    assert section_key(label, chapter=chapter) == expected


@pytest.mark.parametrize(
    "label", ["", "§", " § ", "a §", "a8 §", "8-9 §", "8 § 2", "8.1 §", "1)", "2 3 §", "8 abc §"]
)
def test_section_key_refuses_what_is_not_a_section_number(label: str) -> None:
    with pytest.raises(ValueError, match="section"):
        section_key(label)


@pytest.mark.parametrize(
    ("label", "expected"),
    [("3 luku", "3"), ("3 a luku", "3a"), ("10 kap.", "10"), ("4", "4"), (f"2{THIN}LUKU", "2")],
)
def test_chapter_number(label: str, expected: str) -> None:
    assert chapter_number(label) == expected


@pytest.mark.parametrize("label", ["", "luku", "3 osa", "III luku", "1 2 luku"])
def test_chapter_number_refuses_other_labels(label: str) -> None:
    with pytest.raises(ValueError, match="chapter"):
        chapter_number(label)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("938/2014", "938/2014"),
        (" 938 / 2014 ", "938/2014"),
        (f"938{THIN}/{NO_BREAK}2014", "938/2014"),
        ("0938/2014", "938/2014"),
        ("150/1930", "150/1930"),
    ],
)
def test_parse_statute_id(text: str, expected: str) -> None:
    assert parse_statute_id(text) == expected


@pytest.mark.parametrize(
    "text", ["", "938", "938-2014", "938/14", "0/2014", "2014/938x", "a/2014", "93 8/2014"]
)
def test_parse_statute_id_refuses_malformed_ids(text: str) -> None:
    with pytest.raises(ValueError, match="statute"):
        parse_statute_id(text)


def test_statute_year_and_number() -> None:
    assert statute_year_number("938/2014") == (2014, 938)


@pytest.mark.parametrize(
    ("statute", "version"),
    [("836/2024", "20240836"), ("48/2026", "20260048"), ("1555/2009", "20091555")],
)
def test_version_numbers_name_the_amending_act(statute: str, version: str) -> None:
    # fin@20240836 is the consolidation after 836/2024 (ADR-0020).
    assert version_number_of(statute) == version
    assert statute_of_version(version) == statute


@pytest.mark.parametrize("version", ["2024836", "2024083a", "20240000", "original"])
def test_statute_of_version_refuses_malformed_versions(version: str) -> None:
    with pytest.raises(ValueError, match="version"):
        statute_of_version(version)


def test_languages_are_finlex_codes() -> None:
    assert [language.value for language in Language] == ["fin", "swe"]


def section_version(**changes: object) -> SectionVersion:
    values: dict[str, object] = {
        "id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "section_id": new_id(),
        "language": Language.FIN,
        "original_version": "20240836",
        "heading": "Asumismenot",
        "chapter_heading": "Asumistuen määrä",
        "subsections": ("TEST ensimmäinen momentti.", "TEST toinen momentti."),
        "content_hash": HASH,
        "valid_from": date(2025, 1, 1),
        "valid_to": None,
    }
    return SectionVersion.model_validate(values | changes)


def test_validity_is_half_open() -> None:
    # valid_to is the next wording's valid_from, so it is not a day of this wording (ADR-0020).
    version = section_version(valid_to=date(2027, 1, 1))

    assert not version.in_force_on(date(2024, 12, 31))
    assert version.in_force_on(date(2025, 1, 1))
    assert version.in_force_on(date(2026, 12, 31))
    assert not version.in_force_on(date(2027, 1, 1))


def test_open_ended_validity_runs_on() -> None:
    assert section_version().in_force_on(date(2100, 1, 1))


@pytest.mark.parametrize("valid_to", [date(2025, 1, 1), date(2024, 12, 31)])
def test_valid_from_must_be_before_valid_to(valid_to: date) -> None:
    with pytest.raises(ValidationError, match="valid_from"):
        section_version(valid_to=valid_to)


def test_a_superseded_section_version_is_never_in_force() -> None:
    # A Finlex text correction replaces the row; the old one stays for citations (ADR-0020).
    assert not section_version(superseded_at=NOW).in_force_on(date(2026, 1, 1))


def test_original_version_is_the_amending_act_or_original() -> None:
    assert section_version(original_version=ORIGINAL_VERSION).original_version == "original"
    with pytest.raises(ValidationError):
        section_version(original_version="@20240836")


def test_content_hash_is_sha256_hex() -> None:
    with pytest.raises(ValidationError):
        section_version(content_hash="A" * 64)
    with pytest.raises(ValidationError):
        section_version(content_hash="a" * 63)


def test_a_repealed_section_version_may_have_no_text() -> None:
    assert section_version(subsections=(), repealed=True).repealed


def test_a_section_version_needs_text_unless_repealed() -> None:
    with pytest.raises(ValidationError, match="subsections"):
        section_version(subsections=())


def test_section_versions_are_immutable() -> None:
    with pytest.raises(ValidationError):
        section_version().subsections = ("changed",)  # type: ignore[misc]


def test_legal_version_number() -> None:
    values: dict[str, object] = {
        "id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "document_id": new_id(),
        "language": Language.SWE,
        "version_number": "20260632",
        "date_consolidated": date(2026, 6, 26),
        "source_hash": HASH,
        "snapshot_key": f"finlex/2014/938/swe@20260632/{HASH}.xml",
        "fetched_at": NOW,
    }
    assert LegalVersion.model_validate(values).version_number == "20260632"
    with pytest.raises(ValidationError):
        LegalVersion.model_validate(values | {"version_number": "latest"})


def parameter(**changes: object) -> Parameter:
    values: dict[str, object] = {
        "id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "name": "housing_allowance.cost_share",
        "value": Decimal("0.70"),
        "unit": "ratio",
        "valid_from": date(2015, 1, 1),
        "valid_to": None,
        "source_section_version_id": new_id(),
        "source_quote": "TEST 70 prosenttia",
        "reviewed_by": None,
        "reviewed_on": None,
        "notes": None,
    }
    return Parameter.model_validate(values | changes)


def test_a_parameter_without_a_reviewer_cant_be_served() -> None:
    unreviewed = parameter()

    assert not unreviewed.reviewed
    with pytest.raises(ParameterNotReviewedError):
        unreviewed.served()


def test_a_reviewed_parameter_is_served() -> None:
    reviewed = parameter(reviewed_by="owner", reviewed_on=date(2026, 10, 30))

    served = reviewed.served()

    assert served.value == Decimal("0.70")
    assert served.reviewed_by == "owner"
    assert served.reviewed_on == date(2026, 10, 30)
    assert served.source_section_version_id == reviewed.source_section_version_id


@pytest.mark.parametrize("changes", [{"reviewed_by": "owner"}, {"reviewed_on": date(2026, 10, 30)}])
def test_reviewer_and_review_date_go_together(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError, match="reviewed"):
        parameter(**changes)


def test_parameter_validity_and_quote() -> None:
    with pytest.raises(ValidationError, match="valid_from"):
        parameter(valid_to=date(2015, 1, 1))
    with pytest.raises(ValidationError):
        parameter(source_quote="")


def chunk(**changes: object) -> Chunk:
    values: dict[str, object] = {
        "id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "section_version_id": new_id(),
        "ordinal": 0,
        "language": Language.FIN,
        "text": "Laki yleisestä asumistuesta\nTEST teksti",
        "content_hash": HASH,
        "chunk_format": "corpus_chunk/v1",
        "embedding": None,
        "embed_model": None,
    }
    return Chunk.model_validate(values | changes)


def test_a_chunk_without_a_vector() -> None:
    assert chunk().embedding is None


def test_a_chunk_vector_has_the_model_dimension_and_its_model() -> None:
    vector = tuple(0.0 for _ in range(EMBEDDING_DIMENSIONS))

    assert chunk(embedding=vector, embed_model="test-embed-model").embedding == vector
    with pytest.raises(ValidationError, match="1024"):
        chunk(embedding=vector[:-1], embed_model="test-embed-model")
    with pytest.raises(ValidationError, match="embed_model"):
        chunk(embedding=vector)
    with pytest.raises(ValidationError, match="embed_model"):
        chunk(embed_model="test-embed-model")


def test_a_chunk_ordinal_is_not_negative() -> None:
    with pytest.raises(ValidationError):
        chunk(ordinal=-1)


def test_a_section_ref_names_a_section_only_with_a_key() -> None:
    values: dict[str, object] = {
        "id": new_id(),
        "created_at": NOW,
        "updated_at": NOW,
        "from_section_version_id": new_id(),
        "target_statute_id": "434/2003",
        "target_section_key": None,
        "target_subsection": None,
        "kind": "other_act",
        "in_corpus": True,
    }
    assert SectionRef.model_validate(values).target_section_key is None
    with pytest.raises(ValidationError, match="subsection"):
        SectionRef.model_validate(values | {"target_subsection": 2})
    assert (
        SectionRef.model_validate(
            values | {"target_section_key": "50", "target_subsection": 2}
        ).target_subsection
        == 2
    )


def test_corpus_event_counts_are_not_negative() -> None:
    values: dict[str, object] = {
        "id": new_id(),
        "command": "ingest_statute",
        "actor_kind": ActorKind.SYSTEM,
        "actor_id": "corpus-sync",
        "input_hash": HASH,
        "result": {"section_versions_added": 3, "versions_skipped": 0},
        "correlation_id": new_id(),
        "created_at": NOW,
    }
    assert CorpusEvent.model_validate(values).result["section_versions_added"] == 3
    with pytest.raises(ValidationError):
        CorpusEvent.model_validate(values | {"result": {"section_versions_added": -1}})
