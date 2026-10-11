"""Render every source to a PDF and a scan, write the golden files and a manifest."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from raindeer.evals.documents.golden import golden_from_source, renderings_of, write_golden
from raindeer.evals.documents.layout import build_pdf
from raindeer.evals.documents.renderers import render
from raindeer.evals.documents.scan import SCAN_PARAMETERS, scan_pdf
from raindeer.evals.documents.sources import Source, load_sources

# Source and rendering hashes and the scan parameters, so a test can tell committed renderings
# from stale ones.
MANIFEST_NAME = "manifest.json"


@dataclass(frozen=True)
class Rendered:
    source: Source
    pdf: bytes
    scan: bytes


def render_source(source: Source) -> Rendered:
    pdf = build_pdf(render(source))
    return Rendered(source=source, pdf=pdf, scan=scan_pdf(pdf, seed=source.id))


def _clear(directory: Path, pattern: str) -> None:
    # Only files the generator writes, so a removed source leaves nothing behind.
    for path in directory.glob(pattern):
        path.unlink()


def generate(sources_dir: Path, fixtures_dir: Path, golden_dir: Path) -> list[Rendered]:
    """Render everything first, then write, so a broken source leaves the old files intact."""
    rendered = [render_source(source) for source in load_sources(sources_dir)]

    fixtures_dir.mkdir(parents=True, exist_ok=True)
    golden_dir.mkdir(parents=True, exist_ok=True)
    _clear(fixtures_dir, "*.pdf")
    _clear(golden_dir, "*.json")

    documents: dict[str, object] = {}
    for item in rendered:
        files = renderings_of(item.source.id)
        (fixtures_dir / files.pdf).write_bytes(item.pdf)
        (fixtures_dir / files.scan).write_bytes(item.scan)
        write_golden(golden_from_source(item.source), golden_dir)
        documents[item.source.id] = {
            "source_sha256": item.source.sha256,
            "pdf": {"file": files.pdf, "sha256": hashlib.sha256(item.pdf).hexdigest()},
            "scan": {"file": files.scan, "sha256": hashlib.sha256(item.scan).hexdigest()},
        }
    manifest = {"scan": SCAN_PARAMETERS, "documents": documents}
    content = json.dumps(manifest, indent=2, sort_keys=True)
    (fixtures_dir / MANIFEST_NAME).write_text(content + "\n", encoding="utf-8")
    return rendered
