"""The prompt lock file (ADR-0014): one SHA-256 per released prompt version.

`versions.lock` holds a line `<name> <version> <sha256>` per prompt file, sorted. A recorded line
never changes: a changed prompt is a new version, and per AGENTS.md an eval run. `just
prompts-lock` (`main`) adds new versions and refuses to run while a recorded one has changed or
is gone. tests/prompts/test_prompts_lock.py fails on any problem `check_lock` reports.
"""

import hashlib
import re
import sys
from pathlib import Path

from raindeer.prompts.registry import (
    NAME_PATTERN,
    PROMPTS_DIR,
    VERSION_PATTERN,
    PromptError,
    load_file,
)

LOCK_PATH = PROMPTS_DIR / "versions.lock"

_HEADER = (
    "# Prompt versions and the SHA-256 of each file (ADR-0014). Written by `just prompts-lock`.\n"
    "# A recorded line never changes: a changed prompt is a new version.\n"
)
_LINE = re.compile(r"([a-z][a-z0-9_]*) (v[1-9][0-9]*) ([0-9a-f]{64})")

type Key = tuple[str, str]


class LockFormatError(ValueError):
    """The lock file has a malformed or duplicate line."""


class LockConflictError(Exception):
    """A recorded version changed, is gone, or a prompt file can't be locked."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def file_hash(path: Path) -> str:
    # Line endings are normalised so a CRLF checkout hashes like the committed LF file; YAML
    # reads both the same.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_lock(lock_path: Path) -> dict[Key, str]:
    """The recorded hashes; a missing lock file records nothing."""
    if not lock_path.exists():
        return {}
    entries: dict[Key, str] = {}
    for number, line in enumerate(lock_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        match = _LINE.fullmatch(line)
        if match is None:
            raise LockFormatError(f"{lock_path.name} line {number}: expected <name> <v1> <sha256>")
        key = (match.group(1), match.group(2))
        if key in entries:
            raise LockFormatError(f"{lock_path.name} line {number}: {key[0]} {key[1]} twice")
        entries[key] = match.group(3)
    return entries


def check_lock(root: Path, lock_path: Path) -> list[str]:
    """Every problem with the prompts under `root` against the lock, sorted; empty when clean."""
    files, problems = _scan(root)
    locked = read_lock(lock_path)
    problems += _conflicts(files, locked)
    problems += [f"{n} {v}: not in the lock file" for n, v in files.keys() - locked.keys()]
    return sorted(problems)


def update_lock(root: Path, lock_path: Path) -> list[Key]:
    """Lock the versions not yet recorded and return them. Writes nothing and raises
    `LockConflictError` while any other problem stands."""
    files, problems = _scan(root)
    locked = read_lock(lock_path)
    problems += _conflicts(files, locked)
    if problems:
        raise LockConflictError(sorted(problems))
    added = sorted(files.keys() - locked.keys())
    if not added:
        return []
    entries = locked | {key: file_hash(files[key]) for key in added}
    lines = [f"{name} {version} {entries[name, version]}\n" for name, version in sorted(entries)]
    # Temp file and rename, so an interrupted run leaves the old lock whole.
    temp = lock_path.with_name(f"{lock_path.name}.tmp")
    temp.write_text(_HEADER + "".join(lines), encoding="utf-8")
    temp.replace(lock_path)
    return added


def _conflicts(files: dict[Key, Path], locked: dict[Key, str]) -> list[str]:
    """Recorded versions whose file changed or is gone."""
    problems = [
        f"{name} {version}: changed since it was locked"
        for (name, version), path in files.items()
        if (name, version) in locked and locked[name, version] != file_hash(path)
    ]
    problems += [f"{n} {v}: locked, but the file is gone" for n, v in locked.keys() - files.keys()]
    return problems


def _scan(root: Path) -> tuple[dict[Key, Path], list[str]]:
    """The prompt files under `root`, and the problems with files that aren't loadable prompts."""
    files: dict[Key, Path] = {}
    problems: list[str] = []
    for path in sorted(root.rglob("*.yaml")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        name, version = relative.parent.as_posix(), path.stem
        if not (NAME_PATTERN.fullmatch(name) and VERSION_PATTERN.fullmatch(version)):
            problems.append(f"{relative.as_posix()}: not a <name>/<version>.yaml prompt file")
            continue
        try:
            load_file(name, version, root=root)
        except PromptError as error:
            problems.append(f"{name} {version}: does not load: {error}")
        files[name, version] = path
    return files, problems


def main(root: Path = PROMPTS_DIR, lock_path: Path = LOCK_PATH) -> int:
    try:
        added = update_lock(root, lock_path)
    except (LockConflictError, LockFormatError) as error:
        problems = error.problems if isinstance(error, LockConflictError) else [str(error)]
        print("prompts-lock: nothing written.", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print(
            "A recorded version never changes: restore a changed or gone file and add a new "
            "version instead.",
            file=sys.stderr,
        )
        return 1
    if not added:
        print("prompts-lock: nothing new to lock.")
    for name, version in added:
        print(f"prompts-lock: locked {name} {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
