"""Parser for Finlex's consolidated statutes in Akoma Ntoso XML (task 5.3, ADR-0020).

Pure: XML bytes in, frozen models out. No I/O, no clock; entity resolution, DTDs and network
access are off and a DOCTYPE is refused (Finlex sends none).

One consolidated version can show more than one wording of a section. Finlex marks this with an
authorial note after the element it dates: "L:lla 632/2026 muutettu 38 § tulee voimaan 1.1.2027.
Aiempi sanamuoto kuuluu:" (Swedish "… som träder i kraft 1.1.2027. Den tidigare formen lyder:"),
followed by the earlier element. Such notes date whole sections, subsections, points and headings;
others mark a temporary wording ("väliaikaisesti voimassa 1.1.2023-31.12.2023", "temporärt"), an
added part with no earlier wording, or a section repealed from a later date. A subsection or point
repealed from a later date says so in its own text ("3 momentti on kumottu L:lla …, joka tulee
voimaan 1.1.2023. Aiempi sanamuoto kuuluu:"), followed by the earlier part. The parser resolves
every such note into whole-section wordings:

- the base wording: every dated part in its earlier form, added parts left out;
- one wording per pending date, with every pending change up to that date (`pending_from`);
- one wording per temporary period, on top of the pending changes in force when it starts.

Which wording is in force on which day is `corpus.history` (5.4); the parser only reads what the
document says. A note that looks like a validity note but can't be read is kept in
`ParsedStatute.unread_notes`, and a wording it dates gets `validity_unread`.

Subsection text: one line for an intro, each numbered point (`1) …`), each paragraph of content
and each table row (cells joined by ` | `), whitespace collapsed within a line. 5.4 hashes this
text, so changing the rendering changes every content hash.
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise
from typing import Final

from lxml import etree
from pydantic import Field

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import (
    ORIGINAL_VERSION,
    Language,
    NonEmptyText,
    OriginalVersion,
    SectionKey,
    StatuteId,
    VersionNumber,
    chapter_number,
    parse_statute_id,
    section_key,
    version_number_of,
)

AKN: Final = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
FINLEX: Final = "http://data.finlex.fi/schema/finlex"
_NS: Final = {"a": AKN, "f": FINLEX}

_ORIGINAL_VERSION_ATTR: Final = f"{{{FINLEX}}}originalVersion"
_NOTE: Final = "noteAuthorial"
# Inline markup inside a paragraph of text; anything else is counted as unknown.
_INLINE: Final = frozenset({"ref", "i", "b", "u", "a", "sup", "sub", "span", "br", "p"})
# A section's own structure; other children are kept as text and counted.
_SECTION_PARTS: Final = frozenset({"num", "heading", "subsection", "content", "hcontainer"})
_SUBSECTION_PARTS: Final = frozenset(
    {"num", "intro", "paragraph", "content", "hcontainer", "wrapUp"}
)
_DATE: Final = r"(\d{1,2})\.(\d{1,2})\.(\d{4})"
_EARLIER: Final = re.compile(r"Aiempi sanamuoto kuuluu:|Den tidigare formen lyder:")
_TEMPORARY: Final = re.compile(r"väliaikaisesti|temporärt")
_PERIOD: Final = re.compile(_DATE + r"\s*[–-]\s*" + _DATE)  # noqa: RUF001 - Finlex writes both
_TAKES_EFFECT: Final = re.compile(
    r"(?:tulee|tuli) voimaan " + _DATE + r"|(?:träder|trädde) i kraft " + _DATE
)
# What a validity note names: the element before it. A note that names nothing it can date is a
# plain note ("Ks. myös …", "AsumistukiL 408/1975 on kumottu …").
_AMENDING: Final = r"L:lla \d+/\d{4} (?:muutettu|lisätty) "
_SWEDISH_AMENDING: Final = r" (?:har (?:ändrats|tillfogats) genom|träder i kraft)\b"
_NAMED_SECTION: Final = re.compile(
    rf"^(?:{_AMENDING})?(\d+(?: ?[a-z]{{1,2}})?) § (?:tulee voimaan|on L:lla)"
    rf"|^(\d+(?: ?[a-z]{{1,2}})?) §{_SWEDISH_AMENDING}"
)
_NAMED_SUBSECTION: Final = re.compile(
    rf"^{_AMENDING}(\d+) momentti\b|^(\d+) momentti on L:lla|^(\d+) mom\.{_SWEDISH_AMENDING}"
)
_NAMED_PARAGRAPH: Final = re.compile(
    rf"^{_AMENDING}(\d+) kohta\b|^(\d+) kohta on L:lla|^(\d+) punkten{_SWEDISH_AMENDING}"
)
_NAMED_HEADING: Final = re.compile(rf"^{_AMENDING}otsikko\b|^Rubriken{_SWEDISH_AMENDING}")
_NAMED_BY_ELEMENT: Final = {
    "section": _NAMED_SECTION,
    "subsection": _NAMED_SUBSECTION,
    "paragraph": _NAMED_PARAGRAPH,
}
_REPEALED: Final = re.compile(r"^(\d+(?: ?[a-z]{1,2})?) § (?:on kumottu|har upphävts)\b")
# A subsection or point whose own text repeals it from a later date, the earlier part after it:
# "3 momentti on kumottu L:lla 9.12.2022/1023, joka tulee voimaan 1.1.2023. Aiempi sanamuoto
# kuuluu:" ("3 mom. har upphävts genom L 9.12.2022/1023, som träder i kraft 1.1.2023. Den
# tidigare formen lyder:"). A part repealed in the past is plain text, kept for numbering.
_PART_REPEAL: Final = re.compile(
    r"^(\d+) (?:momentti|kohta) on kumottu L:lla \S+, joka (?:tulee|tuli) voimaan"
    r"|^(\d+) (?:mom\.|punkten) har upphävts genom L \S+, som (?:träder|trädde) i kraft"
)
# What the pending repeal adds to the marker later versions show ("… L:lla 9.12.2022/1023.").
_PART_REPEAL_CLAUSE: Final = re.compile(
    r", (?:joka (?:tulee|tuli) voimaan|som (?:träder|trädde) i kraft) .*$"
)
# The repealing act in a marker: date of issue / number.
_REPEALING_ACT: Final = re.compile(r"\d{1,2}\.\d{1,2}\.(\d{4})/(\d+)")
_ACT_HREF: Final = re.compile(
    r"^/akn/fi/act/statute(?:-consolidated)?/(\d{4})/(\d+)(?:-\d+)?(?:#(.*))?$"
)
_FRAGMENT: Final = re.compile(r"^(?:chp_(\d+[a-z]{0,2}))?(?:__)?(?:sec_(\d+[a-z]{0,2}))?(?:__.*)?$")
_WORK_URI: Final = re.compile(r"^/akn/fi/act/statute-consolidated/(\d{4})/(\d+)$")


class AknParseError(ValueError):
    """The bytes are not a Finlex consolidated statute this parser can read."""


class Amendment(DomainModel):
    """One amending act from `finlex:amendedBy`."""

    statute_id: StatuteId
    version_number: VersionNumber
    entry_into_force: date | None
    in_force_until: date | None
    entry_into_force_note: str | None
    note: str | None


class ActRef(DomainModel):
    """A `<ref>` to an act, with the chapter and section its fragment names (`#sec_81` → `81`).

    `section` is the target's number as written; whether the target act keys by chapter is the
    target's business (5.8). A Finlex id with a suffix (`39-001`) is read as its number.
    """

    href: NonEmptyText
    text: str
    statute_id: StatuteId
    chapter: str | None
    section: str | None


class ParsedSection(DomainModel):
    """One wording of one section as a consolidated version shows it."""

    key: SectionKey
    label: NonEmptyText
    eid: NonEmptyText
    original_version: OriginalVersion
    # Versions of the heading, subsections and points in this wording. The section's eId and
    # `original_version` don't change when only a part is amended.
    part_versions: frozenset[VersionNumber]
    chapter_label: str | None
    chapter_heading: str | None
    heading: str | None
    subsections: tuple[str, ...]
    refs: tuple[ActRef, ...]
    # Authorial notes on the section, validity notes included, in document order.
    notes: tuple[str, ...]
    pending_from: date | None = None
    temporary_from: date | None = None
    temporary_to: date | None = None
    validity_unread: bool = False
    repealed: bool = False


class ParsedStatute(DomainModel):
    statute_id: StatuteId
    title: NonEmptyText
    language: Language
    version_number: VersionNumber
    date_consolidated: date | None
    entry_into_force: date | None
    entry_into_force_note: str | None
    amended_by: tuple[Amendment, ...]
    repeals: tuple[StatuteId, ...]
    # True when section numbers restart per chapter; keys are then `chapter:section`.
    numbered_by_chapter: bool
    sections: tuple[ParsedSection, ...]
    unknown_in_sections: Mapping[str, int] = Field(default_factory=dict)
    unknown_outside_sections: Mapping[str, int] = Field(default_factory=dict)
    unread_notes: tuple[str, ...] = ()

    def wordings(self, key: str) -> tuple[ParsedSection, ...]:
        """A key's wordings: the base first, then pending by date, temporary, unread."""
        found = [section for section in self.sections if section.key == key]
        return tuple(sorted(found, key=_wording_order))


def _wording_order(section: ParsedSection) -> tuple[int, date]:
    if section.validity_unread:
        return (3, date.min)
    if section.temporary_from is not None:
        return (2, section.temporary_from)
    if section.pending_from is not None:
        return (1, section.pending_from)
    return (0, date.min)


# --- XML helpers ----------------------------------------------------------------------------------


def _local(element: etree._Element) -> str:
    return etree.QName(element).localname


def _is_akn(element: etree._Element, name: str) -> bool:
    return element.tag == f"{{{AKN}}}{name}"


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _text(element: etree._Element) -> str:
    return _collapse("".join(element.itertext()))


def _date(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


def _version(element: etree._Element) -> str | None:
    """`20240836` from `finlex:originalVersion="@20240836"`."""
    value = element.get(_ORIGINAL_VERSION_ATTR)
    return value.removeprefix("@") if value else None


def _is_note(element: etree._Element) -> bool:
    return _is_akn(element, "hcontainer") and element.get("name") == _NOTE


# --- Validity notes ------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Condition:
    """When a dated alternative applies: from a date, for a period, or unknown."""

    pending_from: date | None = None
    temporary: tuple[date, date] | None = None

    @property
    def unread(self) -> bool:
        return self.pending_from is None and self.temporary is None


def _dmy(day: str, month: str, year: str) -> date:
    return date(int(year), int(month), int(day))


def _condition(note: str) -> _Condition:
    if _TEMPORARY.search(note):
        period = _PERIOD.search(note)
        if period is None:
            return _Condition()
        return _Condition(temporary=(_dmy(*period.groups()[:3]), _dmy(*period.groups()[3:])))
    takes_effect = _TAKES_EFFECT.search(note)
    if takes_effect is None:
        return _Condition()
    groups = [group for group in takes_effect.groups() if group is not None]
    return _Condition(pending_from=_dmy(*groups))


def _named(pattern: re.Pattern[str], note: str) -> str | None:
    match = pattern.search(note)
    if match is None:
        return None
    return next((group for group in match.groups() if group is not None), "")


def _number_of(
    children: Sequence[etree._Element], index: int, earlier: Set[etree._Element]
) -> str | None:
    """The number a reader sees on `children[index]`: the `§` label, the point's `1)`, or the
    subsection's position (earlier wordings not counted). Not the eId: Finlex has numbered a
    pending subsection wrongly there (938/2014 fin@20240836, 8 §)."""
    element = children[index]
    name = _local(element)
    num = element.find("a:num", _NS) if name in {"section", "paragraph"} else None
    if num is not None:
        return _collapse(num.text or "").rstrip(")§ ").replace(" ", "")
    # Finlex writes a repealed point without a number: its position counts.
    if name in {"subsection", "paragraph"}:
        before = children[:index]
        return str(1 + sum(1 for c in before if _local(c) == name and c not in earlier))
    return None


def _names(
    note: str, children: Sequence[etree._Element], index: int, earlier: Set[etree._Element]
) -> bool:
    """Whether a validity note names `children[index]`, the element right before it."""
    element = children[index]
    if _is_akn(element, "heading"):
        return _NAMED_HEADING.search(note) is not None
    pattern = _NAMED_BY_ELEMENT.get(_local(element))
    if pattern is None:
        return False
    named = _named(pattern, note)
    return named is not None and named.replace(" ", "") == _number_of(children, index, earlier)


def _is_validity_note(note: str) -> bool:
    """A note that dates a wording: it names a section, subsection, point or heading the way
    validity notes do, or gives an earlier wording. Notes about other acts ("VarhaiskasvatusL
    36/1973 on kumottu …, joka tulee voimaan 1.9.2018") are plain notes."""
    return _EARLIER.search(note) is not None or any(
        pattern.search(note) for pattern in (*_NAMED_BY_ELEMENT.values(), _NAMED_HEADING)
    )


# --- Alternatives inside one container -----------------------------------------------------------


@dataclass
class _Group:
    """A dated alternative: `new` applies under `condition`; `old` (or `old_text`) otherwise."""

    condition: _Condition
    new: etree._Element
    old: etree._Element | None = None
    old_text: str | None = None
    # A pending part repeal: the marker as later versions show it, and the repealing act.
    new_text: str | None = None
    new_version: str | None = None


@dataclass
class _Scan:
    """What one container's children say: dated alternatives and plain notes."""

    groups: list[_Group] = field(default_factory=list)
    # Elements that only appear as the earlier side of a group.
    earlier: set[etree._Element] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)


def _part_repeal(children: Sequence[etree._Element], index: int, scan: _Scan) -> None:
    """A subsection or point that repeals itself from a later date, paired with the earlier part
    after it, like a section's pending repeal. Anything else about it is reported unread."""
    part = children[index]
    # The part's own words, without its points or notes (they are scanned on their own).
    text = _collapse(
        " ".join(
            "".join(child.itertext())
            for child in part
            if _local(child) in {"num", "content", "intro", "wrapUp"}
        )
    )
    match = _PART_REPEAL.match(text)
    if match is None:
        # Gives an earlier wording but isn't a repeal this reads ("4 mom. gällde temporärt …
        # Den tidigare formen lyder:"): reported, not kept silently as text. A section's own
        # repeal marker (Swedish writes it inside the subsection) is read with the section.
        if _EARLIER.search(text) and _REPEALED.match(text) is None:
            scan.unread.append(text)
        return
    named = next(group for group in match.groups() if group is not None)
    condition = _condition(text)
    act = _REPEALING_ACT.search(text)
    following = children[index + 1] if index + 1 < len(children) else None
    if (
        named != _number_of(children, index, scan.earlier)
        or condition.unread
        or act is None
        or not _EARLIER.search(text)
        or following is None
        or following.tag != part.tag
    ):
        scan.unread.append(text)
        return
    scan.groups.append(
        _Group(
            condition=condition,
            new=part,
            old=following,
            new_text=_PART_REPEAL_CLAUSE.sub(".", _EARLIER.split(text, maxsplit=1)[0].strip()),
            new_version=version_number_of(f"{int(act[2])}/{act[1]}"),
        )
    )
    scan.earlier.add(following)


def _scan(children: Sequence[etree._Element], scan: _Scan) -> None:
    """Pairs each validity note with the element before it and, after "Aiempi sanamuoto", after;
    and each pending part repeal with the earlier part after it."""
    for index, child in enumerate(children):
        if _local(child) in {"subsection", "paragraph"} and child not in scan.earlier:
            _part_repeal(children, index, scan)
        if not _is_note(child):
            continue
        note = _text(child)
        scan.notes.append(note)
        previous = children[index - 1] if index > 0 else None
        if not _is_validity_note(note):
            continue
        if previous is None or not _names(note, children, index - 1, scan.earlier):
            scan.unread.append(note)
            continue
        group = _Group(condition=_condition(note), new=previous)
        if group.condition.unread:
            scan.unread.append(note)
        if _is_akn(previous, "heading"):
            # The earlier heading is written in the note itself.
            earlier = _EARLIER.split(note, maxsplit=1)
            group.old_text = (earlier[1].strip() or None) if len(earlier) == 2 else None
        elif _EARLIER.search(note):
            following = children[index + 1] if index + 1 < len(children) else None
            if following is None or following.tag != previous.tag:
                scan.unread.append(note)
                continue
            group.old = following
            scan.earlier.add(following)
        scan.groups.append(group)


# --- Rendering one wording ----------------------------------------------------------------------


@dataclass
class _Render:
    """Collects one wording's text, references and versions while the tree is walked."""

    applied: frozenset[int]
    groups: Mapping[etree._Element, tuple[int, _Group]]
    earlier: Mapping[etree._Element, tuple[int, _Group]]
    unknown: Counter[str]
    refs: list[ActRef] = field(default_factory=list)
    versions: set[str] = field(default_factory=set)

    def shown(self, element: etree._Element) -> bool:
        """False for the side of a dated alternative this wording doesn't use.

        An element is the new side of at most one group and the earlier side of at most one.
        Chains (2028 wording, note, 2027 wording, note, current) are not paired: the second note
        names the wrong position and is reported unread, which is the safe outcome; pairing it
        would also need this check to look at both roles.
        """
        if element in self.groups:
            return self.groups[element][0] in self.applied
        if element in self.earlier:
            return self.earlier[element][0] not in self.applied
        return True

    def note_version(self, element: etree._Element) -> None:
        version = _version(element)
        if version is not None:
            self.versions.add(version)

    def inline(self, element: etree._Element) -> str:
        """A paragraph's text with its references; unknown inline elements counted."""
        for descendant in element.iterdescendants():
            if not isinstance(descendant.tag, str):
                continue
            name = _local(descendant)
            if name == "ref":
                ref = _act_ref(descendant)
                if ref is not None:
                    self.refs.append(ref)
            elif name not in _INLINE:
                self.unknown[name] += 1
        return _text(element)

    def lines(self, element: etree._Element) -> list[str]:
        """The lines of a content, intro or wrap-up block."""
        lines: list[str] = []
        for child in element:
            if _is_akn(child, "p"):
                lines.append(self.inline(child))
            elif _is_akn(child, "table"):
                lines.extend(self.table(child))
            else:
                self.unknown[_local(child)] += 1
                lines.append(self.inline(child))
        return [line for line in lines if line]

    def table(self, table: etree._Element) -> list[str]:
        rows = []
        for row in table.iter(f"{{{AKN}}}tr"):
            cells = [
                self.inline(cell) for cell in row if _is_akn(cell, "td") or _is_akn(cell, "th")
            ]
            rows.append(" | ".join(cells))
        return rows

    def repeal_marker(self, element: etree._Element) -> str | None:
        """A pending part repeal's marker text, when `element` is one."""
        group = self.groups.get(element)
        if group is None or group[1].new_text is None:
            return None
        if group[1].new_version is not None:
            self.versions.add(group[1].new_version)
        return group[1].new_text

    def paragraph(self, paragraph: etree._Element) -> list[str]:
        marker = self.repeal_marker(paragraph)
        if marker is not None:
            return [marker]
        self.note_version(paragraph)
        number = ""
        lines: list[str] = []
        for child in paragraph:
            name = _local(child)
            if name == "num":
                number = _text(child)
            elif name in {"content", "intro", "wrapUp"}:
                lines.extend(self.lines(child))
            elif name == "paragraph" and self.shown(child):
                lines.extend(self.paragraph(child))
            elif not _is_note(child) and name != "paragraph":
                self.unknown[name] += 1
                lines.append(self.inline(child))
        if lines and number:
            lines[0] = f"{number} {lines[0]}"
        return lines

    def subsection(self, subsection: etree._Element) -> str:
        marker = self.repeal_marker(subsection)
        if marker is not None:
            return marker
        self.note_version(subsection)
        lines: list[str] = []
        for child in subsection:
            name = _local(child)
            if name == "paragraph":
                if self.shown(child):
                    lines.extend(self.paragraph(child))
            elif name in {"content", "intro", "wrapUp"}:
                lines.extend(self.lines(child))
            elif name not in _SUBSECTION_PARTS:
                self.unknown[name] += 1
                lines.append(self.inline(child))
        return "\n".join(lines)


def _act_ref(ref: etree._Element) -> ActRef | None:
    match = _ACT_HREF.match(ref.get("href") or "")
    if match is None:
        return None
    year, number, fragment = match.groups()
    chapter = section = None
    if fragment:
        parts = _FRAGMENT.match(fragment)
        if parts is not None:
            chapter, section = parts.groups()
    return ActRef(
        href=ref.get("href") or "",
        text=_text(ref),
        statute_id=f"{int(number)}/{year}",
        chapter=chapter,
        section=section,
    )


# --- Sections ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Chapter:
    label: str | None
    heading: str | None
    # Notes after the chapter's heading (a dated heading), kept on each of its sections.
    notes: tuple[str, ...] = ()


@dataclass
class _SectionElement:
    """A `<section>` element with what the chapter around it says about it."""

    element: etree._Element
    chapter: _Chapter
    # Section-level validity: from a note after the section or a repeal inside it.
    condition: _Condition | None = None
    notes: list[str] = field(default_factory=list)
    # A validity note on the section that couldn't be paired with its wordings.
    unread: bool = False


def _section_groups(section: etree._Element) -> _Scan:
    """Dated alternatives inside a section: its heading, subsections, points and sub-points."""
    scan = _Scan()
    for container in [section, *section.iter(f"{{{AKN}}}subsection", f"{{{AKN}}}paragraph")]:
        _scan(list(container), scan)
    return scan


def _overlapping(groups: Sequence[_Group]) -> bool:
    """Whether a pending date falls inside a temporary period, or two periods overlap: then some
    wording in force combines both, and whole-section wordings can't show it."""
    periods = sorted({g.condition.temporary for g in groups if g.condition.temporary})
    pending = {g.condition.pending_from for g in groups if g.condition.pending_from}
    if any(start < day <= end for start, end in periods for day in pending):
        return True
    return any(later[0] <= earlier[1] for earlier, later in pairwise(periods))


def _wording_sets(groups: Sequence[_Group]) -> list[tuple[_Condition, frozenset[int]]]:
    """The wordings a section's dated alternatives give: base, cumulative pending, temporary."""
    pending = sorted({g.condition.pending_from for g in groups if g.condition.pending_from})
    wordings: list[tuple[_Condition, frozenset[int]]] = [(_Condition(), frozenset())]

    def pending_until(day: date) -> set[int]:
        return {
            i
            for i, g in enumerate(groups)
            if g.condition.pending_from is not None and g.condition.pending_from <= day
        }

    for day in pending:
        wordings.append((_Condition(pending_from=day), frozenset(pending_until(day))))
    periods = sorted({g.condition.temporary for g in groups if g.condition.temporary})
    for period in periods:
        applied = pending_until(period[0]) | {
            i for i, g in enumerate(groups) if g.condition.temporary == period
        }
        wordings.append((_Condition(temporary=period), frozenset(applied)))
    unread = {i for i, g in enumerate(groups) if g.condition.unread}
    if unread:
        wordings.append((_Condition(), frozenset(unread)))
    return wordings


def _heading(heading: etree._Element) -> str:
    """A heading's text without Finlex's amendment label (`(9.12.2022/1023)`, a link to the
    amending act's entry-into-force provisions): editorial, not the law's words."""
    parts = [heading.text or ""]
    for child in heading:
        if not (child.get("href") or "").startswith("#entryIntoForce"):
            parts.append("".join(child.itertext()))
        parts.append(child.tail or "")
    return _collapse("".join(parts))


def _heading_text(
    heading: etree._Element | None, applied: frozenset[int], scan: _Scan
) -> str | None:
    if heading is None:
        return None
    for index, group in enumerate(scan.groups):
        if group.new is heading and index not in applied:
            return group.old_text
    return _heading(heading) or None


def _parse_section(
    item: _SectionElement, key: SectionKey, scan: _Scan, unknown: Counter[str]
) -> list[ParsedSection]:
    section = item.element
    num = section.find("a:num", _NS)
    label = _collapse(num.text or "") if num is not None else ""
    heading = section.find("a:heading", _NS)
    index = {group.new: (i, group) for i, group in enumerate(scan.groups)}
    earlier = {
        group.old: (i, group) for i, group in enumerate(scan.groups) if group.old is not None
    }
    wordings: list[ParsedSection] = []
    for condition, applied in _wording_sets(scan.groups):
        render = _Render(applied=applied, groups=index, earlier=earlier, unknown=unknown)
        subsections: list[str] = []
        for child in section:
            name = _local(child)
            if name == "subsection":
                if render.shown(child):
                    subsections.append(render.subsection(child))
            elif name == "content":
                subsections.append("\n".join(render.lines(child)))
            elif name == "heading":
                if render.shown(child):
                    render.note_version(child)
            elif name not in _SECTION_PARTS:
                unknown[name] += 1
                subsections.append(render.inline(child))
        text = [s for s in subsections if s]
        repealed = bool(text) and heading is None and _REPEALED.match(text[0]) is not None
        own = item.condition or _Condition()
        unread = (
            (condition.unread and bool(applied))
            or (item.condition is not None and own.unread)
            or item.unread
            or bool(scan.unread)
            or _overlapping(scan.groups)
            # A temporary part of a section that only takes effect later.
            or bool(condition.temporary and own.pending_from)
        )
        pending = max(
            (d for d in (own.pending_from, condition.pending_from) if d is not None), default=None
        )
        temporary = condition.temporary or own.temporary
        wordings.append(
            ParsedSection(
                key=key,
                label=label,
                eid=section.get("eId") or "",
                original_version=_version(section) or ORIGINAL_VERSION,
                part_versions=frozenset(render.versions),
                chapter_label=item.chapter.label,
                chapter_heading=item.chapter.heading,
                heading=_heading_text(heading, applied, scan),
                subsections=tuple(text),
                refs=tuple(render.refs),
                notes=tuple([*item.chapter.notes, *scan.notes, *item.notes]),
                pending_from=None if temporary else pending,
                temporary_from=temporary[0] if temporary else None,
                temporary_to=temporary[1] if temporary else None,
                validity_unread=unread,
                repealed=repealed,
            )
        )
    return wordings


# --- The provisions: chapters, parts and the notes between sections ------------------------------


@dataclass
class _Provisions:
    sections: list[_SectionElement] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)
    unknown: Counter[str] = field(default_factory=Counter)


def _chapter_of(chapter: etree._Element) -> _Chapter:
    num = chapter.find("a:num", _NS)
    heading = chapter.find("a:heading", _NS)
    heading_text = _heading(heading) if heading is not None else None
    notes: list[str] = []
    # A chapter heading dated by a note keeps its earlier wording; the note stays on the
    # chapter's sections (Notes, task 5.3).
    for index, child in enumerate(chapter):
        if child is heading and index + 1 < len(chapter) and _is_note(chapter[index + 1]):
            note = _text(chapter[index + 1])
            notes.append(note)
            if _NAMED_HEADING.search(note):
                earlier = _EARLIER.split(note, maxsplit=1)
                heading_text = (earlier[1].strip() or None) if len(earlier) == 2 else None
    return _Chapter(
        label=_collapse(num.text or "") if num is not None else None,
        heading=heading_text or None,
        notes=tuple(notes),
    )


def _repeal_condition(section: etree._Element) -> tuple[_Condition | None, bool]:
    """A repeal marker's date and whether "Aiempi sanamuoto" follows, read from its own text."""
    if section.find("a:heading", _NS) is not None:
        return None, False
    text = _text(section)
    num = section.find("a:num", _NS)
    marker = text.removeprefix(_text(num)).strip() if num is not None else text
    if _REPEALED.match(marker) is None:
        return None, False
    has_earlier = _EARLIER.search(marker) is not None
    condition = _condition(marker) if has_earlier or _TAKES_EFFECT.search(marker) else None
    return condition, has_earlier


def _walk(container: etree._Element, chapter: _Chapter, provisions: _Provisions) -> None:
    children = [child for child in container if isinstance(child.tag, str)]
    for index, child in enumerate(children):
        name = _local(child)
        if name in {"chapter", "part"}:
            inner = _chapter_of(child) if name == "chapter" else chapter
            _walk(child, inner, provisions)
        elif name == "section":
            item = _SectionElement(element=child, chapter=chapter)
            condition, has_earlier = _repeal_condition(child)
            if condition is not None:
                item.condition = condition
                following = children[index + 1] if index + 1 < len(children) else None
                no_earlier = has_earlier and (following is None or _local(following) != "section")
                if no_earlier or condition.unread:
                    provisions.unread.append(_text(child))
                    item.unread = no_earlier or item.unread
            provisions.sections.append(item)
        elif _is_note(child):
            _section_note(children, index, provisions)
        elif name not in {"num", "heading"}:
            provisions.unknown[name] += 1


def _section_note(children: Sequence[etree._Element], index: int, provisions: _Provisions) -> None:
    """A note between sections: dates the section right before it, or is a plain note on the
    nearest section before it."""
    note = _text(children[index])
    owner = index - 1
    while owner >= 0 and _is_note(children[owner]):
        owner -= 1
    if owner < 0 or _local(children[owner]) != "section":
        owned_by_heading = owner >= 0 and _local(children[owner]) == "heading"
        if _is_validity_note(note) and not (owned_by_heading and _NAMED_HEADING.search(note)):
            provisions.unread.append(note)
        return
    item = provisions.sections[-1]
    item.notes.append(note)
    if not _is_validity_note(note):
        return
    following = children[index + 1] if index + 1 < len(children) else None
    if (
        owner != index - 1
        or not _names(note, children, index - 1, set())
        or (_EARLIER.search(note) and (following is None or _local(following) != "section"))
    ):
        provisions.unread.append(note)
        item.unread = True
        return
    item.condition = _condition(note)
    if item.condition.unread:
        provisions.unread.append(note)


def _keys(sections: Sequence[_SectionElement]) -> tuple[list[SectionKey], bool]:
    """Section keys, prefixed by chapter when the same number appears in two chapters."""
    numbers: list[tuple[str | None, str]] = []
    for item in sections:
        num = item.element.find("a:num", _NS)
        if num is None:
            raise AknParseError(f"section without a number: {item.element.get('eId')!r}")
        chapter = chapter_number(item.chapter.label) if item.chapter.label else None
        try:
            numbers.append((chapter, section_key(_collapse(num.text or ""))))
        except ValueError as error:
            raise AknParseError(str(error)) from error
    chapters_of: dict[str, set[str | None]] = {}
    for chapter, number in numbers:
        chapters_of.setdefault(number, set()).add(chapter)
    # A section moved to another chapter by a pending amendment would also show one number in
    # two chapters and switch the act to chapter keys; none of the corpus acts does.
    restarts = any(len(chapters) > 1 for chapters in chapters_of.values())
    if not restarts:
        return [number for _, number in numbers], False
    return [f"{chapter}:{number}" for chapter, number in numbers], True


# --- Metadata ------------------------------------------------------------------------------------


def _statute_id(root: etree._Element) -> StatuteId:
    uri = root.find("a:act/a:meta/a:identification/a:FRBRWork/a:FRBRuri", _NS)
    match = _WORK_URI.match(uri.get("value") or "") if uri is not None else None
    if match is None:
        raise AknParseError("no consolidated statute URI in FRBRWork")
    return f"{int(match[2])}/{match[1]}"


def _href_statute(ref: etree._Element | None) -> StatuteId | None:
    if ref is None:
        return None
    match = _ACT_HREF.match(ref.get("href") or "")
    if match is not None:
        return f"{int(match[2])}/{match[1]}"
    try:
        return parse_statute_id(_text(ref))
    except ValueError:
        return None


def _optional_text(element: etree._Element | None) -> str | None:
    if element is None:
        return None
    return _text(element) or None


def _amendments(proprietary: etree._Element) -> tuple[Amendment, ...]:
    amendments = []
    for reference in proprietary.iterfind("f:amendedBy/f:statuteReference", _NS):
        statute_id = _href_statute(reference.find("f:ref", _NS))
        if statute_id is None:
            raise AknParseError(f"amending act without an id: {_text(reference)!r}")
        in_force = reference.find("f:inForce", _NS)
        start = in_force.find("f:dateEntryIntoForce", _NS) if in_force is not None else None
        end = in_force.find("f:dateInForceEnd", _NS) if in_force is not None else None
        amendments.append(
            Amendment(
                statute_id=statute_id,
                version_number=version_number_of(statute_id),
                entry_into_force=_date(start.get("date")) if start is not None else None,
                in_force_until=_date(end.get("date")) if end is not None else None,
                entry_into_force_note=_optional_text(
                    in_force.find("f:noteEditorial", _NS) if in_force is not None else None
                ),
                note=_optional_text(reference.find("f:noteEditorial", _NS)),
            )
        )
    return tuple(amendments)


def _repeals(proprietary: etree._Element) -> tuple[StatuteId, ...]:
    repealed = (
        _href_statute(reference.find("f:ref", _NS))
        for reference in proprietary.iterfind("f:repeals/f:statuteReference", _NS)
    )
    return tuple(statute_id for statute_id in repealed if statute_id is not None)


def _load(xml: bytes) -> etree._Element:
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        remove_comments=True,
        remove_pis=True,
        huge_tree=False,
    )
    try:
        root = etree.fromstring(xml, parser)
    except etree.XMLSyntaxError as error:
        raise AknParseError(f"not well-formed XML: {error}") from error
    if root.getroottree().docinfo.doctype:
        raise AknParseError("a DOCTYPE is not accepted")
    if not _is_akn(root, "akomaNtoso") or root.find("a:act", _NS) is None:
        raise AknParseError("not an Akoma Ntoso act")
    return root


def _required(root: etree._Element, path: str) -> etree._Element:
    found = root.find(path, _NS)
    if found is None:
        raise AknParseError(f"missing {path}")
    return found


def parse_statute(xml: bytes) -> ParsedStatute:
    """Parse one consolidated version of one statute in one language."""
    try:
        return _parse(xml)
    except AknParseError:
        raise
    except ValueError as error:
        raise AknParseError(str(error)) from error


def _parse(xml: bytes) -> ParsedStatute:
    if not xml.strip():
        raise AknParseError("empty document")
    root = _load(xml)
    act = _required(root, "a:act")
    expression = _required(act, "a:meta/a:identification/a:FRBRExpression")
    proprietary = _required(act, "a:meta/a:proprietary")
    consolidated = expression.find("a:FRBRdate[@name='dateConsolidated']", _NS)
    statute_in_force = proprietary.find("f:inForce", _NS)
    entry = (
        statute_in_force.find("f:dateEntryIntoForce", _NS) if statute_in_force is not None else None
    )
    provisions = _Provisions()
    wrapper = act.find("a:body/a:hcontainer[@name='statuteProvisionsWrapper']", _NS)
    if wrapper is None:
        raise AknParseError("no statute provisions in the body")
    _walk(wrapper, _Chapter(label=None, heading=None), provisions)
    keys, by_chapter = _keys(provisions.sections)
    in_sections: Counter[str] = Counter()
    sections: list[ParsedSection] = []
    for item, key in zip(provisions.sections, keys, strict=True):
        scan = _section_groups(item.element)
        provisions.unread.extend(scan.unread)
        sections.extend(_parse_section(item, key, scan, in_sections))
    return ParsedStatute(
        statute_id=_statute_id(root),
        title=_text(_required(act, "a:preface//a:docTitle")),
        language=Language(_required(expression, "a:FRBRlanguage").get("language", "")),
        version_number=_required(expression, "a:FRBRversionNumber").get("value") or "",
        date_consolidated=_date(consolidated.get("date")) if consolidated is not None else None,
        entry_into_force=_date(entry.get("date")) if entry is not None else None,
        entry_into_force_note=_optional_text(
            statute_in_force.find("f:noteEditorial", _NS) if statute_in_force is not None else None
        ),
        amended_by=_amendments(proprietary),
        repeals=_repeals(proprietary),
        numbered_by_chapter=by_chapter,
        sections=tuple(sections),
        unknown_in_sections=dict(in_sections),
        unknown_outside_sections=dict(provisions.unknown),
        unread_notes=tuple(provisions.unread),
    )
