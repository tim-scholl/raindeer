"""Load versioned prompt files (ADR-0014).

A prompt lives at `<root>/<name>/<version>.yaml`, e.g. `rent_extract/v1.yaml`, and holds:

    role: extract          # an `Alias` member name, lower case; the file never spells the alias
    temperature: 0         # optional; unset leaves it to the gateway's default
    system: |              # fixed text, no placeholders
      ...
    user: |                # template with `{snake_case}` placeholders
      ... {document_text} ...

`{{` and `}}` stand for literal braces; any other brace is a format error. Rendering is a
single pass, so braces inside a value are never read as placeholders. A released version never
changes (`versions.lock`, `lock.py`): a change is a new version.

A rendered message with no values filled in (the system text, a user template without
placeholders) is committed prompt text, so it is `PublicText` and may go to a hosted alias as
it is (ADR-0022). A message with values is a plain `str`: the caller redacts it for one.

A text format (ADR-0021; the corpus chunk and query texts an embedding is made of) has the same
place and lock, and a `template` instead of `system` and `user`:

    role: embed
    template: |-           # rendered to one string; a line whose placeholders are all
      {title}              # given as "" is left out
      {text}
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from raindeer.llm.aliases import Alias
from raindeer.llm.types import CallContext, Message
from raindeer.security.public import public_text

PROMPTS_DIR = Path(__file__).resolve().parent

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")
VERSION_PATTERN = re.compile(r"v[1-9][0-9]*")

# Alternatives in order: escaped braces, a placeholder, a stray brace.
_TOKEN = re.compile(r"\{\{|\}\}|\{([a-z][a-z0-9_]*)\}|[{}]")

_ROLES = {alias.name.lower(): alias for alias in Alias}


class PromptError(Exception):
    """Base of the prompt registry's errors."""


class PromptNotFoundError(PromptError, LookupError):
    """No prompt file for this name and version, or they aren't valid identifiers."""


class PromptFormatError(PromptError, ValueError):
    """A prompt file doesn't match the format above."""


class PromptRenderError(PromptError, ValueError):
    """`render` got missing, unknown or non-string values. Names placeholders, never values."""


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    alias: Alias
    placeholders: frozenset[str]
    system: str = field(repr=False)
    user_template: str = field(repr=False)
    temperature: float | None = None

    def render(self, /, **values: str) -> list[Message]:
        """The system and user messages, with every placeholder filled in."""
        _check_values(f"{self.name} {self.version}", self.placeholders, values)
        user = _fill(self.user_template, values)
        return [
            Message("system", public_text(_fill(self.system, {}))),
            Message("user", user if self.placeholders else public_text(user)),
        ]

    def context(self, correlation_id: str | None = None) -> CallContext:
        return CallContext(self.name, self.version, correlation_id=correlation_id)


@dataclass(frozen=True)
class TextFormat:
    """A versioned text layout without a system text (ADR-0021), e.g. `corpus_chunk`."""

    name: str
    version: str
    alias: Alias
    placeholders: frozenset[str]
    template: str = field(repr=False)

    def render(self, /, **values: str) -> str:
        """The template with every placeholder filled in; a line whose placeholders are all
        empty is left out (a section without a chapter has no chapter line)."""
        _check_values(f"{self.name} {self.version}", self.placeholders, values)
        lines = []
        for line in self.template.split("\n"):
            names = [m.group(1) for m in _TOKEN.finditer(line) if m.group(1) is not None]
            if names and not any(values[name] for name in names):
                continue
            lines.append(_fill(line, values))
        return "\n".join(lines)

    def context(self, correlation_id: str | None = None) -> CallContext:
        return CallContext(self.name, self.version, correlation_id=correlation_id)


class _PromptFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: str
    system: str = Field(min_length=1)
    user: str = Field(min_length=1)
    temperature: float | None = Field(default=None, ge=0, le=2)


class _FormatFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: str
    template: str = Field(min_length=1)


def load(name: str, version: str, *, root: Path = PROMPTS_DIR) -> Prompt:
    """The prompt `name` at `version` from `root` (the product prompts by default)."""
    return _prompt(name, version, _mapping(name, version, _read(name, version, root)))


def load_format(name: str, version: str, *, root: Path = PROMPTS_DIR) -> TextFormat:
    """The text format `name` at `version` from `root` (the product prompts by default)."""
    return _format(name, version, _mapping(name, version, _read(name, version, root)))


def load_file(name: str, version: str, *, root: Path = PROMPTS_DIR) -> Prompt | TextFormat:
    """A prompt or a text format, told apart by the `template` key (for the lock)."""
    data = _mapping(name, version, _read(name, version, root))
    return _format(name, version, data) if "template" in data else _prompt(name, version, data)


def _read(name: str, version: str, root: Path) -> str:
    # Checked before building the path, so a name can't leave the root.
    if not NAME_PATTERN.fullmatch(name):
        raise PromptNotFoundError(f"{name!r} is not a valid prompt name")
    if not VERSION_PATTERN.fullmatch(version):
        raise PromptNotFoundError(f"{version!r} is not a valid prompt version (v1, v2, ...)")
    try:
        return (root / name / f"{version}.yaml").read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError):
        raise PromptNotFoundError(f"no prompt {name} {version} under {root}") from None
    except UnicodeDecodeError:
        raise PromptFormatError(f"{name} {version}: the file is not UTF-8") from None


class _UniqueKeyLoader(yaml.SafeLoader):
    """A safe loader that rejects a key given twice; PyYAML would keep only the last one."""


def _unique_mapping(loader: yaml.SafeLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    keys = [key.value for key, _ in node.value if isinstance(key, yaml.ScalarNode)]
    for key in keys:
        if keys.count(key) > 1:
            raise yaml.constructor.ConstructorError(
                None, None, f"duplicate key {key!r}", node.start_mark
            )
    return loader.construct_mapping(node)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


# Error messages say where and what, without quoting the file's text.


def _mapping(name: str, version: str, text: str) -> dict[str, Any]:
    where = f"{name} {version}"
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark
        at = f" at line {mark.line + 1}" if mark is not None else ""
        raise PromptFormatError(f"{where}: not valid YAML{at}: {error.problem}") from None
    except yaml.YAMLError:
        raise PromptFormatError(f"{where}: not valid YAML") from None
    if not isinstance(data, dict):
        raise PromptFormatError(f"{where}: the file must be a mapping")
    return data


def _validated[M: BaseModel](where: str, model: type[M], data: dict[str, Any]) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors(include_url=False, include_context=False, include_input=False)
        )
        raise PromptFormatError(f"{where}: {problems}") from None


def _alias(where: str, role: str) -> Alias:
    alias = _ROLES.get(role)
    if alias is None:
        roles = ", ".join(sorted(_ROLES))
        raise PromptFormatError(f"{where}: unknown role {role!r}; one of {roles}")
    return alias


def _format(name: str, version: str, data: dict[str, Any]) -> TextFormat:
    where = f"{name} {version}"
    spec = _validated(where, _FormatFile, data)
    return TextFormat(
        name=name,
        version=version,
        alias=_alias(where, spec.role),
        placeholders=_placeholders(where, spec.template),
        template=spec.template,
    )


def _prompt(name: str, version: str, data: dict[str, Any]) -> Prompt:
    where = f"{name} {version}"
    spec = _validated(where, _PromptFile, data)
    alias = _alias(where, spec.role)
    if _placeholders(where, spec.system):
        raise PromptFormatError(f"{where}: the system text takes no placeholders")
    return Prompt(
        name=name,
        version=version,
        alias=alias,
        placeholders=_placeholders(where, spec.user),
        system=spec.system,
        user_template=spec.user,
        temperature=spec.temperature,
    )


def _placeholders(where: str, template: str) -> frozenset[str]:
    names: set[str] = set()
    for match in _TOKEN.finditer(template):
        token = match.group(0)
        if match.group(1) is not None:
            names.add(match.group(1))
        elif token not in ("{{", "}}"):
            raise PromptFormatError(
                f"{where}: stray brace at offset {match.start()}; write {{{{ or }}}} for a "
                "literal brace and {snake_case} for a placeholder"
            )
    return frozenset(names)


def _check_values(where: str, placeholders: frozenset[str], values: Mapping[str, object]) -> None:
    missing = placeholders - values.keys()
    unknown = values.keys() - placeholders
    if missing or unknown:
        parts = [f"missing: {', '.join(sorted(missing))}"] if missing else []
        parts += [f"unknown: {', '.join(sorted(unknown))}"] if unknown else []
        raise PromptRenderError(f"{where}: {'; '.join(parts)}")
    not_text = sorted(key for key, value in values.items() if not isinstance(value, str))
    if not_text:
        raise PromptRenderError(f"{where}: values must be strings: {', '.join(not_text)}")


def _fill(template: str, values: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        if match.group(1) is not None:
            return values[match.group(1)]
        return match.group(0)[0]  # "{{" -> "{", "}}" -> "}"

    return _TOKEN.sub(replace, template)
