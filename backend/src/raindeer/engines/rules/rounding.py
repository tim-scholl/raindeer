"""Money arithmetic of the rules (ADR-0028): integer cents for amounts, `Decimal` for rates.

Halves are rounded up (away from zero), as Kela's calculators do. General housing allowance
(938/2014 § 52): housing costs, income items, the basic deductible and the support to the cent;
the household's total income, the maximum costs and the full-support income to full euros.
"""

from decimal import ROUND_HALF_UP, Decimal

from raindeer.domain.values import Money

_CENT = Decimal("0.01")
_EURO = Decimal(1)
_HUNDRED = Decimal(100)


def euros(money: Money) -> Decimal:
    """An amount in euros, exactly."""
    return Decimal(money.cents) / _HUNDRED


def to_cents(amount: Decimal) -> Money:
    """Euros rounded to the cent, halves up."""
    return Money(cents=int(amount.quantize(_CENT, rounding=ROUND_HALF_UP) * _HUNDRED))


def to_full_euros(amount: Decimal) -> Money:
    """Euros rounded to full euros, halves up."""
    return Money(cents=int(amount.quantize(_EURO, rounding=ROUND_HALF_UP)) * 100)


def fraction(percent: Decimal) -> Decimal:
    """A per cent figure as a ratio: 70 → 0.70."""
    return percent / _HUNDRED
