"""The scenario specs' cited sections against the corpus (task 6.9, ADR-0029).

Apart from `raindeer.scenarios.catalog`, which only reads and checks the files: this check needs
the database and the corpus tools, and the API starts before the corpus is ingested. The tests run
it on the Finlex fixtures (`tests/corpus/test_corpus_scenario_citations.py`).
"""

from collections.abc import Iterable
from datetime import date

from raindeer.corpus.tools import get_section
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Language, SectionVersion
from raindeer.domain.scenarios import ScenarioSpec, Source


def _sources(spec: ScenarioSpec) -> list[tuple[str, Source]]:
    found = [(item.code, item.source) for item in spec.what_changes if item.source is not None]
    return found + [(o.code, o.source) for o in spec.on_confirm.obligations]


async def unresolved_sources(
    specs: Iterable[ScenarioSpec], corpus: CorpusRepository, as_of: date
) -> list[str]:
    """Every cited section that `get_section` doesn't serve on `as_of` in Finnish and Swedish, is
    repealed then, or doesn't contain its quote."""
    problems: list[str] = []
    for spec in specs:
        for code, source in _sources(spec):
            for language, quote in (
                (Language.FIN, source.quote.fi),
                (Language.SWE, source.quote.sv),
            ):
                label = f"{spec.type}: {code}: {source.statute} § {source.section} ({language})"
                found = await get_section(corpus, source.statute, source.section, as_of, language)
                if not isinstance(found, SectionVersion):
                    problems.append(f"{label}: {found}")
                elif found.repealed:
                    problems.append(f"{label}: repealed")
                elif " ".join(quote.split()) not in " ".join(
                    " ".join([found.heading or "", *found.subsections]).split()
                ):
                    problems.append(f"{label}: the quote isn't in the wording")
    return problems
