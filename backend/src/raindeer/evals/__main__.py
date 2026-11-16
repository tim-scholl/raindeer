"""`just eval [suite] [args]`: run one evaluation suite, or every suite in `ALL` (`all`, the
default).

Arguments after the suite name go to the suite's command line; `just eval extraction --help`
lists them. Exit code: the worst of the suites run (0 pass, 1 a gate failed, 2 bad usage).
"""

import sys
from collections.abc import Callable, Sequence
from typing import Final

from raindeer.evals.agents.cli import main as agents_main
from raindeer.evals.extraction.cli import main as extraction_main
from raindeer.evals.retrieval.cli import main as retrieval_main
from raindeer.evals.rules.cli import main as rules_main
from raindeer.evals.what_if.cli import main as what_if_main
from raindeer.log import configure_logging

SUITES: Final[dict[str, Callable[[Sequence[str]], int]]] = {
    "extraction": extraction_main,
    "retrieval": retrieval_main,
    "agents": agents_main,
    "rules": rules_main,
    "what_if": what_if_main,
}
ALL: Final = ("extraction", "retrieval", "agents", "rules", "what_if")


def main(argv: Sequence[str]) -> int:
    suite, *rest = argv or ["all"]
    if suite.startswith("-"):
        suite, rest = "all", list(argv)
    if suite == "all":
        return max(SUITES[name](rest) for name in ALL)
    run = SUITES.get(suite)
    if run is None:
        print(f"eval: unknown suite {suite!r}; one of: all, {', '.join(SUITES)}", file=sys.stderr)
        return 2
    return run(rest)


if __name__ == "__main__":
    # Progress goes to stdout as plain lines; JSON log lines only for warnings and above.
    configure_logging("WARNING")
    sys.exit(main(sys.argv[1:]))
