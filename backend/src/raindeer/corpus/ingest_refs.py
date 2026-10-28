"""Ingest stage: references between sections for the new section versions (task 5.8, ADR-0021).

Each new wording's text and its Finlex `<ref>`s go through the reference parser
(`corpus/references.py`); every target becomes a `section_refs` row. The stage returns rows;
`ingest_statute` writes them in its transaction. Rows carry their section version's timestamps:
both are made in the same run. `has_rows` tells the backfill (task 5.15) which stored section
versions already have references.
"""

from collections.abc import Collection
from uuid import UUID

from raindeer.commands.corpus.ingest_statute import IngestStatute, NewWording, StageRows
from raindeer.corpus.history import HistoricalWording, StatuteHistory
from raindeer.corpus.references import ParsedReferences, parse_references
from raindeer.corpus.statutes import STATUTES
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import RefKind, SectionRef
from raindeer.domain.ids import new_id


def key_order(history: StatuteHistory) -> tuple[str, ...]:
    """The statute's keys in document order (the history's order), for ranges."""
    return tuple(dict.fromkeys(wording.id.key for wording in history.wordings))


def wording_references(
    history: StatuteHistory, wording: HistoricalWording, order: tuple[str, ...]
) -> ParsedReferences:
    return parse_references(
        wording.subsections,
        language=history.language,
        statute_id=history.statute_id,
        section_key=wording.id.key,
        anchors=wording.refs,
        section_order=order,
    )


async def stage(command: IngestStatute, new: tuple[NewWording, ...]) -> StageRows:
    order = key_order(command.history)
    refs: list[SectionRef] = []
    for item in new:
        version = item.section_version
        for target in wording_references(command.history, item.wording, order).targets:
            refs.append(
                SectionRef(
                    id=new_id(),
                    created_at=version.created_at,
                    updated_at=version.created_at,
                    from_section_version_id=version.id,
                    target_statute_id=target.statute_id,
                    target_section_key=target.section_key,
                    target_subsection=target.subsection,
                    kind=(
                        RefKind.SAME_ACT
                        if target.statute_id == command.statute_id
                        else RefKind.OTHER_ACT
                    ),
                    in_corpus=target.statute_id in STATUTES,
                )
            )
    return StageRows(refs=tuple(refs))


async def has_rows(corpus: CorpusRepository, ids: Collection[UUID]) -> set[UUID]:
    """The section versions among `ids` with references. One that cites nothing has none, so
    each backfill parses it again and adds nothing. One with references keeps them: a changed
    parser needs a re-parse, not a backfill."""
    return await corpus.section_versions_with_refs(ids)
