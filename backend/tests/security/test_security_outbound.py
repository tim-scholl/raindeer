"""Outbound text (ADR-0023): a message joined from public and redacted parts.

`OutboundText` is made only by `outbound_text`, from `PublicText`, `RedactedText` and other
`OutboundText` parts, and only in `raindeer.agents`. The scan below holds the callers there.
"""

import ast
from pathlib import Path

import pytest

import raindeer
from raindeer.security.outbound import OutboundText, outbound_text
from raindeer.security.pii import RedactedText, redact
from raindeer.security.public import PublicText, public_text

SRC = Path(raindeer.__file__).parent
# Agents build their messages from parts; nothing else may (ADR-0023).
CALLER_PACKAGE = "agents/"
DEFINING_MODULE = "security/outbound.py"


def modules() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def relative(path: Path) -> str:
    return path.relative_to(SRC).as_posix()


def outbound_text_uses(tree: ast.Module) -> list[str]:
    """Ways to make outbound text: importing or naming `outbound_text`, a star import of its
    module, or calling `OutboundText` itself. The type may be imported anywhere."""
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.alias) and node.name == "outbound_text":
            found.append("import outbound_text")
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module == "raindeer.security.outbound"
            and any(alias.name == "*" for alias in node.names)
        ):
            found.append("import *")
        elif isinstance(node, ast.Attribute) and node.attr == "outbound_text":
            found.append(f"outbound_text (line {node.lineno})")
        elif isinstance(node, ast.Constant) and node.value == "outbound_text":
            found.append(f"'outbound_text' (line {node.lineno})")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name | ast.Attribute)
            and (node.func.id if isinstance(node.func, ast.Name) else node.func.attr)
            == "OutboundText"
        ):
            found.append(f"OutboundText() (line {node.lineno})")
    return found


def test_outbound_text_joins_its_parts_in_order() -> None:
    words = redact("TEST user words")
    text = outbound_text(public_text("TEST statute: "), words)
    assert isinstance(text, OutboundText)
    assert text == "TEST statute: " + words


def test_an_outbound_part_may_be_joined_again() -> None:
    words = redact(" TEST b")
    inner = outbound_text(public_text("TEST a"), words)
    assert outbound_text(inner, public_text(" TEST c")) == "TEST a" + words + " TEST c"


@pytest.mark.parametrize("part", ["TEST plain", public_text("TEST") + " changed"])
def test_a_plain_str_part_is_refused(part: str) -> None:
    with pytest.raises(TypeError, match="part 2 is neither public nor redacted"):
        outbound_text(public_text("TEST"), part)  # type: ignore[arg-type]


def test_only_outbound_text_makes_one() -> None:
    with pytest.raises(TypeError):
        OutboundText("TEST", _key=object())


def test_a_changed_outbound_text_is_a_plain_str() -> None:
    text = outbound_text(public_text("TEST corpus"), redact(" TEST user"))
    for changed in (text + " more", "more " + text, text[:4], f"{text}!", text.upper()):
        assert not isinstance(changed, OutboundText)


def test_outbound_text_is_neither_public_nor_redacted() -> None:
    text = outbound_text(public_text("TEST"))
    assert not isinstance(text, PublicText | RedactedText)


@pytest.mark.parametrize("path", modules(), ids=relative)
def test_only_the_agents_make_outbound_text(path: Path) -> None:
    name = relative(path)
    if name.startswith(CALLER_PACKAGE) or name == DEFINING_MODULE:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert outbound_text_uses(tree) == [], f"{name} makes outbound text outside raindeer.agents"


def test_the_scan_catches_a_call_from_intake() -> None:
    assert outbound_text_uses(
        ast.parse("from raindeer.security.outbound import outbound_text\noutbound_text(x)")
    )
    assert outbound_text_uses(
        ast.parse("import raindeer.security.outbound as o\no.outbound_text()")
    )
    assert outbound_text_uses(ast.parse("from raindeer.security.outbound import *"))
    assert outbound_text_uses(ast.parse("getattr(o, 'outbound_text')(x)"))
    assert outbound_text_uses(ast.parse("OutboundText('x', _key=key)"))
    assert not outbound_text_uses(
        ast.parse(
            "from raindeer.security.outbound import OutboundText\nisinstance(x, OutboundText)"
        )
    )
