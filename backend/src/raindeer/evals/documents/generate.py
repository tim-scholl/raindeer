"""Render every source to a PDF and a scan, write the golden files and a manifest. A restyled
source (task 3.3d) also renders to a second design's PDF and scan."""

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
    restyled_pdf: bytes | None = None
    restyled_scan: bytes | None = None


def render_source(source: Source) -> Rendered:
    pdf = build_pdf(render(source))
    scan = scan_pdf(pdf, seed=source.id)
    if not source.restyled:
        return Rendered(source=source, pdf=pdf, scan=scan)
    restyled = build_pdf(render(source, restyled=True))
    return Rendered(
        source=source,
        pdf=pdf,
        scan=scan,
        restyled_pdf=restyled,
        restyled_scan=scan_pdf(restyled, seed=f"{source.id}.restyled"),
    )


def _entry(file: str, content: bytes) -> dict[str, str]:
    return {"file": file, "sha256": hashlib.sha256(content).hexdigest()}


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
        files = renderings_of(item.source.id, item.source.restyled)
        written = {"pdf": (files.pdf, item.pdf), "scan": (files.scan, item.scan)}
        if item.source.restyled:
            # Both come from `source.restyled`: a mismatch is a bug, not a missing file.
            assert files.restyled and files.restyled_scan
            assert item.restyled_pdf is not None and item.restyled_scan is not None
            written["restyled"] = (files.restyled, item.restyled_pdf)
            written["restyled_scan"] = (files.restyled_scan, item.restyled_scan)
        entry: dict[str, object] = {"source_sha256": item.source.sha256}
        for key, (name, data) in written.items():
            (fixtures_dir / name).write_bytes(data)
            entry[key] = _entry(name, data)
        write_golden(golden_from_source(item.source), golden_dir)
        documents[item.source.id] = entry
    manifest = {"scan": SCAN_PARAMETERS, "documents": documents}
    content = json.dumps(manifest, indent=2, sort_keys=True)
    (fixtures_dir / MANIFEST_NAME).write_text(content + "\n", encoding="utf-8")
    return rendered
