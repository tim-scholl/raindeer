"""Benefit calculations with versioned parameters (ADR-0028).

`RULES_VERSION` names the parameter seed (`corpus/parameters.yaml`, decision D12) and the
reference tables (`reference.TABLE_VERSION`) the rules were written and tested against; every
benefit and scenario result stores it.
"""

from typing import Final

RULES_VERSION: Final = "2026-11-10"
