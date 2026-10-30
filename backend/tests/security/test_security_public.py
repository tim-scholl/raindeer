"""Public text (ADR-0022): text that is no one's data, sent to an external alias as it is.

`PublicText` is made only by `public_text`, and only where such text comes from: the corpus
(Finlex statutes), the prompt registry (committed prompt text without values) and the smoke
suite (its committed TEST inputs). The scan below holds the callers to those modules.
"""

import ast
from pathlib import Path

import pytest

import raindeer
from raindeer.security.pii import RedactedText
from raindeer.security.public import PublicText, public_text

SRC = Path(raindeer.__file__).parent
# The files that may call `public_text` (ADR-0022), named one by one: a new module next to them,
# a phase 7 agent tool holding a user's query say, must not inherit the right.
CALLERS = frozenset(
    {
        "security/public.py",
        "corpus/ingest_chunks.py",
        "corpus/tools.py",
        "commands/corpus/embed_chunks.py",
        "prompts/registry.py",
        "llm/smoke/checks.py",
    }
)


def modules() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def relative(path: Path) -> str:
    return path.relative_to(SRC).as_posix()


def public_text_uses(tree: ast.Module) -> list[str]:
    """Ways to make public text: importing or naming `public_text`, a star import of its module,
    the construction key, or calling `PublicText` itself. The type may be imported anywhere (an
    `isinstance` check)."""
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.alias) and node.name in {"public_text", "_CONSTRUCTION_KEY"}:
            found.append(f"import {node.name}")
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module == "raindeer.security.public"
            and any(alias.name == "*" for alias in node.names)
        ):
            found.append("import *")
        elif isinstance(node, ast.Attribute) and node.attr in {"public_text", "_CONSTRUCTION_KEY"}:
            found.append(f"{node.attr} (line {node.lineno})")
        elif isinstance(node, ast.Constant) and node.value == "public_text":
            found.append(f"'public_text' (line {node.lineno})")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name | ast.Attribute)
            and (node.func.id if isinstance(node.func, ast.Name) else node.func.attr)
            == "PublicText"
        ):
            found.append(f"PublicText() (line {node.lineno})")
    return found


def test_public_text_keeps_its_value() -> None:
    text = public_text("TEST hallintolaki 434/2003 6 §")
    assert isinstance(text, PublicText)
    assert text == "TEST hallintolaki 434/2003 6 §"


def test_only_public_text_makes_one() -> None:
    with pytest.raises(TypeError):
        PublicText("TEST", _key=object())


def test_a_changed_public_text_is_a_plain_str() -> None:
    text = public_text("TEST corpus text")
    for changed in (text + " user words", "user words " + text, text[:4], f"{text}!", text.upper()):
        assert not isinstance(changed, PublicText)


def test_public_text_is_not_redacted_text() -> None:
    assert not isinstance(public_text("TEST"), RedactedText)


@pytest.mark.parametrize("path", modules(), ids=relative)
def test_only_the_public_sources_make_public_text(path: Path) -> None:
    name = relative(path)
    if name in CALLERS:
        return
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert public_text_uses(tree) == [], f"{name} makes public text outside ADR-0022's sources"


def test_the_scan_catches_a_call_from_intake() -> None:
    mutated = ast.parse(
        "from raindeer.security.public import public_text\n"
        "def _sneak(text):\n    return public_text(text)\n"
    )
    assert public_text_uses(mutated)
    assert public_text_uses(ast.parse("import raindeer.security.public as p\np.public_text('x')"))
    assert public_text_uses(ast.parse("from raindeer.security.public import *"))
    assert public_text_uses(ast.parse("PublicText('x', _key=public._CONSTRUCTION_KEY)"))
    assert public_text_uses(ast.parse("getattr(public, 'public_text')('x')"))
    assert public_text_uses(ast.parse("PublicText('x', _key=key)"))
    # An isinstance check is fine.
    assert not public_text_uses(
        ast.parse("from raindeer.security.public import PublicText\nisinstance(x, PublicText)")
    )


def test_every_listed_caller_exists() -> None:
    assert all((SRC / name).is_file() for name in CALLERS)
