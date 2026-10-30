"""The prompt lock file: released versions never change (ADR-0014)."""

import hashlib
from pathlib import Path

import pytest

from raindeer.prompts.lock import (
    LOCK_PATH,
    LockConflictError,
    LockFormatError,
    check_lock,
    main,
    update_lock,
)
from raindeer.prompts.registry import PROMPTS_DIR

PROMPT_V1 = "role: small\nsystem: Say hello.\nuser: 'Name: {name}'\n"
PROMPT_V2 = "role: small\nsystem: Say hello politely.\nuser: 'Name: {name}'\n"


def write_prompt(root: Path, name: str, version: str, text: str) -> Path:
    path = root / name / f"{version}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def root(tmp_path: Path) -> Path:
    prompts = tmp_path / "prompts"
    write_prompt(prompts, "greet", "v1", PROMPT_V1)
    return prompts


@pytest.fixture
def lock(tmp_path: Path, root: Path) -> Path:
    path = tmp_path / "versions.lock"
    update_lock(root, path)
    return path


def test_product_prompts_are_locked() -> None:
    assert check_lock(PROMPTS_DIR, LOCK_PATH) == []


def test_locked_and_unchanged_passes(root: Path, lock: Path) -> None:
    digest = hashlib.sha256(PROMPT_V1.encode()).hexdigest()

    assert check_lock(root, lock) == []
    assert f"greet v1 {digest}\n" in lock.read_text()


def test_changed_file_fails(root: Path, lock: Path) -> None:
    write_prompt(root, "greet", "v1", PROMPT_V2)

    assert check_lock(root, lock) == ["greet v1: changed since it was locked"]


def test_a_text_format_is_locked_like_a_prompt(root: Path, lock: Path) -> None:
    write_prompt(root, "chunk", "v1", "role: embed\ntemplate: '{text}'\n")

    assert check_lock(root, lock) == ["chunk v1: not in the lock file"]
    assert update_lock(root, lock) == [("chunk", "v1")]
    assert check_lock(root, lock) == []


def test_unlocked_file_fails(root: Path, lock: Path) -> None:
    write_prompt(root, "greet", "v2", PROMPT_V2)

    assert check_lock(root, lock) == ["greet v2: not in the lock file"]


def test_locked_file_that_is_gone_fails(root: Path, lock: Path) -> None:
    (root / "greet" / "v1.yaml").unlink()

    assert check_lock(root, lock) == ["greet v1: locked, but the file is gone"]


def test_misplaced_yaml_file_fails(root: Path, lock: Path) -> None:
    write_prompt(root, "greet", "draft", PROMPT_V2)
    (root / "loose.yaml").write_text(PROMPT_V2, encoding="utf-8")

    assert check_lock(root, lock) == [
        "greet/draft.yaml: not a <name>/<version>.yaml prompt file",
        "loose.yaml: not a <name>/<version>.yaml prompt file",
    ]


def test_file_that_does_not_load_fails(root: Path, lock: Path) -> None:
    write_prompt(root, "broken", "v1", "role: small\nsystem: S\nuser: '{'\n")

    problems = check_lock(root, lock)

    assert len(problems) == 2
    assert problems[0].startswith("broken v1: does not load:")
    assert problems[1] == "broken v1: not in the lock file"


def test_file_that_is_not_utf8_fails(root: Path, lock: Path) -> None:
    write_prompt(root, "broken", "v1", "").write_bytes(b"role: small\nsystem: S\nuser: '\xe4'\n")

    assert check_lock(root, lock)[0].startswith("broken v1: does not load:")


def test_directory_named_like_a_prompt_file_is_skipped(root: Path, lock: Path) -> None:
    (root / "other" / "v1.yaml").mkdir(parents=True)

    assert check_lock(root, lock) == []


def test_crlf_checkout_hashes_like_lf(root: Path, lock: Path) -> None:
    (root / "greet" / "v1.yaml").write_bytes(PROMPT_V1.replace("\n", "\r\n").encode())

    assert check_lock(root, lock) == []


def test_missing_lock_file_counts_as_empty(root: Path, tmp_path: Path) -> None:
    assert check_lock(root, tmp_path / "absent.lock") == ["greet v1: not in the lock file"]


@pytest.mark.parametrize(
    "line",
    ["greet v1", "greet v1 nothex", "Greet v1 " + "0" * 64, "greet v1 " + "0" * 64 + " extra"],
)
def test_malformed_lock_line_raises(root: Path, tmp_path: Path, line: str) -> None:
    path = tmp_path / "bad.lock"
    path.write_text(f"# header\n{line}\n", encoding="utf-8")

    with pytest.raises(LockFormatError, match="line 2"):
        check_lock(root, path)


def test_duplicate_lock_entry_raises(root: Path, lock: Path) -> None:
    entry = next(line for line in lock.read_text().splitlines() if line.startswith("greet"))
    lock.write_text(lock.read_text() + entry + "\n", encoding="utf-8")

    with pytest.raises(LockFormatError, match="greet v1"):
        check_lock(root, lock)


def test_update_adds_a_new_version_and_keeps_recorded_lines(root: Path, lock: Path) -> None:
    before = lock.read_text()
    write_prompt(root, "greet", "v2", PROMPT_V2)
    write_prompt(root, "another", "v1", PROMPT_V1)

    added = update_lock(root, lock)

    assert added == [("another", "v1"), ("greet", "v2")]
    after = lock.read_text()
    assert set(before.splitlines()) <= set(after.splitlines())
    assert check_lock(root, lock) == []


def test_update_with_nothing_new_leaves_the_file_alone(root: Path, lock: Path) -> None:
    lock.write_text(lock.read_text() + "# a note\n", encoding="utf-8")
    before = lock.read_bytes()

    assert update_lock(root, lock) == []
    assert lock.read_bytes() == before


def test_update_output_is_deterministic(tmp_path: Path) -> None:
    locks = []
    for run, order in enumerate([("a", "b"), ("b", "a")]):
        prompts = tmp_path / f"run{run}"
        for name in order:
            write_prompt(prompts, name, "v1", PROMPT_V1)
        path = tmp_path / f"run{run}.lock"
        update_lock(prompts, path)
        locks.append(path.read_bytes())

    assert locks[0] == locks[1]


def test_update_refuses_to_rewrite_a_changed_version(root: Path, lock: Path) -> None:
    before = lock.read_bytes()
    write_prompt(root, "greet", "v1", PROMPT_V2)
    write_prompt(root, "greet", "v2", PROMPT_V2)

    with pytest.raises(LockConflictError) as excinfo:
        update_lock(root, lock)

    assert excinfo.value.problems == ["greet v1: changed since it was locked"]
    assert lock.read_bytes() == before


def test_update_refuses_to_drop_a_gone_version(root: Path, lock: Path) -> None:
    before = lock.read_bytes()
    (root / "greet" / "v1.yaml").unlink()

    with pytest.raises(LockConflictError, match="gone"):
        update_lock(root, lock)
    assert lock.read_bytes() == before


def test_update_refuses_a_file_that_does_not_load(root: Path, lock: Path) -> None:
    before = lock.read_bytes()
    write_prompt(root, "broken", "v1", "role: nobody\nsystem: S\nuser: U\n")

    with pytest.raises(LockConflictError, match="broken v1: does not load"):
        update_lock(root, lock)
    assert lock.read_bytes() == before


def test_main_reports_added_versions(
    root: Path, lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_prompt(root, "greet", "v2", PROMPT_V2)

    assert main(root, lock) == 0
    assert "greet v2" in capsys.readouterr().out


def test_main_fails_on_a_changed_version(
    root: Path, lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_prompt(root, "greet", "v1", PROMPT_V2)

    assert main(root, lock) == 1
    assert "greet v1: changed since it was locked" in capsys.readouterr().err
