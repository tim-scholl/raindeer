"""`seed_parameters`: the rules' scalar parameters from `corpus/parameters.yaml` into
`parameters`, in one transaction (task 6.1; ADR-0021 and its amendment 2026-11-10, ADR-0028).

Every entry quotes its source, and the seed checks the quote there:
- a corpus source (statute and section) is resolved in Finnish as of the entry's `valid_from`;
  the quote must be in that section version's text;
- an external source names a committed snapshot under `evals/fixtures/reference/`; the quote
  must be in it, and for an entry with `under` (a max-cost group) in that group's "N henkilö(ä),
  asumismenoiksi …" lines right under the heading.
Whitespace is collapsed on both sides. The value must be one of the numbers in the quote, read in
Finnish formats (a space between thousands, a decimal comma). A period overlapping a stored
period of the same name is refused. Any problem refuses the whole seed, every problem listed,
and nothing is written.

Rows are upserted by name and `valid_from`: a new one is added, a changed one updated, an equal
one left alone. A reviewed row keeps its value, unit, source and quote (a newer source is a new
period); its notes, review and `valid_to` may change. A run that adds or updates rows writes one
`corpus_events` row; a run that changes nothing writes nothing. Entries the owner reviewed carry
`reviewed_by` and `reviewed_on` and are served by `get_parameter`; others are stored but not
served.
"""

import gzip
import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Final, Literal, Self
from uuid import UUID

import yaml
from pydantic import Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from raindeer.commands._framework.context import Actor, Clock, SystemClock
from raindeer.commands.corpus.ingest_statute import CorpusActorError
from raindeer.corpus.akn import parse_statute
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import (
    CorpusEvent,
    CorpusParameterSource,
    ExternalParameterSource,
    Language,
    NonEmptyText,
    Parameter,
    ParameterName,
    ParameterSourceKind,
    ParameterUnit,
    SectionKey,
    Sha256Hex,
    StatuteId,
)
from raindeer.domain.ids import new_id

COMMAND = "seed_parameters"
PARAMETERS_FILE: Final = Path(__file__).resolve().parents[2] / "corpus" / "parameters.yaml"
REFERENCE_DIR: Final = Path(__file__).resolve().parents[5] / "evals" / "fixtures" / "reference"

# A max-cost group's lines under its heading on Kela's page: "1 henkilö, asumismenoiksi …",
# "yli 4 henkilöä, …". The group ends at the first other line.
_GROUP_LINE = re.compile(r"^(yli )?\d+ henkilö(ä)?, asumismenoiksi hyväksytään enintään ")
# `1 188` (a plain, no-break or narrow space between thousands), `21,5`; never inside a number.
# So `3 100` always reads as 3100, never as 3 and 100: a quote can't hide a value that way.
_NUMBER = re.compile(r"(?<![\d,])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:,(\d+))?(?!\d)")
_CENT = Decimal("0.01")


class ParameterSeedError(ValueError):
    """The seed was refused; `problems` lists every reason, one per line of the message."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("parameter seed refused:\n" + "\n".join(self.problems))


class CorpusSourceEntry(DomainModel):
    kind: Literal[ParameterSourceKind.CORPUS]
    statute: StatuteId
    section: SectionKey


class ExternalSourceEntry(ExternalParameterSource):
    kind: Literal[ParameterSourceKind.EXTERNAL]
    # A heading line of the snapshot the quote must sit under (a max-cost group).
    under: NonEmptyText | None = None


class ParameterEntry(DomainModel):
    """One period of one parameter, as `parameters.yaml` writes it."""

    name: ParameterName
    value: Decimal
    unit: ParameterUnit
    valid_from: date
    valid_to: date | None = None
    source: Annotated[CorpusSourceEntry | ExternalSourceEntry, Field(discriminator="kind")]
    quote: NonEmptyText
    reviewed_by: NonEmptyText | None = None
    reviewed_on: date | None = None
    notes: NonEmptyText | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.valid_to is not None and not self.valid_from < self.valid_to:
            raise ValueError(f"{self.name}: valid_from must be before valid_to")
        if (self.reviewed_by is None) != (self.reviewed_on is None):
            raise ValueError(f"{self.name}: reviewed_by and reviewed_on are set together")
        if self.unit is ParameterUnit.EUR and self.value != self.value.quantize(_CENT):
            raise ValueError(f"{self.name}: a euro amount has at most cents")
        return self

    def overlaps(self, valid_from: date, valid_to: date | None) -> bool:
        return (valid_to is None or self.valid_from < valid_to) and (
            self.valid_to is None or valid_from < self.valid_to
        )


class ParameterSeed(DomainModel):
    parameters: tuple[ParameterEntry, ...]

    @model_validator(mode="after")
    def _periods_apart(self) -> Self:
        by_name: dict[str, list[ParameterEntry]] = defaultdict(list)
        for entry in self.parameters:
            by_name[entry.name].append(entry)
        for name, entries in by_name.items():
            ordered = sorted(entries, key=lambda e: e.valid_from)
            for earlier, later in pairwise(ordered):
                if later.overlaps(earlier.valid_from, earlier.valid_to):
                    raise ValueError(
                        f"{name}: the periods from {earlier.valid_from} and {later.valid_from}"
                        " overlap"
                    )
        return self


class SeedOutcome(DomainModel):
    # None when the run changed nothing and so wrote no event.
    event_id: UUID | None
    counts: Mapping[str, int]


def load_seed(path: Path = PARAMETERS_FILE) -> ParameterSeed:
    return ParameterSeed.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _collapse(text: str) -> str:
    return " ".join(text.split())


def numbers_in(quote: str) -> frozenset[Decimal]:
    """Every number written in `quote`, in Finnish formats; `5 %` reads as 5."""
    found = set()
    for match in _NUMBER.finditer(quote):
        whole = re.sub(r"\D", "", match[1])
        found.add(Decimal(f"{whole}.{match[2]}" if match[2] else whole))
    return frozenset(found)


def read_snapshot(reference_dir: Path, path: str) -> tuple[str, ...]:
    """A snapshot's lines: a text excerpt without its `#` header and blank lines, or a Finlex
    act's subsections as `corpus.akn` renders them.

    Raises FileNotFoundError if there is no such file under `reference_dir`."""
    file = (reference_dir / path).resolve()
    if not file.is_relative_to(reference_dir.resolve()) or not file.is_file():
        raise FileNotFoundError(path)
    if path.endswith(".xml.gz"):
        statute = parse_statute(gzip.decompress(file.read_bytes()))
        return tuple(line for section in statute.sections for line in section.subsections)
    lines = file.read_text(encoding="utf-8").splitlines()
    return tuple(line for line in lines if line.strip() and not line.startswith("#"))


def _value_problem(entry: ParameterEntry) -> list[str]:
    if entry.value in numbers_in(entry.quote):
        return []
    return [f"{entry.name}: the value {entry.value} isn't in its quote"]


def _under(lines: Sequence[str], heading: str) -> str | None:
    """The text of the group lines right under `heading`, a line of its own; None unless exactly
    one line is the heading. Independent of the headings the seed names."""
    starts = [i for i, line in enumerate(lines) if line == heading]
    if len(starts) != 1:
        return None
    body = []
    for line in lines[starts[0] + 1 :]:
        if not _GROUP_LINE.match(line):
            break
        body.append(line)
    return " ".join(body)


def _external_source_problems(
    entry: ParameterEntry, source: ExternalSourceEntry, lines: Sequence[str]
) -> list[str]:
    where = source.snapshot
    text = " ".join(lines)
    if source.under is not None:
        heading = _collapse(source.under)
        under = _under(lines, heading)
        if under is None:
            count = sum(line == heading for line in lines)
            return [
                f"{entry.name}: the heading {source.under!r} is on {count} lines of {where},"
                " not one"
            ]
        text, where = under, f"{where} under {source.under!r}"
    if _collapse(entry.quote) not in text:
        return [f"{entry.name}: the quote isn't in {where}"]
    return []


def _external(seed: ParameterSeed, reference_dir: Path) -> list[tuple[int, str]]:
    """Problems of the external entries, by entry index."""
    snapshots: dict[str, tuple[str, ...] | None] = {}
    problems: list[tuple[int, str]] = []
    for index, entry in enumerate(seed.parameters):
        source = entry.source
        if not isinstance(source, ExternalSourceEntry):
            continue
        if source.snapshot not in snapshots:
            try:
                lines = read_snapshot(reference_dir, source.snapshot)
                snapshots[source.snapshot] = tuple(_collapse(line) for line in lines)
            except FileNotFoundError:
                snapshots[source.snapshot] = None
        lines_of = snapshots[source.snapshot]
        found = (
            [f"{entry.name}: no snapshot {source.snapshot}"]
            if lines_of is None
            else _external_source_problems(entry, source, lines_of)
        )
        problems.extend((index, problem) for problem in [*found, *_value_problem(entry)])
    return problems


def external_problems(seed: ParameterSeed, reference_dir: Path) -> list[str]:
    """Why the seed's external entries would be refused, in entry order; empty if they pass."""
    return [problem for _, problem in _external(seed, reference_dir)]


async def _corpus(
    corpus: CorpusRepository, seed: ParameterSeed
) -> tuple[list[tuple[int, str]], dict[int, UUID]]:
    """Problems of the corpus entries by entry index, and the section version each cites."""
    problems: list[tuple[int, str]] = []
    resolved: dict[int, UUID] = {}
    for index, entry in enumerate(seed.parameters):
        source = entry.source
        if not isinstance(source, CorpusSourceEntry):
            continue
        cited = f"{source.statute} § {source.section}"
        version = await corpus.section_version_in_force(
            source.statute, source.section, Language.FIN, entry.valid_from
        )
        found: list[str] = []
        if version is None or version.repealed:
            found.append(
                f"{entry.name}: {cited} has no Finnish wording in force on {entry.valid_from}"
            )
        elif _collapse(entry.quote) not in _collapse("\n".join(version.subsections)):
            found.append(f"{entry.name}: the quote isn't in {cited} in force on {entry.valid_from}")
        else:
            resolved[index] = version.id
        problems.extend((index, problem) for problem in [*found, *_value_problem(entry)])
    return problems, resolved


def _overlaps(seed: ParameterSeed, stored: Sequence[Parameter]) -> list[tuple[int, str]]:
    """Entries overlapping a stored period of their name that the seed doesn't replace (one
    with the same name and `valid_from`; the seed's own periods are apart)."""
    replaced = {(entry.name, entry.valid_from) for entry in seed.parameters}
    kept = [row for row in stored if (row.name, row.valid_from) not in replaced]
    problems = []
    for index, entry in enumerate(seed.parameters):
        for row in kept:
            if row.name == entry.name and entry.overlaps(row.valid_from, row.valid_to):
                problems.append(
                    (
                        index,
                        f"{entry.name}: the period from {entry.valid_from} overlaps the stored"
                        f" period from {row.valid_from}",
                    )
                )
    return problems


def _source(
    entry: ParameterEntry, section_version_id: UUID | None
) -> CorpusParameterSource | ExternalParameterSource:
    if isinstance(entry.source, ExternalSourceEntry):
        return ExternalParameterSource.model_validate(entry.source.model_dump(exclude={"under"}))
    if section_version_id is None:
        raise RuntimeError(f"{entry.name}: corpus source not resolved")
    return CorpusParameterSource(section_version_id=section_version_id)


# What a reviewed period never changes (ADR-0021 amendment 2026-11-10: a newer source is a new
# snapshot and a new period); its notes, review and `valid_to` (a following period) may.
_FROZEN_WHEN_REVIEWED = ("value", "unit", "source", "source_quote")


def _frozen_changes(index: int, stored: Parameter, wanted: Parameter) -> list[tuple[int, str]]:
    if not stored.reviewed:
        return []
    changed = [f for f in _FROZEN_WHEN_REVIEWED if getattr(stored, f) != getattr(wanted, f)]
    if not changed:
        return []
    return [
        (
            index,
            f"{wanted.name}: the reviewed period from {wanted.valid_from} is stored with another"
            f" {', '.join(changed)}; a newer source is a new period",
        )
    ]


def _content(parameter: Parameter) -> dict[str, Any]:
    return parameter.model_dump(exclude={"id", "created_at", "updated_at"})


def _input_hash(seed: ParameterSeed, reference_dir: Path) -> Sha256Hex:
    """The entries and the bytes of every snapshot they quote."""
    snapshots = sorted(
        {e.source.snapshot for e in seed.parameters if isinstance(e.source, ExternalSourceEntry)}
    )
    canonical = json.dumps(
        {
            "parameters": seed.model_dump(mode="json"),
            "snapshots": {
                path: hashlib.sha256((reference_dir / path).read_bytes()).hexdigest()
                for path in snapshots
            },
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


async def seed_parameters(
    session_factory: async_sessionmaker[AsyncSession],
    seed: ParameterSeed,
    *,
    actor: Actor,
    reference_dir: Path = REFERENCE_DIR,
    clock: Clock | None = None,
    correlation_id: UUID | None = None,
) -> SeedOutcome:
    """Check every entry and upsert them; everything or nothing. Only a system job writes the
    corpus (AGENTS.md rule 3).

    Raises ParameterSeedError listing every problem."""
    if actor.kind is not ActorKind.SYSTEM:
        raise CorpusActorError(f"{COMMAND} is for system jobs, not {actor.kind}")
    now: datetime = (clock or SystemClock()).now()
    async with session_factory() as session, session.begin():
        corpus = CorpusRepository(session)
        corpus_problems, resolved = await _corpus(corpus, seed)
        stored = await corpus.parameters_named({entry.name for entry in seed.parameters})
        problems = sorted(
            [*_external(seed, reference_dir), *corpus_problems, *_overlaps(seed, stored)],
            key=lambda found: found[0],
        )
        if problems:
            raise ParameterSeedError([problem for _, problem in problems])

        by_period = {(row.name, row.valid_from): row for row in stored}
        planned: list[tuple[Parameter | None, Parameter]] = []
        for index, entry in enumerate(seed.parameters):
            existing = by_period.get((entry.name, entry.valid_from))
            wanted = Parameter(
                id=existing.id if existing else new_id(),
                created_at=existing.created_at if existing else now,
                updated_at=now,
                name=entry.name,
                value=entry.value,
                unit=entry.unit,
                valid_from=entry.valid_from,
                valid_to=entry.valid_to,
                source=_source(entry, resolved.get(index)),
                source_quote=entry.quote,
                reviewed_by=entry.reviewed_by,
                reviewed_on=entry.reviewed_on,
                notes=entry.notes,
            )
            if existing is not None:
                problems.extend(_frozen_changes(index, existing, wanted))
            planned.append((existing, wanted))
        if problems:
            raise ParameterSeedError([problem for _, problem in problems])

        counts = {"parameters_new": 0, "parameters_updated": 0, "parameters_same": 0}
        for existing, wanted in planned:
            if existing is None:
                await corpus.add_parameter(wanted)
                counts["parameters_new"] += 1
            elif _content(existing) != _content(wanted):
                await corpus.update_parameter(wanted)
                counts["parameters_updated"] += 1
            else:
                counts["parameters_same"] += 1
        if counts["parameters_new"] == counts["parameters_updated"] == 0:
            return SeedOutcome(event_id=None, counts=counts)
        event = CorpusEvent(
            id=new_id(),
            command=COMMAND,
            actor_kind=actor.kind,
            actor_id=actor.id,
            input_hash=_input_hash(seed, reference_dir),
            result=counts,
            correlation_id=correlation_id or new_id(),
            created_at=now,
        )
        await corpus.add_event(event)
    return SeedOutcome(event_id=event.id, counts=counts)
