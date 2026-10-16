"""Where the sources, renderings and golden files live in the repository checkout."""

from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[5]
SOURCES_DIR = REPO_DIR / "evals" / "documents" / "sources"
# AGENTS.md rule 5: test documents live in evals/fixtures.
FIXTURES_DIR = REPO_DIR / "evals" / "fixtures" / "documents"
GOLDEN_DIR = REPO_DIR / "evals" / "golden" / "extraction"
