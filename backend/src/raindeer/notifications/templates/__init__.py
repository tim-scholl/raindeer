"""Reminder email templates per locale (ADR-0019), from fixed strings in `{locale}.yaml`.

An email holds the kind of deadline or obligation, its due date, the days left and the link to
the app, nothing else: the renderer takes no other value, and the loader refuses a template with
any other placeholder. These are backend strings, not the frontend i18n files; their wording is
part of the owner review.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from string import Template
from types import MappingProxyType
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from raindeer.domain.kinds import DeadlineKind, Locale, ObligationKind

TEMPLATES_DIR = Path(__file__).parent

ReminderKind = DeadlineKind | ObligationKind

_MESSAGE_FIELDS = frozenset({"kind", "due", "days", "app_url"})
_DATE_FIELDS = frozenset({"day", "month", "year", "month_name"})


class TemplateError(ValueError):
    """A template file is missing, malformed or uses a value it may not hold."""


def _template(text: str, allowed: frozenset[str], where: str) -> Template:
    template = Template(text)
    if not template.is_valid():
        raise TemplateError(f"{where}: malformed placeholder")
    unknown = set(template.get_identifiers()) - allowed
    if unknown:
        raise TemplateError(f"{where}: placeholders {sorted(unknown)} aren't allowed")
    return template


def _literal(text: str, where: str) -> str:
    _template(text, frozenset(), where)
    return text


class _DaysLeftFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    one: str
    other: str


class _LocaleFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: str
    body: str
    date: str
    month_names: tuple[str, ...] | None = None
    days_left: _DaysLeftFile
    deadlines: dict[DeadlineKind, str]
    obligations: dict[ObligationKind, str]


@dataclass(frozen=True, slots=True)
class ReminderEmail:
    subject: str
    body: str


@dataclass(frozen=True, slots=True)
class LocaleTemplates:
    subject: Template
    body: Template
    date_format: Template
    month_names: tuple[str, ...] | None
    days_one: str
    days_other: Template
    deadlines: Mapping[DeadlineKind, str]
    obligations: Mapping[ObligationKind, str]

    @classmethod
    def read(cls, path: Path) -> Self:
        where = path.name
        try:
            raw = _LocaleFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (OSError, yaml.YAMLError, ValidationError) as error:
            raise TemplateError(f"{where}: {error}") from error
        if "\n" in raw.subject:
            raise TemplateError(f"{where}: the subject is one line")
        missing_deadlines = set(DeadlineKind) - set(raw.deadlines)
        missing_obligations = set(ObligationKind) - set(raw.obligations)
        if missing_deadlines or missing_obligations:
            missing = sorted(missing_deadlines) + sorted(missing_obligations)
            raise TemplateError(f"{where}: no wording for {missing}")
        body = _template(raw.body, _MESSAGE_FIELDS, f"{where} body")
        absent = _MESSAGE_FIELDS - set(body.get_identifiers())
        if absent:
            raise TemplateError(f"{where} body: must show {sorted(absent)}")
        date_template = _template(raw.date, _DATE_FIELDS, f"{where} date")
        if "month_name" in date_template.get_identifiers() and (
            raw.month_names is None or len(raw.month_names) != 12
        ):
            raise TemplateError(f"{where}: $month_name needs twelve month_names")
        return cls(
            subject=_template(raw.subject, _MESSAGE_FIELDS, f"{where} subject"),
            body=body,
            date_format=date_template,
            month_names=raw.month_names,
            days_one=_literal(raw.days_left.one, f"{where} days_left.one"),
            days_other=_template(raw.days_left.other, frozenset({"count"}), f"{where} days_left"),
            deadlines=MappingProxyType(
                {k: _literal(v, f"{where} deadlines.{k}") for k, v in raw.deadlines.items()}
            ),
            obligations=MappingProxyType(
                {k: _literal(v, f"{where} obligations.{k}") for k, v in raw.obligations.items()}
            ),
        )

    def kind_name(self, kind: ReminderKind) -> str:
        # Both enums have `other`, and StrEnum members with equal values are equal keys.
        if isinstance(kind, DeadlineKind):
            return self.deadlines[kind]
        return self.obligations[kind]

    def days_left(self, days: int) -> str:
        if days < 1:
            raise ValueError("a reminder is sent one day or more before the due date")
        return self.days_one if days == 1 else self.days_other.substitute(count=days)

    def due(self, day: date) -> str:
        month_name = self.month_names[day.month - 1] if self.month_names else ""
        return self.date_format.substitute(
            day=day.day, month=day.month, year=day.year, month_name=month_name
        )


@lru_cache
def load_templates(directory: Path = TEMPLATES_DIR) -> Mapping[Locale, LocaleTemplates]:
    """Every locale's templates; raises `TemplateError` for a missing or invalid file."""
    return MappingProxyType(
        {locale: LocaleTemplates.read(directory / f"{locale}.yaml") for locale in Locale}
    )


def render_reminder(
    locale: Locale, kind: ReminderKind, due: date, days_left: int, app_url: str
) -> ReminderEmail:
    templates = load_templates()[locale]
    values = {
        "kind": templates.kind_name(kind),
        "due": templates.due(due),
        "days": templates.days_left(days_left),
        "app_url": app_url,
    }
    return ReminderEmail(
        subject=templates.subject.substitute(values), body=templates.body.substitute(values)
    )
