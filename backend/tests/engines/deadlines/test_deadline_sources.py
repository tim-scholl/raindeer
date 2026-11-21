"""The deadline table's sources carry plain-data anchors into the corpus (task 6.3, ADR-0018).
Whether each anchor resolves and contains its quote is checked on the database in
`tests/corpus/test_corpus_deadline_sources.py`; here the anchors are checked for themselves, and
against the recorded Finlex fixtures without a database."""

import gzip
import re
from functools import cache

import pytest

from raindeer.corpus.akn import parse_statute
from raindeer.corpus.history import StatuteHistory, build_history
from raindeer.domain.corpus import Language, section_key
from raindeer.engines.deadlines import sources
from raindeer.engines.deadlines.sources import CorpusAnchor, LegalSource
from raindeer.evals.corpus_fixtures import fixture_path, read_manifest

ALL_SOURCES = [s for s in vars(sources).values() if isinstance(s, LegalSource)]
FINLEX_SOURCES = [s for s in ALL_SOURCES if s.anchor is not None]
# Kela's page on returning study aid (ADR-0034, 5) is an authority's instruction: no anchor.
KELA_PAGES = [s for s in ALL_SOURCES if s.statute_id == "kela.fi"]
EU_SOURCES = [s for s in ALL_SOURCES if s.anchor is None and s not in KELA_PAGES]


def _words(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


@cache
def _history(statute_id: str) -> StatuteHistory:
    versions = read_manifest()["statutes"][statute_id][Language.FIN]["versions"]
    return build_history(
        parse_statute(
            gzip.decompress(fixture_path(statute_id, Language.FIN, entry["version"]).read_bytes())
        )
        for entry in versions
    )


def _id(source: LegalSource) -> str:
    return f"{source.statute_id} {source.section}"


def test_every_finlex_source_has_an_anchor_and_the_eu_ones_stay_text() -> None:
    assert len(FINLEX_SOURCES) == 13
    assert {s.statute_id for s in EU_SOURCES} == {"2016/679", "1182/71"}
    assert KELA_PAGES == [sources.KELA_STUDY_AID_RETURN]
    for source in ALL_SOURCES:
        assert ("finlex.fi" in source.url) == (source.anchor is not None), _id(source)


@pytest.mark.parametrize("source", FINLEX_SOURCES, ids=_id)
def test_an_anchor_names_the_section_its_source_cites(source: LegalSource) -> None:
    anchor = source.anchor
    assert anchor is not None
    assert anchor.statute_id == source.statute_id
    assert anchor.section_key == section_key(source.section)


@pytest.mark.parametrize("source", FINLEX_SOURCES, ids=_id)
def test_the_recorded_wording_on_the_check_date_contains_the_quote(source: LegalSource) -> None:
    anchor = source.anchor
    assert anchor is not None
    wording = _history(anchor.statute_id).in_force(anchor.section_key, source.checked_on)
    assert not isinstance(wording, str), f"no wording served on {source.checked_on}"
    chosen = (
        wording.subsections
        if anchor.subsection is None
        else wording.subsections[anchor.subsection - 1 : anchor.subsection]
    )
    assert _words(source.text) in _words(" ".join(chosen))


def test_a_subsection_counts_from_one() -> None:
    with pytest.raises(ValueError):
        CorpusAnchor(statute_id="1/2000", section_key="1", subsection=0)
