"""Test support for `engines.rules`: `RuleParameters` from `corpus/parameters.yaml` without a
database, and `MonthInputs` from a case's plain fields. They live in `raindeer.evals.rules.support`,
which the rules eval (task 6.14) computes on too.
"""

from raindeer.evals.rules.support import (
    given,
    made_up_corpus_source,
    money,
    month_inputs,
    month_of,
    rule_parameters,
    served_parameters,
)

__all__ = [
    "given",
    "made_up_corpus_source",
    "money",
    "month_inputs",
    "month_of",
    "rule_parameters",
    "served_parameters",
]
