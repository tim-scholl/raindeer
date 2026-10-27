"""Ingest stage: references between sections for the new section versions (task 5.8, ADR-0021).

The stage returns rows; `ingest_statute` writes them in its transaction. Until 5.8 adds the
reference parser (`corpus/references.py`), it returns none.
"""

from raindeer.commands.corpus.ingest_statute import IngestStatute, NewWording, StageRows


async def stage(command: IngestStatute, new: tuple[NewWording, ...]) -> StageRows:
    return StageRows()
