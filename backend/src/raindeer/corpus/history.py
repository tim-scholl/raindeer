"""Section history and validity (task 5.4, ADR-0020 and its amendment of 2026-10-27).

Pure: parsed consolidated versions of one statute in one language in, the distinct wordings of
each section with their validity out. No I/O, no clock.

A wording is identified by its key, `original_version` and content hash, and is valid from:
- a note's date when a version dates it (`pending_from`, "tulee voimaan 1.2.2025");
- otherwise the latest entry into force among the acts in its `original_version` and
  `part_versions` (a section stays `original` when only a part is amended), each act's date
  replaced by a staggered date its entry-into-force note gives the section ("13 § 1.9.2015");
- with no date for one of its acts, the date of the first version that shows it, flagged
  `validity_uncertain`.
Finlex defects found in the fixtures are flagged: a repeal marker shown as `original` is dated
by the act its text names; the same words shown with different part versions over time are
dated by the newest version's; a wording whose text holds a validity note the parser didn't read
("Aiempi sanamuoto kuuluu") is flagged where it stands. A permanent wording carrying a temporary
act (one with an end date in `amendedBy`) is flagged: 1412/1997 § 9 from 1.1.2023 carries 1228/2022,
in force for 2023 only (owner's 5.4 sign-off, rule A).
`valid_to` is the next wording's `valid_from` (half-open). A temporary wording is an overlay: it
runs from the later of its period's start and its acts' dates to the day after its period ends,
and wins over the permanent wording while it runs. Two wordings of a key valid from the same day
are a text correction or a wording replaced before it took effect: the wording shown in the
latest version wins (then the one Finlex shows first), and the other is `superseded_by` it.

The consistency check replays the versions in publication order: each version is compared, on
its amending act's entry into force, with the history built from it and the versions before it.
Finlex consolidates by publication, so a later-published act with an earlier entry into force is
not yet in a version. Disagreements are data for the owner's review, never raised.

`flag_across_languages` compares a statute's Finnish and Swedish histories: where the two serve
wordings of different newest acts on the same day, both are flagged (1412/1997 § 27 b until
6.12.2026; owner's 5.4 sign-off, rule B).
"""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import Final, Literal, Self

from pydantic import model_validator

from raindeer.corpus.akn import ActRef, ParsedSection, ParsedStatute
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import (
    ORIGINAL_VERSION,
    Language,
    NonEmptyText,
    OriginalVersion,
    SectionKey,
    Sha256Hex,
    StatuteId,
    VersionNumber,
    section_key,
    version_number_of,
)

# "13 § 1.9.2015", "8 a § 1.1.2016": a staggered entry into force in an act's editorial note.
_STAGGERED: Final = re.compile(r"(\d+ ?[a-z]{0,2}) ?§ (\d{1,2})\.(\d{1,2})\.(\d{4})")
# Finlex's validity notes left in a wording's text, should the parser not read one (it reports
# the parts it can't pair: "4 mom. gällde temporärt … Den tidigare formen lyder:"). Repealed or
# expired parts' own markers ("4 momentti on kumottu L:lla 29.12.2005/1218.", "9 kohta oli
# väliaikaisesti voimassa …") are text, kept for numbering.
_NOTE_IN_TEXT: Final = re.compile(
    r"Aiempi sanamuoto kuuluu|Den tidigare formen lyder"
    r"|on kumottu L:lla \S+, joka tulee voimaan|har upphävts genom L \S+, som träder i kraft"
)
# The repealing act in a repeal marker: "L:lla 26.6.2015/815" (date of issue / number).
_REPEALING_ACT: Final = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})/(\d+)")


class HistoryError(ValueError):
    """The versions are not one statute in one language, or are empty or repeated."""


class Coverage(StrEnum):
    NOT_COVERED = "not_covered"


# Before a section's earliest known wording, or a key no version shows (ADR-0020).
NOT_COVERED: Final = Coverage.NOT_COVERED


class WordingId(DomainModel):
    """A section version's identity (the `section_versions` unique key, ADR-0020)."""

    key: SectionKey
    original_version: OriginalVersion
    content_hash: Sha256Hex


class WordingSource(DomainModel):
    """A consolidated version that shows a wording, with the section's eId there."""

    version_number: VersionNumber
    eid: NonEmptyText


class HistoricalWording(DomainModel):
    """One wording of one section with its validity; a `SectionVersion` row in 5.7. Text fields
    come from the newest version that shows it."""

    id: WordingId
    label: NonEmptyText
    part_versions: frozenset[VersionNumber]
    chapter_label: str | None
    chapter_heading: str | None
    heading: str | None
    subsections: tuple[str, ...]
    refs: tuple[ActRef, ...]
    valid_from: date
    valid_to: date | None
    temporary: bool = False
    validity_uncertain: bool = False
    repealed: bool = False
    # Lost a same-day tie: never served; keeps the winner's period for the audit trail.
    superseded_by: WordingId | None = None
    sources: tuple[WordingSource, ...]

    @model_validator(mode="after")
    def _from_before_to(self) -> Self:
        if self.valid_to is not None and not self.valid_from < self.valid_to:
            raise ValueError("valid_from must be before valid_to")
        return self

    def in_force_on(self, day: date) -> bool:
        return (
            self.superseded_by is None
            and self.valid_from <= day
            and (self.valid_to is None or day < self.valid_to)
        )


class UnplacedReason(StrEnum):
    # Neither its acts nor any version showing it has a date.
    NO_DATE = "no_date"
    # A temporary wording whose acts take effect only after its period ends.
    EMPTY_PERIOD = "empty_period"


class UnplacedWording(DomainModel):
    """A wording a version shows that the history can't give a validity period."""

    id: WordingId
    reason: UnplacedReason
    sources: tuple[WordingSource, ...]


class StatuteHistory(DomainModel):
    statute_id: StatuteId
    language: Language
    # By key in the newest version's order, then permanent before temporary, by `valid_from`.
    wordings: tuple[HistoricalWording, ...]
    unplaced: tuple[UnplacedWording, ...] = ()

    def of(self, key: str) -> tuple[HistoricalWording, ...]:
        return tuple(wording for wording in self.wordings if wording.id.key == key)

    def flagged(self) -> tuple[HistoricalWording, ...]:
        return tuple(wording for wording in self.wordings if wording.validity_uncertain)

    def in_force(self, key: str, day: date) -> HistoricalWording | Literal[Coverage.NOT_COVERED]:
        """The wording served for `key` on `day`: a temporary wording running then, else the
        permanent one."""
        covering = [wording for wording in self.of(key) if wording.in_force_on(day)]
        found = min(covering, key=lambda w: not w.temporary, default=None)
        return NOT_COVERED if found is None else found


class DisagreementKind(StrEnum):
    # The version shows a wording whose acts take effect after the version's own act.
    SHOWN_BEFORE_IN_FORCE = "shown_before_in_force"
    # The version shows a wording that lost a same-day tie or has no period.
    SHOWN_SUPERSEDED = "shown_superseded"
    # The history serves another wording, or none, on that day.
    DIFFERENT_WORDING = "different_wording"


class Disagreement(DomainModel):
    version_number: VersionNumber
    checked_on: date
    key: SectionKey
    # None: the version shows no wording in force yet; `in_force` None: neither does the history.
    shown: WordingId | None
    in_force: WordingId | None
    kind: DisagreementKind


class ConsistencyReport(DomainModel):
    statute_id: StatuteId
    language: Language
    # Keys compared, over all versions.
    checked: int
    # Versions whose amending act has no entry into force: nothing to compare on.
    unchecked_versions: tuple[VersionNumber, ...]
    disagreements: tuple[Disagreement, ...]


def content_hash(section: ParsedSection) -> Sha256Hex:
    """SHA-256 of a wording's own words: heading, subsections and whether it is a repeal. The
    chapter heading is context, not the section's text."""
    canonical = json.dumps(
        [section.heading, list(section.subsections), section.repealed], ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def wording_id(section: ParsedSection) -> WordingId:
    return WordingId(
        key=section.key,
        original_version=section.original_version,
        content_hash=content_hash(section),
    )


# --- Dates from amendedBy and the editorial notes -----------------------------------------------


@dataclass(frozen=True)
class _Dates:
    """Entry into force per act, and staggered dates per act and section."""

    own_version: VersionNumber
    entry_into_force: Mapping[str, date | None]
    staggered: Mapping[tuple[str, str], date]
    # Acts whose dates are unreliable: an unreadable staggered note, or two versions disagree.
    uncertain: frozenset[str]
    # Acts in force for a period only (`in_force_until` in amendedBy).
    temporary: frozenset[str]

    def of_act(self, act: str, key: str) -> date | None:
        # The enacted text's own number (48/2026 `20260048`) is the statute itself.
        act = ORIGINAL_VERSION if act == self.own_version else act
        return self.staggered.get((act, key)) or self.entry_into_force.get(act)

    def of_version(self, parsed: ParsedStatute) -> date | None:
        """The day a consolidated version's own act takes effect: what it should show then."""
        act = (
            ORIGINAL_VERSION if parsed.version_number == self.own_version else parsed.version_number
        )
        return self.entry_into_force.get(act)


def _staggered(note: str, numbered_by_chapter: bool) -> dict[str, date] | None:
    """Section key → date from a note like "13 § 1.9.2015"; None when the note can't be read."""
    found = _STAGGERED.findall(note)
    if not found or numbered_by_chapter:
        return None
    try:
        return {
            section_key(f"{number} §"): date(int(year), int(month), int(day))
            for number, day, month, year in found
        }
    except ValueError:
        return None


def _dates(versions: Sequence[ParsedStatute]) -> _Dates:
    first = versions[0]
    entry: dict[str, date | None] = {}
    staggered: dict[tuple[str, str], date] = {}
    uncertain: set[str] = set()
    temporary: set[str] = set()

    def record(act: str, day: date | None, note: str | None, by_chapter: bool) -> None:
        if day is not None:
            if entry.get(act) not in (None, day):
                uncertain.add(act)
            # Versions come oldest first: the newest version's date wins, flagged.
            entry[act] = day
        else:
            entry.setdefault(act, None)
        if note:
            keys = _staggered(note, by_chapter)
            if keys is None:
                uncertain.add(act)
            for key, key_day in (keys or {}).items():
                if staggered.get((act, key), key_day) != key_day:
                    uncertain.add(act)
                staggered[(act, key)] = key_day

    for parsed in versions:
        by_chapter = parsed.numbered_by_chapter
        record(ORIGINAL_VERSION, parsed.entry_into_force, parsed.entry_into_force_note, by_chapter)
        for amendment in parsed.amended_by:
            if amendment.in_force_until is not None:
                temporary.add(amendment.version_number)
            record(
                amendment.version_number,
                amendment.entry_into_force,
                amendment.entry_into_force_note,
                by_chapter,
            )
    return _Dates(
        own_version=version_number_of(first.statute_id),
        entry_into_force=entry,
        staggered=staggered,
        uncertain=frozenset(uncertain),
        temporary=frozenset(temporary),
    )


# --- Building the history ------------------------------------------------------------------------


@dataclass
class _Seen:
    """Everything the versions say about one wording."""

    id: WordingId
    latest: ParsedSection
    # (version index, condition date, -position): the tie-break, highest wins.
    rank: tuple[int, date, int]
    first_version_day: date | None
    note_days: set[date] = field(default_factory=set)
    act_days: set[date | None] = field(default_factory=set)
    temporary: set[tuple[date, date]] = field(default_factory=set)
    permanent: bool = False
    unread: bool = False
    acts: set[str] = field(default_factory=set)
    sources: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _Placed:
    seen: _Seen
    valid_from: date
    uncertain: bool
    # The day after a temporary period ends.
    period_end: date | None


def _checked(versions: Iterable[ParsedStatute]) -> list[ParsedStatute]:
    ordered = sorted(versions, key=lambda parsed: parsed.version_number)
    if not ordered:
        raise HistoryError("no versions")
    if len({parsed.version_number for parsed in ordered}) != len(ordered):
        raise HistoryError("a version is given twice")
    if len({(parsed.statute_id, parsed.language) for parsed in ordered}) != 1:
        raise HistoryError("versions of more than one statute or language")
    return ordered


def _acts(section: ParsedSection) -> tuple[frozenset[str], bool]:
    """The acts that date a wording, and whether they were read from its text instead.

    A repeal can't be `original`, but 1412/1997 fin shows seven repeal markers so for years
    (Notes, task 5.4); the marker names its act ("5 c § on kumottu L:lla 26.6.2015/815.")."""
    if section.repealed and section.original_version == ORIGINAL_VERSION:
        named = _REPEALING_ACT.search(section.subsections[0]) if section.subsections else None
        if named is None:
            return frozenset({ORIGINAL_VERSION, *section.part_versions}), True
        act = version_number_of(f"{int(named[4])}/{named[3]}")
        return frozenset({act, *section.part_versions}), True
    return frozenset({section.original_version, *section.part_versions}), False


def _act_day(section: ParsedSection, dates: _Dates) -> date | None:
    """The latest entry into force among the section's acts; None if one has no date."""
    days = [dates.of_act(act, section.key) for act in _acts(section)[0]]
    if any(day is None for day in days):
        return None
    return max(day for day in days if day is not None)


def _collect(versions: Sequence[ParsedStatute], dates: _Dates) -> dict[WordingId, _Seen]:
    seen: dict[WordingId, _Seen] = {}
    for index, parsed in enumerate(versions):
        version_day = dates.of_version(parsed)
        for position, section in enumerate(parsed.sections):
            identity = wording_id(section)
            condition = section.temporary_from or section.pending_from or date.min
            rank = (index, condition, -position)
            entry = seen.get(identity)
            if entry is None:
                entry = seen[identity] = _Seen(identity, section, rank, version_day)
            elif rank > entry.rank:
                entry.latest, entry.rank = section, rank
            # The first version with a date, for the fallback.
            entry.first_version_day = entry.first_version_day or version_day
            entry.sources.setdefault(parsed.version_number, section.eid)
            acts, read_from_text = _acts(section)
            entry.unread |= section.validity_unread or read_from_text
            entry.acts |= acts
            if section.temporary_from is not None and section.temporary_to is not None:
                entry.temporary.add((section.temporary_from, section.temporary_to))
            else:
                entry.permanent = True
            if section.pending_from is not None:
                entry.note_days.add(section.pending_from)
            entry.act_days.add(_act_day(section, dates))
    return seen


def _carries_note(section: ParsedSection) -> bool:
    """Whether a wording's text holds a validity note (a repeal marker's own text aside)."""
    return not section.repealed and any(_NOTE_IN_TEXT.search(text) for text in section.subsections)


def _place(entry: _Seen, dates: _Dates) -> _Placed | UnplacedReason:
    # The same words shown with different part versions over time (Finlex drops a part's version
    # and restores it later): the newest version's acts date them, flagged.
    uncertain = entry.unread or bool(entry.acts & dates.uncertain) or len(entry.act_days) > 1
    uncertain |= _carries_note(entry.latest)
    act_day = _act_day(entry.latest, dates)
    if entry.temporary and not entry.permanent:
        start, end = max(entry.temporary)
        uncertain |= len(entry.temporary) > 1 or act_day is None
        valid_from = max(start, act_day or start)
        period_end = end + timedelta(days=1)
        if valid_from >= period_end:
            return UnplacedReason.EMPTY_PERIOD
        return _Placed(entry, valid_from, uncertain, period_end)
    # Shown both as temporary and as permanent: read as permanent, for review. So is a permanent
    # wording carrying a temporary act, which Finlex may leave after the period (rule A).
    uncertain |= bool(entry.temporary) or bool(entry.acts & dates.temporary)
    if entry.note_days:
        uncertain |= len(entry.note_days) > 1
        return _Placed(entry, max(entry.note_days), uncertain, None)
    if act_day is not None:
        return _Placed(entry, act_day, uncertain, None)
    if entry.first_version_day is None:
        return UnplacedReason.NO_DATE
    return _Placed(entry, entry.first_version_day, True, None)


def _sources(entry: _Seen) -> tuple[WordingSource, ...]:
    return tuple(
        WordingSource(version_number=number, eid=eid) for number, eid in entry.sources.items()
    )


def _wording(
    placed: _Placed, valid_from: date, valid_to: date | None, superseded_by: WordingId | None
) -> HistoricalWording:
    latest = placed.seen.latest
    return HistoricalWording(
        id=placed.seen.id,
        label=latest.label,
        part_versions=latest.part_versions,
        chapter_label=latest.chapter_label,
        chapter_heading=latest.chapter_heading,
        heading=latest.heading,
        subsections=latest.subsections,
        refs=latest.refs,
        valid_from=valid_from,
        valid_to=valid_to,
        temporary=placed.period_end is not None,
        validity_uncertain=placed.uncertain,
        repealed=latest.repealed,
        superseded_by=superseded_by,
        sources=_sources(placed.seen),
    )


def _timeline(placed: Sequence[_Placed]) -> list[HistoricalWording]:
    """One key's permanent or temporary wordings: the winner of each day closes the one before;
    a temporary wording also ends with its period (`_place` ensures it ends after it starts)."""
    winners: dict[date, _Placed] = {}
    losers: dict[date, list[_Placed]] = {}
    for item in sorted(placed, key=lambda p: p.seen.rank, reverse=True):
        if item.valid_from in winners:
            losers.setdefault(item.valid_from, []).append(item)
        else:
            winners[item.valid_from] = item
    days = sorted(winners)
    wordings: list[HistoricalWording] = []
    for index, day in enumerate(days):
        winner = winners[day]
        following = days[index + 1] if index + 1 < len(days) else None
        ends = [end for end in (following, winner.period_end) if end is not None]
        valid_to = min(ends) if ends else None
        wordings.append(_wording(winner, day, valid_to, None))
        wordings.extend(
            _wording(loser, day, valid_to, winner.seen.id) for loser in losers.get(day, [])
        )
    return wordings


def _key_order(versions: Sequence[ParsedStatute]) -> dict[str, int]:
    order: dict[str, int] = {}
    for parsed in reversed(versions):
        for section in parsed.sections:
            order.setdefault(section.key, len(order))
    return order


def build_history(versions: Iterable[ParsedStatute]) -> StatuteHistory:
    """The distinct wordings of every section, with validity, from all versions of one statute
    in one language (in any order)."""
    ordered = _checked(versions)
    dates = _dates(ordered)
    by_key: dict[str, list[_Placed]] = {}
    unplaced: list[UnplacedWording] = []
    for entry in _collect(ordered, dates).values():
        placed = _place(entry, dates)
        if isinstance(placed, UnplacedReason):
            unplaced.append(UnplacedWording(id=entry.id, reason=placed, sources=_sources(entry)))
        else:
            by_key.setdefault(entry.id.key, []).append(placed)
    wordings: list[HistoricalWording] = []
    for key in sorted(by_key, key=_key_order(ordered).__getitem__):
        for temporary in (False, True):
            group = [p for p in by_key[key] if (p.period_end is not None) is temporary]
            wordings.extend(_timeline(group))
    first = ordered[0]
    return StatuteHistory(
        statute_id=first.statute_id,
        language=first.language,
        wordings=tuple(wordings),
        unplaced=tuple(sorted(unplaced, key=lambda u: (u.id.key, u.id.content_hash))),
    )


# --- The consistency check -----------------------------------------------------------------------


def _shown_on(parsed: ParsedStatute, key: str, day: date) -> ParsedSection | None:
    """The wording a version shows as in force on `day`: a temporary wording running then, else
    the latest of the base and the pending wordings by then (the first shown on a tie). None when
    every wording it shows takes effect later (a section added from a later date)."""
    wordings = [w for w in parsed.wordings(key) if not w.validity_unread]
    for wording in wordings:
        start, end = wording.temporary_from, wording.temporary_to
        if start is not None and end is not None and start <= day <= end:
            return wording
    current: ParsedSection | None = None
    for wording in wordings:
        if wording.temporary_from is not None:
            continue
        pending = wording.pending_from or date.min
        if pending <= day and (current is None or pending > (current.pending_from or date.min)):
            current = wording
    return current


def _kind(history: StatuteHistory, shown: WordingId | None, day: date) -> DisagreementKind:
    if shown is None:
        return DisagreementKind.DIFFERENT_WORDING
    match = [wording for wording in history.of(shown.key) if wording.id == shown]
    if not match or match[0].superseded_by is not None:
        return DisagreementKind.SHOWN_SUPERSEDED
    if match[0].valid_from > day:
        return DisagreementKind.SHOWN_BEFORE_IN_FORCE
    return DisagreementKind.DIFFERENT_WORDING


def _compare(parsed: ParsedStatute, day: date, history: StatuteHistory) -> list[Disagreement]:
    """Where a version's current wordings on `day` differ from what `history` serves."""
    found: list[Disagreement] = []
    for key in dict.fromkeys(section.key for section in parsed.sections):
        current = _shown_on(parsed, key, day)
        shown = wording_id(current) if current is not None else None
        served = history.in_force(key, day)
        served_id = served.id if isinstance(served, HistoricalWording) else None
        if served_id == shown:
            continue
        found.append(
            Disagreement(
                version_number=parsed.version_number,
                checked_on=day,
                key=key,
                shown=shown,
                in_force=served_id,
                kind=_kind(history, shown, day),
            )
        )
    return found


def check_consistency(versions: Iterable[ParsedStatute]) -> ConsistencyReport:
    """Replay the versions in publication order: on its act's entry into force, each version's
    current wordings must be the ones its history (it and the versions before it) serves."""
    ordered = _checked(versions)
    checked = 0
    unchecked: list[VersionNumber] = []
    disagreements: list[Disagreement] = []
    for count in range(1, len(ordered) + 1):
        known = ordered[:count]
        parsed = known[-1]
        day = _dates(known).of_version(parsed)
        if day is None:
            unchecked.append(parsed.version_number)
            continue
        checked += len({section.key for section in parsed.sections})
        disagreements.extend(_compare(parsed, day, build_history(known)))
    first = ordered[0]
    return ConsistencyReport(
        statute_id=first.statute_id,
        language=first.language,
        checked=checked,
        unchecked_versions=tuple(unchecked),
        disagreements=tuple(disagreements),
    )


# --- Finnish and Swedish together ----------------------------------------------------------------


class LanguageDifference(DomainModel):
    """Finnish and Swedish serve wordings of different newest acts, from `day` (the first day)."""

    key: SectionKey
    day: date
    fin: WordingId
    swe: WordingId
    # The newest act of each wording, the ones that differ.
    fin_act: OriginalVersion
    swe_act: OriginalVersion


class CrossLanguageCheck(DomainModel):
    """Both histories, with the wordings of each difference flagged `validity_uncertain`."""

    fin: StatuteHistory
    swe: StatuteHistory
    differences: tuple[LanguageDifference, ...]


def _newest_act(wording: HistoricalWording, own_version: VersionNumber) -> str:
    """The latest act among a wording's own and parts' versions, by number; `original` first."""
    acts = {wording.id.original_version, *wording.part_versions} - {own_version}
    numbered = acts - {ORIGINAL_VERSION}
    return max(numbered) if numbered else ORIGINAL_VERSION


def _change_days(fin: StatuteHistory, swe: StatuteHistory, key: str) -> list[date]:
    days = {
        day
        for history in (fin, swe)
        for wording in history.of(key)
        for day in (wording.valid_from, wording.valid_to)
        if day is not None
    }
    return sorted(days)


def _flag(history: StatuteHistory, ids: set[WordingId]) -> StatuteHistory:
    wordings = tuple(
        wording.evolve(validity_uncertain=True) if wording.id in ids else wording
        for wording in history.wordings
    )
    return history.evolve(wordings=wordings)


def flag_across_languages(fin: StatuteHistory, swe: StatuteHistory) -> CrossLanguageCheck:
    """Flag both wordings wherever Finnish and Swedish serve wordings of different newest acts
    on the same day (rule B). Served wordings only change on their period's ends, so those days
    are the ones compared."""
    if (fin.language, swe.language) != (Language.FIN, Language.SWE):
        raise HistoryError("the cross-language check takes the Finnish history, then the Swedish")
    if fin.statute_id != swe.statute_id:
        raise HistoryError("the cross-language check compares one statute")
    own_version = version_number_of(fin.statute_id)
    differences: dict[tuple[WordingId, WordingId], LanguageDifference] = {}
    keys = dict.fromkeys(wording.id.key for wording in (*fin.wordings, *swe.wordings))
    for key in keys:
        for day in _change_days(fin, swe, key):
            served_fin, served_swe = fin.in_force(key, day), swe.in_force(key, day)
            if not isinstance(served_fin, HistoricalWording) or not isinstance(
                served_swe, HistoricalWording
            ):
                continue
            fin_act = _newest_act(served_fin, own_version)
            swe_act = _newest_act(served_swe, own_version)
            if fin_act == swe_act:
                continue
            pair = (served_fin.id, served_swe.id)
            differences.setdefault(
                pair,
                LanguageDifference(
                    key=key, day=day, fin=pair[0], swe=pair[1], fin_act=fin_act, swe_act=swe_act
                ),
            )
    found = tuple(differences.values())
    return CrossLanguageCheck(
        fin=_flag(fin, {difference.fin for difference in found}),
        swe=_flag(swe, {difference.swe for difference in found}),
        differences=found,
    )
