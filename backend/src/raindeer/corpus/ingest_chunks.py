"""Ingest stage: chunks and their embeddings for the new section versions (task 5.9, ADR-0021).

The stage returns rows; `ingest_statute` writes them in its transaction. Until 5.9 adds the
chunker (`corpus/chunking.py`) and the embedding call, it returns none.
"""

from raindeer.commands.corpus.ingest_statute import IngestStatute, NewWording, StageRows


async def stage(command: IngestStatute, new: tuple[NewWording, ...]) -> StageRows:
    return StageRows()
