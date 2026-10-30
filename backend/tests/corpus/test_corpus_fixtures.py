"""The recorded Finlex fixtures match their manifest (task 5.2): every act and language, each file's
XML with its recorded SHA-256, no file the manifest doesn't name. Re-record with
`just corpus-fixtures`."""

import gzip
import hashlib

import pytest

from raindeer.corpus.statutes import STATUTES
from raindeer.domain.corpus import Language
from raindeer.evals.corpus_fixtures import FIXTURES_DIR, fixture_path, read_manifest

MANIFEST = read_manifest()
RECORDED = [
    (statute_id, Language(language), entry["version"], entry["sha256"])
    for statute_id, languages in MANIFEST["statutes"].items()
    for language, recorded in languages.items()
    for entry in recorded["versions"]
]


def test_every_act_is_recorded_in_both_languages() -> None:
    assert set(MANIFEST["statutes"]) == set(STATUTES)
    for statute_id, languages in MANIFEST["statutes"].items():
        assert set(languages) == {language.value for language in Language}, statute_id
        for language, recorded in languages.items():
            assert recorded["versions"], f"{statute_id} {language} has no version"


@pytest.mark.parametrize(
    ("statute_id", "language", "version", "sha256"),
    RECORDED,
    ids=[f"{s}-{lang}@{v}" for s, lang, v, _ in RECORDED],
)
def test_each_fixture_holds_the_recorded_xml(
    statute_id: str, language: Language, version: str, sha256: str
) -> None:
    compressed = fixture_path(statute_id, language, version).read_bytes()
    xml = gzip.decompress(compressed)

    assert hashlib.sha256(xml).hexdigest() == sha256
    # Finlex sends no XML declaration; the document element comes first.
    assert xml.startswith(b"<akomaNtoso ")
    # No timestamp in the gzip header (bytes 4-7), so re-recording the same XML changes nothing.
    assert compressed[4:8] == b"\x00\x00\x00\x00"


def test_no_fixture_file_is_missing_from_the_manifest() -> None:
    expected = {fixture_path(s, lang, v) for s, lang, v, _ in RECORDED}
    assert set(FIXTURES_DIR.rglob("*.xml.gz")) == expected
