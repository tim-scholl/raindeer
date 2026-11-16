"""The smoke suite config (task 2.7): every alias has its cases, as the owner set them."""

from pathlib import Path

import pytest
import yaml

from raindeer.llm.aliases import Alias
from raindeer.llm.smoke.checks import PROMPTS
from raindeer.llm.smoke.suite import (
    EVALS_DIR,
    SUITE_FILE,
    Check,
    SuiteError,
    load_suite,
)
from raindeer.prompts.registry import load

# The mapping that sets num_ctx per alias (Ollama). The hosted models' windows are larger, so the
# long-context check fills a smaller share of them (ADR-0022).
LITELLM_LOCAL_CONFIG = EVALS_DIR.parent / "infra" / "litellm" / "config.local.yaml"

# The owner's table in docs/tasks/phase-2.md, 2.7 Notes (2026-10-04): required, informational.
EXPECTED: dict[Alias, tuple[set[str], set[str]]] = {
    Alias.EXTRACT: ({"json_schema", "long_context"}, {"tool_call", "finnish"}),
    Alias.VISION: ({"vision_code"}, {"json_schema", "tool_call", "finnish", "long_context"}),
    Alias.EXPLAIN: ({"finnish", "tool_call"}, {"json_schema", "long_context"}),
    Alias.DRAFT: ({"finnish"}, {"json_schema", "tool_call", "long_context"}),
    Alias.VERIFY: ({"json_schema"}, {"tool_call", "finnish", "long_context"}),
    Alias.SMALL: ({"json_schema"}, {"tool_call", "finnish", "long_context"}),
    Alias.EMBED: ({"embed_dimension", "embed_same_vector", "embed_paraphrase"}, set()),
    Alias.OCR: ({"ocr_image"}, {"ocr_pdf"}),
    # Task 5.5 (ADR-0021): both rerank checks required.
    Alias.RERANK: ({"rerank_finnish", "rerank_swedish"}, set()),
    # Phase 11 (ADR-0033): checked as explain is.
    Alias.SCENARIO: ({"finnish", "tool_call"}, {"json_schema", "long_context"}),
}

VALID_SUITE = """
version: v1
long_context: {fill: 0.75, chars_per_token: 3.0, needle_at: 0.1}
aliases:
  extract: {context: 32768, required: [json_schema, long_context]}
  vision: {context: 32768, required: [vision_code]}
  explain: {context: 32768, required: [finnish]}
  draft: {context: 32768, required: [finnish]}
  verify: {context: 16384, required: [json_schema]}
  small: {context: 8192, required: [json_schema]}
  embed: {dimension: 1024, required: [embed_dimension]}
  ocr: {required: [ocr_image]}
  rerank: {skip: not mapped}
  scenario: {context: 32768, required: [finnish]}
inputs:
  needle_code: TEST-AAAA-BBBB
  embed_anchor: a
  embed_paraphrase: b
  embed_unrelated: c
  rerank_finnish: {query: q, passages: [a, b, c], relevant: 2}
  rerank_swedish: {query: q, passages: [a, b, c], relevant: 1}
"""


def _suite_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "suite.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_every_alias_has_the_owners_required_and_informational_checks() -> None:
    suite = load_suite()
    assert list(suite.aliases) == list(Alias)
    for alias, (required, informational) in EXPECTED.items():
        entry = suite.aliases[alias]
        assert {c.value for c in entry.required} == required, alias
        assert {c.value for c in entry.informational} == informational, alias


def test_no_alias_is_skipped() -> None:
    assert [alias for alias, entry in load_suite().aliases.items() if entry.skip] == []


def test_each_rerank_input_has_three_passages_and_the_relevant_one_isnt_first() -> None:
    inputs = load_suite().inputs
    for case in (inputs.rerank_finnish, inputs.rerank_swedish):
        assert len(case.passages) == 3
        assert 0 < case.relevant < len(case.passages)
        assert all("(TEST)" in text for text in (case.query, *case.passages))


def test_a_skipped_alias_has_no_cases(tmp_path: Path) -> None:
    entry = load_suite(_suite_file(tmp_path, VALID_SUITE)).aliases[Alias.RERANK]
    assert entry.skip == "not mapped"
    assert entry.cases() == []


def test_cases_list_each_check_once_with_its_level_in_check_order() -> None:
    cases = load_suite().aliases[Alias.EXPLAIN].cases()
    assert cases == [
        (Check.JSON_SCHEMA, "informational"),
        (Check.TOOL_CALL, "required"),
        (Check.FINNISH, "required"),
        (Check.LONG_CONTEXT, "informational"),
    ]


def test_context_per_alias_matches_num_ctx_in_the_litellm_dev_config() -> None:
    config = yaml.safe_load(LITELLM_LOCAL_CONFIG.read_text(encoding="utf-8"))
    num_ctx = {
        entry["model_name"]: entry["litellm_params"].get("num_ctx")
        for entry in config["model_list"]
    }
    for alias, entry in load_suite().aliases.items():
        if entry.context is not None:
            assert entry.context == num_ctx[alias.value], alias


def test_the_test_page_and_its_code_are_loaded_from_the_fixtures() -> None:
    page = load_suite().page
    assert page.code.startswith("TEST-")
    assert f"Tarkistuskoodi: {page.code}" in page.text
    assert page.png.startswith(b"\x89PNG")
    assert page.pdf.startswith(b"%PDF")


def test_every_smoke_prompt_loads_and_renders_with_the_registry() -> None:
    suite = load_suite()
    for name, version in PROMPTS.values():
        prompt = load(name, version, root=suite.prompts_dir)
        values = {placeholder: "TEST" for placeholder in prompt.placeholders}
        assert len(prompt.render(**values)) == 2


def test_the_real_suite_file_is_the_default() -> None:
    assert load_suite().source == SUITE_FILE


def test_a_minimal_valid_suite_loads(tmp_path: Path) -> None:
    suite = load_suite(_suite_file(tmp_path, VALID_SUITE))
    assert suite.inputs.needle_code == "TEST-AAAA-BBBB"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("  rerank: {skip: not mapped}\n", "", "no entry for: rerank"),
        ("  rerank: {skip: not mapped}", "  rerank: {skip: x}\n  reranker: {skip: x}", "unknown"),
        ("[json_schema, long_context]", "[json_schema, json_schema]", "more than once"),
        (
            "required: [vision_code]}",
            "required: [vision_code], informational: [vision_code]}",
            "more than once",
        ),
        ("{context: 8192, required: [json_schema]}", "{required: [long_context]}", "context"),
        ("{dimension: 1024, required", "{required", "dimension"),
        ("required: [embed_dimension]", "required: [embed_dimension, finnish]", "one kind"),
        ("{skip: not mapped}", "{skip: not mapped, required: [ocr_image]}", "skipped"),
        ("{required: [ocr_image]}", "{}", "no checks"),
        ("needle_at: 0.1", "needle_at: 1.5", "needle_at"),
        ("required: [embed_dimension]", "required: [embed_dimension, rerank_finnish]", "one kind"),
        ("passages: [a, b, c], relevant: 2", "passages: [a, b, c], relevant: 3", "relevant"),
        ("passages: [a, b, c], relevant: 2", "passages: [a], relevant: 0", "passages"),
    ],
)
def test_an_invalid_suite_is_refused(tmp_path: Path, old: str, new: str, message: str) -> None:
    assert old in VALID_SUITE
    path = _suite_file(tmp_path, VALID_SUITE.replace(old, new))
    with pytest.raises(SuiteError, match=message):
        load_suite(path)
