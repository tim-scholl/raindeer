"""Loading and rendering versioned prompt files (ADR-0014)."""

from pathlib import Path

import pytest

from raindeer.llm.aliases import Alias
from raindeer.llm.types import CallContext, Message
from raindeer.prompts.registry import (
    PromptFormatError,
    PromptNotFoundError,
    PromptRenderError,
    TextFormat,
    load,
    load_file,
    load_format,
)
from raindeer.security.public import PublicText

RENT_PROMPT = """\
role: extract
system: |
  Extract the monthly rent from a TEST lease. Answer as {{"amount_cents": int}}.
user: |
  Lease text:
  {lease_text}
  Landlord: {landlord}
"""


def write_prompt(root: Path, name: str, version: str, text: str) -> Path:
    path = root / name / f"{version}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def root(tmp_path: Path) -> Path:
    write_prompt(tmp_path, "rent", "v1", RENT_PROMPT)
    return tmp_path


def test_load_and_render(root: Path) -> None:
    prompt = load("rent", "v1", root=root)

    assert prompt.name == "rent"
    assert prompt.version == "v1"
    assert prompt.alias is Alias.EXTRACT
    assert prompt.placeholders == frozenset({"lease_text", "landlord"})
    assert prompt.render(lease_text="TEST: rent 650 euros", landlord="TEST Oy") == [
        Message(
            "system",
            'Extract the monthly rent from a TEST lease. Answer as {"amount_cents": int}.\n',
        ),
        Message("user", "Lease text:\nTEST: rent 650 euros\nLandlord: TEST Oy\n"),
    ]


def test_context_carries_name_and_version(root: Path) -> None:
    prompt = load("rent", "v1", root=root)

    assert prompt.context() == CallContext("rent", "v1")
    assert prompt.context("job-1") == CallContext("rent", "v1", correlation_id="job-1")


def test_temperature_is_unset_unless_the_file_gives_it(root: Path, tmp_path: Path) -> None:
    write_prompt(tmp_path, "cold", "v1", "role: extract\ntemperature: 0\nsystem: S\nuser: U\n")

    assert load("rent", "v1", root=root).temperature is None
    assert load("cold", "v1", root=tmp_path).temperature == 0


def test_missing_placeholder_raises(root: Path) -> None:
    prompt = load("rent", "v1", root=root)

    with pytest.raises(PromptRenderError, match="missing: landlord"):
        prompt.render(lease_text="TEST")


def test_unknown_placeholder_raises(root: Path) -> None:
    prompt = load("rent", "v1", root=root)

    with pytest.raises(PromptRenderError, match="unknown: tenant"):
        prompt.render(lease_text="TEST", landlord="TEST Oy", tenant="TEST")


def test_render_error_names_placeholders_but_not_values(root: Path) -> None:
    prompt = load("rent", "v1", root=root)

    with pytest.raises(PromptRenderError) as excinfo:
        prompt.render(lease_text="SENTINEL-lease", tenant="SENTINEL-tenant")
    assert "SENTINEL" not in str(excinfo.value)


def test_non_string_value_raises(root: Path) -> None:
    prompt = load("rent", "v1", root=root)

    with pytest.raises(PromptRenderError, match="landlord"):
        prompt.render(lease_text="TEST", landlord=650)  # type: ignore[arg-type]


def test_values_containing_braces_render_literally(root: Path) -> None:
    prompt = load("rent", "v1", root=root)

    messages = prompt.render(lease_text="{landlord} {{x}} {", landlord="{lease_text}")

    assert messages[1].content == "Lease text:\n{landlord} {{x}} {\nLandlord: {lease_text}\n"


def test_escaped_braces_around_a_placeholder(tmp_path: Path) -> None:
    write_prompt(tmp_path, "p", "v1", "role: small\nsystem: S\nuser: '{{{name}}} {{name}}'\n")
    prompt = load("p", "v1", root=tmp_path)

    assert prompt.placeholders == frozenset({"name"})
    assert prompt.render(name="x")[1].content == "{x} {name}"


def test_unknown_name_raises(root: Path) -> None:
    with pytest.raises(PromptNotFoundError, match="lease"):
        load("lease", "v1", root=root)


def test_unknown_version_raises(root: Path) -> None:
    with pytest.raises(PromptNotFoundError, match="v2"):
        load("rent", "v2", root=root)


@pytest.mark.parametrize(
    ("name", "version"),
    [("../rent", "v1"), ("rent/../rent", "v1"), ("Rent", "v1"), ("rent", "1"), ("rent", "v0")],
)
def test_invalid_name_or_version_raises(root: Path, name: str, version: str) -> None:
    with pytest.raises(PromptNotFoundError, match="not a valid"):
        load(name, version, root=root)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("role: extract\nsystem: S\nuser: 'a } b'\n", "stray brace"),
        ("role: extract\nsystem: S\nuser: 'a {b c'\n", "stray brace"),
        ("role: extract\nsystem: S\nuser: '{Name}'\n", "stray brace"),
        ("role: extract\nsystem: 'Hi {name}'\nuser: U\n", "system text takes no placeholders"),
        ("role: raindeer-extract\nsystem: S\nuser: U\n", "role"),
        ("role: EXTRACT\nsystem: S\nuser: U\n", "role"),
        ("role: extract\nsystem: S\nuser: U\nalias: x\n", "alias"),
        ("role: extract\nsystem: S\n", "user"),
        ("role: extract\nsystem: ''\nuser: U\n", "system"),
        ("role: extract\nsystem: 5\nuser: U\n", "system"),
        ("- role: extract\n", "mapping"),
        ("role: [extract\n", "not valid YAML"),
        ("role: extract\nsystem: S\nuser: U\ntemperature: hot\n", "temperature"),
        ("role: extract\nsystem: S\nuser: U\ntemperature: -0.5\n", "temperature"),
        ("role: extract\nsystem: S\nuser: U\ntemperature: 2.5\n", "temperature"),
    ],
)
def test_malformed_file_raises(tmp_path: Path, text: str, reason: str) -> None:
    write_prompt(tmp_path, "p", "v1", text)

    with pytest.raises(PromptFormatError, match=reason):
        load("p", "v1", root=tmp_path)


def test_duplicate_key_raises(tmp_path: Path) -> None:
    write_prompt(tmp_path, "p", "v1", "role: extract\nsystem: S\nuser: U1\nuser: U2\n")

    with pytest.raises(PromptFormatError, match="duplicate key 'user'"):
        load("p", "v1", root=tmp_path)


def test_format_error_leaves_out_file_values(tmp_path: Path) -> None:
    write_prompt(tmp_path, "p", "v1", "role: extract\nsystem: S\nuser: U\nextra: SENTINEL\n")
    write_prompt(tmp_path, "q", "v1", "role: extract\nsystem: S\nuser: [SENTINEL\n")

    for name in ("p", "q"):
        with pytest.raises(PromptFormatError) as excinfo:
            load(name, "v1", root=tmp_path)
        assert "SENTINEL" not in str(excinfo.value)


def test_file_that_is_not_utf8_raises(tmp_path: Path) -> None:
    path = write_prompt(tmp_path, "p", "v1", "")
    path.write_bytes(b"role: extract\nsystem: S\nuser: '\xe4'\n")

    with pytest.raises(PromptFormatError, match="UTF-8"):
        load("p", "v1", root=tmp_path)


def test_directory_named_like_a_prompt_file_is_not_a_prompt(tmp_path: Path) -> None:
    (tmp_path / "p" / "v1.yaml").mkdir(parents=True)

    with pytest.raises(PromptNotFoundError):
        load("p", "v1", root=tmp_path)


def test_placeholder_named_self_renders(tmp_path: Path) -> None:
    write_prompt(tmp_path, "p", "v1", "role: small\nsystem: S\nuser: '{self}'\n")

    assert load("p", "v1", root=tmp_path).render(self="x")[1].content == "x"


@pytest.mark.parametrize("alias", list(Alias))
def test_every_alias_has_a_role(tmp_path: Path, alias: Alias) -> None:
    write_prompt(tmp_path, "p", "v1", f"role: {alias.name.lower()}\nsystem: S\nuser: U\n")

    assert load("p", "v1", root=tmp_path).alias is alias


def test_repr_leaves_out_prompt_text(root: Path) -> None:
    prompt = load("rent", "v1", root=root)

    assert "Lease text" not in repr(prompt)
    assert "TEST lease" not in repr(prompt)


# --- Public text (ADR-0022): committed prompt text without values may go to a hosted alias ----


def test_the_system_message_is_public_text(root: Path) -> None:
    system, user = load("rent", "v1", root=root).render(lease_text="TEST", landlord="TEST Oy")

    assert isinstance(system.content, PublicText)
    # Filled with values, which may be a user's: the caller redacts it for a hosted alias.
    assert not isinstance(user.content, PublicText)


def test_a_user_message_without_placeholders_is_public_text(tmp_path: Path) -> None:
    write_prompt(tmp_path, "p", "v1", "role: vision\nsystem: S\nuser: Read the TEST page.\n")
    system, user = load("p", "v1", root=tmp_path).render()

    assert isinstance(system.content, PublicText)
    assert isinstance(user.content, PublicText)


def test_a_rendered_format_is_not_public_text(tmp_path: Path) -> None:
    # A format carries corpus text or a query; the corpus marks its own text (ADR-0022).
    write_prompt(tmp_path, "headed", "v1", HEADED_FORMAT)
    text = load_format("headed", "v1", root=tmp_path).render(title="T", chapter="", text="x")

    assert not isinstance(text, PublicText)


# --- Text formats (ADR-0021): a template without a system text, rendered to one string --------

HEADED_FORMAT = """\
role: embed
template: |-
  {title}
  {chapter}

  {text}
"""


def test_format_loads_and_renders(tmp_path: Path) -> None:
    write_prompt(tmp_path, "headed", "v1", HEADED_FORMAT)
    text_format = load_format("headed", "v1", root=tmp_path)

    assert text_format.alias is Alias.EMBED
    assert text_format.placeholders == frozenset({"title", "chapter", "text"})
    assert text_format.render(title="T", chapter="C", text="a\n\nb") == "T\nC\n\na\n\nb"
    assert text_format.context("run-1") == CallContext("headed", "v1", correlation_id="run-1")


def test_format_leaves_out_a_line_whose_placeholders_are_all_empty(tmp_path: Path) -> None:
    write_prompt(tmp_path, "headed", "v1", HEADED_FORMAT)
    text_format = load_format("headed", "v1", root=tmp_path)

    # The blank line has no placeholder, so it stays.
    assert text_format.render(title="T", chapter="", text="a") == "T\n\na"


def test_format_render_checks_the_values(tmp_path: Path) -> None:
    write_prompt(tmp_path, "headed", "v1", HEADED_FORMAT)
    text_format = load_format("headed", "v1", root=tmp_path)

    with pytest.raises(PromptRenderError, match="missing: chapter"):
        text_format.render(title="T", text="a")
    with pytest.raises(PromptRenderError, match="unknown: extra"):
        text_format.render(title="T", chapter="C", text="a", extra="x")


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("role: embed\ntemplate: ''\n", "template"),
        ("role: embed\ntemplate: 'a } b'\n", "stray brace"),
        ("role: embed\ntemplate: T\nsystem: S\n", "system"),
        ("role: nobody\ntemplate: T\n", "role"),
    ],
)
def test_malformed_format_raises(tmp_path: Path, text: str, reason: str) -> None:
    write_prompt(tmp_path, "f", "v1", text)

    with pytest.raises(PromptFormatError, match=reason):
        load_format("f", "v1", root=tmp_path)


def test_load_file_tells_a_format_from_a_prompt(root: Path) -> None:
    write_prompt(root, "headed", "v1", HEADED_FORMAT)

    assert isinstance(load_file("headed", "v1", root=root), TextFormat)
    assert load_file("rent", "v1", root=root) == load("rent", "v1", root=root)


def test_a_prompt_is_not_a_format(root: Path) -> None:
    with pytest.raises(PromptFormatError, match="template"):
        load_format("rent", "v1", root=root)


def test_product_corpus_formats_load() -> None:
    chunk = load_format("corpus_chunk", "v1")
    query = load_format("corpus_query", "v1")

    assert chunk.alias is query.alias is Alias.EMBED
    assert chunk.placeholders == frozenset({"statute", "chapter", "section", "text"})
    assert query.render(query="asumistuki") == "asumistuki"
