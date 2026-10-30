"""The corpus sync (task 5.7, ADR-0020): Finlex (or the recorded fixtures) into the corpus.

For one statute: list every version in both languages → fetch each → store its XML in the
snapshot store (before parsing) → parse → build each language's history → flag wordings that
Finnish and Swedish serve from different acts (rule B, which needs both languages, so a run
limited to one language still reads both) → `ingest_statute` per language written, with the
stages for references (`ingest_refs`, 5.8) and chunks (`ingest_chunks`, 5.9).

Every listed version is fetched on every run: the history needs all of them, and a version
Finlex republished under the same number shows up by its hash. `ingest_statute` skips versions
whose hash is stored, so a second run writes only its `corpus_events` rows. A listed version
Finlex doesn't serve stops the statute before anything is written.

With `backfill`, each language written is then backfilled (`backfill_stages`, task 5.15): stored
section versions without a stage's rows get them, from the same history.
"""

import gzip
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from raindeer.commands._framework.context import Actor, Clock
from raindeer.commands.corpus.backfill_stages import (
    BackfillOutcome,
    BackfillStage,
    backfill_stages,
)
from raindeer.commands.corpus.embed_chunks import EmbedOutcome
from raindeer.commands.corpus.ingest_statute import (
    FetchedVersion,
    IngestOutcome,
    IngestStatute,
    Stage,
    ingest_statute,
)
from raindeer.corpus import ingest_chunks, ingest_refs
from raindeer.corpus.akn import ParsedStatute, parse_statute
from raindeer.corpus.finlex import FinlexClient, FinlexNotFoundError, ListedVersion
from raindeer.corpus.history import (
    ConsistencyReport,
    CrossLanguageCheck,
    HistoricalWording,
    LanguageDifference,
    StatuteHistory,
    UnplacedWording,
    build_history,
    check_consistency,
    flag_across_languages,
)
from raindeer.corpus.ingest_chunks import history_chunk_texts
from raindeer.corpus.snapshots import CorpusSnapshotStore, InMemoryCorpusSnapshotStore
from raindeer.domain.corpus import Language, StatuteId, version_number_of
from raindeer.domain.ids import new_id

STAGES: tuple[Stage, ...] = (ingest_refs.stage, ingest_chunks.stage)
BACKFILL: tuple[BackfillStage, ...] = (
    BackfillStage("refs", ingest_refs.stage, ingest_refs.has_rows),
    BackfillStage("chunks", ingest_chunks.stage, ingest_chunks.has_rows),
)


class IncompleteSyncError(Exception):
    """A listed version couldn't be fetched, so the statute was not written."""


class VersionSource(Protocol):
    """Where the sync reads a statute's consolidated versions: Finlex or the fixtures."""

    async def list_versions(self, statute_id: StatuteId, language: Language) -> list[ListedVersion]:
        """Every version listed for the statute in one language, oldest first."""
        ...

    async def fetch(self, statute_id: StatuteId, language: Language, version: str) -> bytes:
        """One version's XML; FinlexNotFoundError when it can't be served."""
        ...

    def fetched_at(self, statute_id: StatuteId, language: Language) -> datetime:
        """When the versions were fetched, for `legal_versions.fetched_at`."""
        ...


class FinlexSource:
    """The live Finlex API; versions are fetched now."""

    def __init__(self, client: FinlexClient, clock: Clock) -> None:
        self._client = client
        self._clock = clock

    async def list_versions(self, statute_id: StatuteId, language: Language) -> list[ListedVersion]:
        return await self._client.list_versions(statute_id, language)

    async def fetch(self, statute_id: StatuteId, language: Language, version: str) -> bytes:
        return await self._client.fetch(statute_id, language, version)

    def fetched_at(self, statute_id: StatuteId, language: Language) -> datetime:
        return self._clock.now()


class FixtureSource:
    """The recorded fixtures (`evals/fixtures/corpus/finlex/`); fetched on the manifest's date,
    at midnight UTC."""

    def __init__(self) -> None:
        # Imported here: only `--fixtures` runs and tests read the recorded files.
        from raindeer.evals.corpus_fixtures import read_manifest

        self._manifest = read_manifest()

    def _recorded(self, statute_id: StatuteId, language: Language) -> dict[str, Any]:
        recorded: dict[str, Any] = self._manifest["statutes"][statute_id][language.value]
        return recorded

    async def list_versions(self, statute_id: StatuteId, language: Language) -> list[ListedVersion]:
        versions = self._recorded(statute_id, language)["versions"]
        return [ListedVersion(language, entry["version"], entry["status"]) for entry in versions]

    async def fetch(self, statute_id: StatuteId, language: Language, version: str) -> bytes:
        from raindeer.evals.corpus_fixtures import fixture_path

        return gzip.decompress(fixture_path(statute_id, language, version).read_bytes())

    def fetched_at(self, statute_id: StatuteId, language: Language) -> datetime:
        fetched_on = self._recorded(statute_id, language)["fetched_on"]
        return datetime.combine(date.fromisoformat(fetched_on), time(), tzinfo=UTC)


@dataclass(frozen=True)
class LanguageSync:
    """One language of one statute: what the history says and what the run wrote."""

    language: Language
    listed: int
    history: StatuteHistory
    consistency: ConsistencyReport
    # None when the run didn't write this language (`--language`).
    outcome: IngestOutcome | None
    # None when the run didn't backfill this language.
    backfilled: BackfillOutcome | None = None

    @property
    def flagged(self) -> tuple[HistoricalWording, ...]:
        return self.history.flagged()

    @property
    def unplaced(self) -> tuple[UnplacedWording, ...]:
        return self.history.unplaced


@dataclass(frozen=True)
class StatuteSync:
    statute_id: StatuteId
    languages: tuple[LanguageSync, ...]
    differences: tuple[LanguageDifference, ...]


@dataclass(frozen=True)
class _Read:
    versions: list[ParsedStatute]
    fetched: list[FetchedVersion]
    listed: int


async def _read(
    statute_id: StatuteId,
    language: Language,
    source: VersionSource,
    snapshots: CorpusSnapshotStore,
) -> _Read:
    """Fetch, store and parse every listed version of one language."""
    listed = await source.list_versions(statute_id, language)
    if not listed:
        raise IncompleteSyncError(f"{statute_id} {language}: no version listed; nothing written")
    fetched_at = source.fetched_at(statute_id, language)
    versions: list[ParsedStatute] = []
    fetched: list[FetchedVersion] = []
    for entry in listed:
        try:
            data = await source.fetch(statute_id, language, entry.version)
        except FinlexNotFoundError as error:
            # Without it the history is incomplete: its wordings would be superseded and the
            # validity around them rewritten. Nothing of the statute is written.
            raise IncompleteSyncError(
                f"{statute_id} {language}@{entry.version} is listed but not served; "
                "nothing of the statute was written"
            ) from error
        # Stored before parsing: the audit trail of what Finlex said, also when parsing fails.
        snapshot = await snapshots.put(statute_id, language, entry.version, data)
        parsed = parse_statute(data)
        # The enacted text is listed as "" and parsed as the statute's own number.
        listed_as = entry.version or version_number_of(statute_id)
        if (parsed.statute_id, parsed.language, parsed.version_number) != (
            statute_id,
            language,
            listed_as,
        ):
            raise ValueError(
                f"{statute_id} {language}@{entry.version} holds "
                f"{parsed.statute_id} {parsed.language}@{parsed.version_number}"
            )
        versions.append(parsed)
        fetched.append(
            FetchedVersion(
                version_number=parsed.version_number,
                date_consolidated=parsed.date_consolidated,
                source_hash=snapshot.sha256,
                snapshot_key=snapshot.key,
                fetched_at=fetched_at,
            )
        )
    return _Read(versions, fetched, len(listed))


async def _read_statute(
    statute_id: StatuteId, source: VersionSource, snapshots: CorpusSnapshotStore
) -> tuple[dict[Language, _Read], CrossLanguageCheck]:
    """Both languages read, their histories built and flagged across languages."""
    read = {language: await _read(statute_id, language, source, snapshots) for language in Language}
    checked = flag_across_languages(
        build_history(read[Language.FIN].versions), build_history(read[Language.SWE].versions)
    )
    return read, checked


async def statute_histories(
    statute_id: StatuteId, source: VersionSource
) -> dict[Language, StatuteHistory]:
    """Both languages' histories as a sync builds them, storing and writing nothing (the
    embedding recording, task 5.9)."""
    _, checked = await _read_statute(statute_id, source, InMemoryCorpusSnapshotStore())
    return {Language.FIN: checked.fin, Language.SWE: checked.swe}


async def chunk_texts(statute_ids: Sequence[StatuteId], source: VersionSource) -> dict[str, str]:
    """Every chunk text a fresh sync of these statutes stores, by content hash (the embedding
    recording, task 5.9)."""
    texts: dict[str, str] = {}
    for statute_id in statute_ids:
        for history in (await statute_histories(statute_id, source)).values():
            texts |= history_chunk_texts(statute_id, history)
    return texts


async def sync_statute(
    statute_id: StatuteId,
    *,
    languages: Sequence[Language],
    source: VersionSource,
    snapshots: CorpusSnapshotStore,
    session_factory: async_sessionmaker[AsyncSession],
    actor: Actor,
    clock: Clock | None = None,
    stages: Sequence[Stage] = STAGES,
    backfill: Sequence[BackfillStage] = (),
    correlation_id: UUID | None = None,
) -> StatuteSync:
    """Sync one statute; both languages are read, `languages` are written and, with `backfill`,
    backfilled after their ingest."""
    read, checked = await _read_statute(statute_id, source, snapshots)
    histories = {Language.FIN: checked.fin, Language.SWE: checked.swe}
    correlation_id = correlation_id or new_id()
    results: list[LanguageSync] = []
    for language in Language:
        outcome = backfilled = None
        if language in languages:
            command = IngestStatute(
                statute_id=statute_id,
                language=language,
                versions=tuple(read[language].fetched),
                history=histories[language],
            )
            outcome = await ingest_statute(
                session_factory,
                command,
                actor=actor,
                stages=stages,
                clock=clock,
                correlation_id=correlation_id,
            )
            if backfill:
                backfilled = await backfill_stages(
                    session_factory,
                    command,
                    actor=actor,
                    stages=backfill,
                    clock=clock,
                    correlation_id=correlation_id,
                )
        results.append(
            LanguageSync(
                language=language,
                listed=read[language].listed,
                history=histories[language],
                consistency=check_consistency(read[language].versions),
                outcome=outcome,
                backfilled=backfilled,
            )
        )
    return StatuteSync(
        statute_id=statute_id, languages=tuple(results), differences=checked.differences
    )


# --- The run report ------------------------------------------------------------------------------


def _period(valid_from: date, valid_to: date | None) -> str:
    return f"{valid_from} to {valid_to}" if valid_to else f"from {valid_from}"


def _wording(wording: HistoricalWording) -> str:
    marks = [
        mark
        for mark, on in (
            ("temporary", wording.temporary),
            ("repealed", wording.repealed),
            ("superseded", wording.superseded_by is not None),
        )
        if on
    ]
    suffix = f" ({', '.join(marks)})" if marks else ""
    return (
        f"§ {wording.id.key} {wording.id.original_version} "
        f"{_period(wording.valid_from, wording.valid_to)}{suffix}"
    )


def _statute_lines(synced: StatuteSync) -> list[str]:
    lines = [f"## {synced.statute_id}", ""]
    for result in synced.languages:
        lines.append(f"### {synced.statute_id} {result.language}")
        lines.append("")
        if result.outcome is None:
            lines.append("- Not written in this run (read for the Finnish-Swedish check).")
        else:
            outcome = result.outcome
            for change in outcome.changed:
                before, after = change.before, change.after
                lines.append(
                    f"- Changed: § {change.id.key} {change.id.original_version} "
                    f"{_period(before.valid_from, before.valid_to)} → "
                    f"{_period(after.valid_from, after.valid_to)}, uncertain "
                    f"{before.validity_uncertain} → {after.validity_uncertain}, temporary "
                    f"{before.temporary} → {after.temporary}, superseded "
                    f"{before.superseded} → {after.superseded}"
                    + (
                        f", chapter heading {before.chapter_heading!r} → {after.chapter_heading!r}"
                        if before.chapter_heading != after.chapter_heading
                        else ""
                    )
                )
            for change in outcome.superseded:
                lines.append(
                    f"- Superseded: § {change.id.key} {change.id.original_version} "
                    f"{_period(change.before.valid_from, change.before.valid_to)}"
                )
        lines.extend(f"- Flagged: {_wording(wording)}" for wording in result.flagged)
        lines.extend(
            f"- Unplaced ({unplaced.reason}): § {unplaced.id.key} {unplaced.id.original_version}"
            for unplaced in result.unplaced
        )
        lines.extend(
            f"- Disagreement ({d.kind}): @{d.version_number} § {d.key} on {d.checked_on}"
            for d in result.consistency.disagreements
        )
        lines.append("")
    for difference in synced.differences:
        lines.append(
            f"- Finnish and Swedish differ from {difference.day}: § {difference.key}, "
            f"fin {difference.fin.original_version} (newest act {difference.fin_act}), "
            f"swe {difference.swe.original_version} (newest act {difference.swe_act})"
        )
    if synced.differences:
        lines.append("")
    return lines


COUNT_COLUMNS = (
    ("versions_new", "New versions"),
    ("section_versions_new", "New wordings"),
    ("section_versions_changed", "Changed"),
    ("section_versions_superseded", "Newly superseded"),
    ("sources_new", "New sources"),
    ("chunks_new", "New chunks"),
)


BACKFILL_COLUMNS = (
    ("section_versions_stored", "Stored wordings"),
    ("section_versions_not_in_history", "Not in history"),
    ("refs_section_versions", "Wordings without refs"),
    ("refs_new", "New refs"),
    ("chunks_section_versions", "Wordings without chunks"),
    ("chunks_new", "New chunks"),
)


def _backfill_lines(synced: Sequence[StatuteSync]) -> list[str]:
    rows = [
        (statute.statute_id, result.language, result.backfilled.counts)
        for statute in synced
        for result in statute.languages
        if result.backfilled is not None
    ]
    if not rows:
        return []
    header = ["Statute", "Language", *(title for _, title in BACKFILL_COLUMNS)]
    lines = [
        "Backfill: stored wordings without a stage's rows got them (task 5.15).",
        "",
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
    ]
    for statute_id, language, counts in rows:
        cells = [statute_id, language.value]
        cells += [str(counts[key]) if key in counts else "-" for key, _ in BACKFILL_COLUMNS]
        lines.append("| " + " | ".join(cells) + " |")
    return [*lines, ""]


def _embedding_line(embedding: EmbedOutcome | None) -> str:
    if embedding is None:
        return "Embeddings: not run."
    counts = embedding.counts
    line = (
        f"Embeddings: {counts['chunks_pending']} chunks waited for a vector; "
        f"{counts['chunks_embedded']} embedded in {counts['embed_requests']} request(s), "
        f"{counts['chunks_copied']} copied, {counts['chunks_left']} left without a vector"
    )
    if embedding.unavailable is not None:
        line += f" (model unavailable: {embedding.unavailable})"
        if embedding.reembed:
            line += "; rerun with --reembed to finish the new vectors"
    return line + "."


def render_report(
    synced: Sequence[StatuteSync],
    *,
    source: str,
    run_at: datetime,
    embedding: EmbedOutcome | None = None,
) -> str:
    """The run report in Markdown: counts per statute and language, the backfill when one ran, the
    embedding run, then each statute's changed, superseded, flagged and unplaced wordings,
    disagreements and language differences."""
    header = ["Statute", "Language", "Listed", *(title for _, title in COUNT_COLUMNS)]
    header += ["Superseded", "Flagged", "Unplaced", "Disagreements"]
    lines = [
        "# Corpus sync",
        "",
        f"Run {run_at.isoformat(timespec='seconds')} from {source}. The counts up to new sources "
        "are this run's writes; superseded, flagged, unplaced and disagreements are the full "
        "state of each history.",
        "",
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
    ]
    for statute in synced:
        for result in statute.languages:
            counts = result.outcome.counts if result.outcome else {}
            cells = [
                statute.statute_id,
                result.language.value,
                str(result.listed),
                *(str(counts[key]) if counts else "-" for key, _ in COUNT_COLUMNS),
                str(sum(w.superseded_by is not None for w in result.history.wordings)),
                str(len(result.flagged)),
                str(len(result.unplaced)),
                str(len(result.consistency.disagreements)),
            ]
            lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    lines.extend(_backfill_lines(synced))
    lines.extend([_embedding_line(embedding), ""])
    for statute in synced:
        lines.extend(_statute_lines(statute))
    return "\n".join(lines).rstrip() + "\n"
