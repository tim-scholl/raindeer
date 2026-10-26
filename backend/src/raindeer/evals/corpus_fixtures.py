"""Recorded Finlex fixtures (task 5.2, ADR-0020): every consolidated version of the corpus acts.

`just corpus-fixtures` lists every version of each act in `STATUTES` in Finnish and Swedish,
fetches each one live and writes it gzip-compressed to
evals/fixtures/corpus/finlex/{year}-{number}/{lang}@{version}.xml.gz, with `manifest.json`:
per act and language the fetch date, each version's listing status and the SHA-256 of its XML,
and the versions Finlex lists but can't serve. Tests and CI read these files; they never call
Finlex. Gzip is written without a timestamp, so the same XML gives the same file.
"""

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Final
from zoneinfo import ZoneInfo

from raindeer.config import get_settings
from raindeer.corpus.finlex import (
    FINLEX_BASE_URL,
    FinlexClient,
    FinlexConfigMissingError,
    FinlexNotFoundError,
    FinlexRequestError,
    FinlexResponseError,
)
from raindeer.corpus.statutes import STATUTES
from raindeer.domain.corpus import Language, StatuteId, statute_year_number
from raindeer.evals.documents.paths import REPO_DIR

FIXTURES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "corpus" / "finlex"
MANIFEST_FILE: Final = FIXTURES_DIR / "manifest.json"
HELSINKI: Final = ZoneInfo("Europe/Helsinki")


def fixture_path(statute_id: StatuteId, language: Language, version: str) -> Path:
    year, number = statute_year_number(statute_id)
    return FIXTURES_DIR / f"{year}-{number}" / f"{Language(language)}@{version}.xml.gz"


def read_manifest() -> dict[str, Any]:
    if not MANIFEST_FILE.exists():
        return {"source": FINLEX_BASE_URL, "statutes": {}}
    manifest: dict[str, Any] = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    return manifest


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


async def _record_language(
    client: FinlexClient, statute_id: StatuteId, language: Language
) -> dict[str, Any]:
    versions: list[dict[str, str]] = []
    unavailable: list[dict[str, str]] = []
    for listed in await client.list_versions(statute_id, language):
        name = f"{language}@{listed.version}"
        try:
            xml = await client.fetch(statute_id, language, listed.version)
        except FinlexNotFoundError:
            unavailable.append({"version": listed.version, "error": "404"})
            print(f"{statute_id:10} {name:14} not served (404)", flush=True)
            continue
        except FinlexRequestError as error:
            unavailable.append({"version": listed.version, "error": str(error.status_code)})
            print(f"{statute_id:10} {name:14} refused ({error.status_code})", flush=True)
            continue
        except FinlexResponseError:
            unavailable.append({"version": listed.version, "error": "not XML"})
            print(f"{statute_id:10} {name:14} not XML", flush=True)
            continue
        sha256 = hashlib.sha256(xml).hexdigest()
        compressed = gzip.compress(xml, compresslevel=9, mtime=0)
        _write_atomic(fixture_path(statute_id, language, listed.version), compressed)
        versions.append({"version": listed.version, "status": listed.status, "sha256": sha256})
        print(f"{statute_id:10} {name:14} {len(xml):>8} B  gz {len(compressed):>7} B", flush=True)
    return {
        "fetched_on": datetime.now(HELSINKI).date().isoformat(),
        "versions": versions,
        "unavailable": unavailable,
    }


def _stale_files(statute_id: StatuteId, entry: dict[str, Any]) -> list[Path]:
    """Fixture files of the act that the new listing no longer names; reported, not deleted."""
    year, number = statute_year_number(statute_id)
    directory = FIXTURES_DIR / f"{year}-{number}"
    expected = {
        fixture_path(statute_id, Language(language), v["version"])
        for language, recorded in entry.items()
        for v in recorded["versions"]
    }
    return sorted(set(directory.glob("*.xml.gz")) - expected)


async def _record(user_agent: str, statute_ids: Sequence[StatuteId]) -> dict[str, Any]:
    manifest = read_manifest()
    manifest["source"] = FINLEX_BASE_URL
    async with FinlexClient(user_agent=user_agent) as client:
        for statute_id in statute_ids:
            entry = {
                language.value: await _record_language(client, statute_id, language)
                for language in Language
            }
            manifest["statutes"][statute_id] = entry
            for path in _stale_files(statute_id, entry):
                print(f"corpus-fixtures: {path.name} in {path.parent.name} is no longer listed")
            # Written after each act, so an interrupted run keeps what it fetched.
            manifest["statutes"] = dict(sorted(manifest["statutes"].items()))
            _write_atomic(MANIFEST_FILE, (json.dumps(manifest, indent=2) + "\n").encode())
    return manifest


def _summary(manifest: dict[str, Any]) -> None:
    for statute_id, entry in manifest["statutes"].items():
        for language, recorded in entry.items():
            versions = [v["version"] for v in recorded["versions"]]
            oldest = versions[0] if versions else "-"
            missing = ", ".join(
                f"{u['version'] or '(enacted)'} {u['error']}" for u in recorded["unavailable"]
            )
            print(
                f"{statute_id:10} {language}  versions {len(versions):3}  oldest "
                f"{oldest or '(enacted)':10}  unavailable: {missing or 'none'}"
            )
    total = sum(path.stat().st_size for path in FIXTURES_DIR.rglob("*.xml.gz"))
    print(f"total {total / 1_000_000:.2f} MB in {FIXTURES_DIR.relative_to(REPO_DIR)}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="corpus-fixtures",
        description="Fetch every consolidated version of the corpus acts from Finlex (task 5.2).",
    )
    parser.add_argument(
        "--statute", action="append", choices=sorted(STATUTES), help="repeatable; default: all"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    user_agent = get_settings().finlex_user_agent
    if user_agent is None:
        print(f"corpus-fixtures: {FinlexConfigMissingError.__doc__}", file=sys.stderr)
        return 2
    statute_ids: list[StatuteId] = args.statute or sorted(STATUTES)
    manifest = asyncio.run(_record(user_agent, statute_ids))
    _summary(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
