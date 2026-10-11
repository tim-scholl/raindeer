"""`just documents`: regenerate the synthetic documents and golden files from the sources."""

import argparse
import sys
from pathlib import Path

from raindeer.evals.documents.generate import generate
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR, SOURCES_DIR
from raindeer.evals.documents.sources import SourceError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m raindeer.evals.documents")
    parser.add_argument("--sources", type=Path, default=SOURCES_DIR)
    parser.add_argument("--fixtures", type=Path, default=FIXTURES_DIR)
    parser.add_argument("--golden", type=Path, default=GOLDEN_DIR)
    args = parser.parse_args(argv)
    try:
        rendered = generate(args.sources, args.fixtures, args.golden)
    except SourceError as error:
        print(f"documents: {error}", file=sys.stderr)
        return 1
    print(
        f"documents: {len(rendered)} sources rendered to {args.fixtures}, golden in {args.golden}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
