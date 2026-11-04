"""A draft's body: its spec's template with the fields and the resolved slots in place (task 7.10,
ADR-0025). Pure; every command that changes a field renders the body again, so no edit leaves it
stale and no model writes it.

Placeholders are filled in the letter's language: `{recipient}` with the recipient's name (the
chosen one when the spec has a recipient choice), `{benefit_name}` with the source decision's
benefit, a choice with its code's words, a slot with its value, and a text field as written. An
empty optional field drops its line, which the loader keeps alone on its line, and one blank line
next to it, so no gap is left. An empty required field leaves its place empty.
"""

from collections.abc import Callable, Mapping
from datetime import date
from types import MappingProxyType
from typing import Final

from pydantic import JsonValue

from raindeer.domain.drafts import DraftFieldKind
from raindeer.domain.kinds import BenefitCode, Locale
from raindeer.domain.models import Decision
from raindeer.drafts.catalog import BENEFIT_NAME, PLACEHOLDER, RECIPIENT, DraftSpec

# Each draft slot and how it is read from the source decision; a test holds it to DRAFT_SLOTS.
_SLOT_VALUES: Final[Mapping[str, Callable[[Decision], date | None]]] = MappingProxyType(
    {"decision.decision_date": lambda decision: decision.decision_date}
)


def draft_slots(decision: Decision) -> dict[str, date]:
    """The draft slots the decision holds a value for."""
    values = {name: read(decision) for name, read in _SLOT_VALUES.items()}
    return {name: value for name, value in values.items() if value is not None}


def _date(value: date) -> str:
    # Finnish and Swedish letters in Finland both write 28.9.2026.
    return f"{value.day}.{value.month}.{value.year}"


def _text(fields: Mapping[str, JsonValue], name: str) -> str:
    value = fields.get(name, "")
    if not isinstance(value, str):
        raise TypeError("a draft field holds something other than text")
    return value


def _values(
    spec: DraftSpec,
    language: Locale,
    fields: Mapping[str, JsonValue],
    slots: Mapping[str, date],
    benefit: BenefitCode | None,
) -> dict[str, str]:
    """Each placeholder's text in the letter."""
    values: dict[str, str] = {}
    for field in spec.fields:
        text = _text(fields, field.name)
        if field.kind is DraftFieldKind.SLOT:
            assert field.slot is not None
            if field.slot not in slots:
                raise ValueError(f"the slot {field.slot} isn't resolved")
            values[field.name] = _date(slots[field.slot])
        elif field.kind is DraftFieldKind.CHOICE and text:
            if field.name == RECIPIENT:
                (chosen,) = (r for r in spec.recipients if r.code == text)
                values[field.name] = chosen.name[language]
            else:
                assert field.codes is not None
                values[field.name] = field.codes[text][language]
        else:
            values[field.name] = text
    if RECIPIENT not in values:
        # The fixed recipient: the loader allows only one without a choice.
        values[RECIPIENT] = spec.recipients[0].name[language]
    if spec.benefit_names:
        if benefit is None or benefit not in spec.benefit_names:
            raise ValueError("the letter needs the source decision's benefit")
        values[BENEFIT_NAME] = spec.benefit_names[benefit][language]
    return values


def render_body(
    spec: DraftSpec,
    language: Locale,
    fields: Mapping[str, JsonValue],
    slots: Mapping[str, date],
    benefit: BenefitCode | None,
) -> str:
    """The letter in `language` with the stored `fields`, the source's resolved `slots` and the
    source decision's `benefit` (None: the draft has no source decision)."""
    if language not in spec.templates:
        raise ValueError(f"the spec has no template in the language {language}")
    values = _values(spec, language, fields, slots, benefit)
    optional = {f"{{{f.name}}}": f.name for f in spec.fields if not f.required}
    lines: list[str] = []
    drop_blank = False
    for line in spec.templates[language].splitlines():
        name = optional.get(line)
        if name is not None and not values[name]:
            # Between two blank lines, one of them goes with the line.
            drop_blank = bool(lines) and lines[-1] == ""
            continue
        if drop_blank and line == "":
            drop_blank = False
            continue
        drop_blank = False
        lines.append(PLACEHOLDER.sub(lambda match: values[match.group(1)], line))
    return "\n".join(lines) + "\n"
