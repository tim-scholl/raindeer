"""The draft specs' required citations against the corpus (task 7.9, ADR-0025).

Apart from `raindeer.drafts.catalog`, which only reads and checks the files: this check needs the
database and the corpus tools, and the API starts before the corpus is ingested. The tests run it
on the Finlex fixtures (`tests/corpus/test_corpus_draft_citations.py`).
"""

from collections.abc import Iterable
from datetime import date

from raindeer.corpus.tools import get_section
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import SectionVersion
from raindeer.drafts.catalog import LETTER_LANGUAGES, DraftSpec


async def unresolved_citations(
    specs: Iterable[DraftSpec], corpus: CorpusRepository, as_of: date
) -> list[str]:
    """Every required citation that `get_section` doesn't serve on `as_of` in a letter's
    language, is repealed then, or doesn't contain its quote."""
    problems: list[str] = []
    for spec in specs:
        for citation in spec.required_citations:
            for locale in spec.languages:
                label = f"{spec.type}: {citation.statute} § {citation.section} ({locale})"
                found = await get_section(
                    corpus, citation.statute, citation.section, as_of, LETTER_LANGUAGES[locale]
                )
                if not isinstance(found, SectionVersion):
                    problems.append(f"{label}: {found}")
                elif found.repealed:
                    problems.append(f"{label}: repealed")
                elif _normalised(citation.quote[locale]) not in _normalised(
                    " ".join([found.heading or "", *found.subsections])
                ):
                    problems.append(f"{label}: the quote isn't in the wording")
    return problems


def _normalised(text: str) -> str:
    return " ".join(text.split())
