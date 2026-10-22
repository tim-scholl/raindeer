"""Reminder email templates (ADR-0019): the kind, the due date, the days left and the app link,
and nothing else; the same keys in every locale."""

import re
from datetime import date
from itertools import product
from pathlib import Path

import pytest
import yaml

from raindeer.domain.kinds import DeadlineKind, Locale, ObligationKind
from raindeer.notifications.templates import (
    TEMPLATES_DIR,
    ReminderKind,
    TemplateError,
    load_templates,
    render_reminder,
)

APP_URL = "http://localhost:3100"
LEAD_DAYS = [14, 7, 3, 1]
KINDS: list[ReminderKind] = [*DeadlineKind, *ObligationKind]
DUE = date(2026, 11, 2)
# Formatted as each locale writes it.
DUE_SHOWN = {Locale.FI: "2.11.2026", Locale.SV: "2.11.2026", Locale.EN: "2 November 2026"}
# Authorities, benefits, amounts and other case details that must never appear (ADR-0019).
FORBIDDEN = re.compile(
    r"kela|te-|työllisyys|verohallinto|vero|tulorekisteri|inkomstregistret|incomes register|"
    r"yleistuki|asumistuki|toimeentulotuki|bostadsbidrag|utkomststöd|housing allowance|"
    r"social assistance|€|eur\b|euro|aino|eero|testi",
    re.IGNORECASE,
)


def _shown_values(locale: Locale, kind: ReminderKind, days: int) -> list[str]:
    templates = load_templates()[locale]
    return [
        templates.kind_name(kind),
        DUE_SHOWN[locale],
        templates.days_left(days),
        APP_URL,
    ]


@pytest.mark.parametrize(("locale", "kind", "days"), list(product(Locale, KINDS, LEAD_DAYS)))
def test_an_email_holds_only_the_kind_date_days_and_link(
    locale: Locale, kind: ReminderKind, days: int
) -> None:
    email = render_reminder(locale, kind, DUE, days, APP_URL)

    text = f"{email.subject}\n{email.body}"
    for value in _shown_values(locale, kind, days):
        assert value in text
        text = text.replace(value, "")
    # What is left is the template's own wording: no other number, address or placeholder.
    assert not re.search(r"\d", text), text
    assert "$" not in text and "{" not in text
    assert "@" not in text and "http" not in text
    assert not FORBIDDEN.search(text), FORBIDDEN.search(text)
    assert "\n" not in email.subject
    assert email.body.endswith("\n")


@pytest.mark.parametrize("locale", list(Locale))
def test_days_left_is_singular_for_one_day(locale: Locale) -> None:
    templates = load_templates()[locale]

    one, seven = templates.days_left(1), templates.days_left(7)

    assert one.startswith("1 ") and seven.startswith("7 ")
    assert one[2:] != seven[2:]


def test_every_locale_names_every_kind_and_nothing_else() -> None:
    templates = load_templates()

    assert set(templates) == set(Locale)
    for locale_templates in templates.values():
        assert set(locale_templates.deadlines) == set(DeadlineKind)
        assert set(locale_templates.obligations) == set(ObligationKind)


def test_the_locale_files_have_the_same_keys() -> None:
    # Only English writes the month as a word.
    keys = {
        path.stem: _keys(yaml.safe_load(path.read_text(encoding="utf-8"))) - {"month_names"}
        for path in TEMPLATES_DIR.glob("*.yaml")
    }

    assert set(keys) == {locale.value for locale in Locale}
    assert len({frozenset(k) for k in keys.values()}) == 1


def _keys(tree: dict[str, object], prefix: str = "") -> set[str]:
    found: set[str] = set()
    for key, value in tree.items():
        found.add(prefix + key)
        if isinstance(value, dict):
            found |= _keys(value, f"{prefix}{key}.")
    return found


def test_a_lead_time_under_one_day_is_refused() -> None:
    with pytest.raises(ValueError):
        render_reminder(Locale.FI, DeadlineKind.APPEAL, DUE, 0, APP_URL)


def _write_locales(directory: Path, edit: dict[str, object]) -> None:
    for locale in Locale:
        tree = yaml.safe_load((TEMPLATES_DIR / f"{locale}.yaml").read_text(encoding="utf-8"))
        if locale is Locale.FI:
            tree.update(edit)
        (directory / f"{locale}.yaml").write_text(yaml.safe_dump(tree), encoding="utf-8")


@pytest.mark.parametrize(
    "edit",
    [
        {"subject": "Muistutus $kind $name"},
        {"body": "Hei $user, $kind $due $days $app_url"},
        {"subject": "Muistutus ${amount}"},
        {"days_left": {"one": "1 päivä", "other": "$count päivää $benefit"}},
        {"deadlines": {"appeal": "Valitus"}},
        {"obligations": {"job_applications": "Haut", "income_reporting": "Tulot", "other": "$x"}},
        {"date": "$day.$month.$year $weekday"},
        {"subject": "Muistutus\n$kind"},
    ],
)
def test_a_template_with_another_value_or_a_missing_kind_is_refused(
    tmp_path: Path, edit: dict[str, object]
) -> None:
    _write_locales(tmp_path, edit)

    with pytest.raises(TemplateError):
        load_templates(tmp_path)
