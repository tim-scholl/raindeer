"""The chat panel's texts cover what the chat sends (task 7.13): a `chat.tool` branch for every
tool the chat agent or the What if assistant (task 11.7) is offered and no other, and a
`chat.referral` branch for every catalog code, in each locale. Otherwise the panel would show the
`other` text for a tool or a referral it knows. A catalog citation of a referral is labelled
with its organisation (`provenance.catalog`, A.3)."""

import json
import re
from pathlib import Path

import pytest

from agents.agent_support import unused_services
from raindeer.agents.chat import chat_tools
from raindeer.agents.referrals import load_referrals
from raindeer.agents.tools import SCENARIO_TOOLS
from raindeer.domain.kinds import Locale

MESSAGES = Path(__file__).resolve().parents[3] / "frontend" / "src" / "messages"
# An ICU select's branch names: `{name, select, a {...} b {...} other {...}}`.
_BRANCH = re.compile(r"(?:^|\} )([a-z_]+) \{")


def _branches(locale: Locale, key: str, file: str = "chat") -> set[str]:
    texts = json.loads((MESSAGES / locale.value / f"{file}.json").read_text(encoding="utf-8"))
    message: str = texts[key]
    body = message.split(", select, ", 1)[1]
    return set(_BRANCH.findall(body)) - {"other"}


@pytest.mark.parametrize("locale", list(Locale))
def test_every_chat_tool_has_a_text(locale: Locale) -> None:
    offered = {tool.name for tool in (*chat_tools(unused_services()), *SCENARIO_TOOLS)}
    assert _branches(locale, "tool") == offered


@pytest.mark.parametrize("locale", list(Locale))
def test_every_referral_has_a_text(locale: Locale) -> None:
    assert load_referrals().codes() <= _branches(locale, "referral")


@pytest.mark.parametrize("locale", list(Locale))
def test_every_referral_has_a_catalog_label(locale: Locale) -> None:
    """Each referral's label is its organisation's name in the catalog, word for word."""
    texts = json.loads((MESSAGES / locale.value / "provenance.json").read_text(encoding="utf-8"))
    referrals = load_referrals()
    assert _branches(locale, "catalog", file="provenance") == referrals.codes()
    for code in referrals.codes():
        name = referrals.get(code).organisation[locale]
        assert f"{code} {{{name}}}" in texts["catalog"]
