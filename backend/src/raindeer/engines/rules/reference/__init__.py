"""Reference tables of the rules engine (task 6.2, D19): municipalities, housing allowance
municipality groups, heating regions and the toimeentulotuki housing norms.

The data modules are generated from the committed sources in `evals/fixtures/reference/` by
`just rules-tables` and each carries `TABLE_VERSION` and its source. Åland's municipalities are in
`MUNICIPALITIES` (marked `aland`) and in none of the other tables: the engine refuses them with a
reason code (D16). Tables are keyed by the three-digit municipality code.
"""

from raindeer.engines.rules.reference.heating_regions import HEATING_REGIONS
from raindeer.engines.rules.reference.housing_allowance_groups import HOUSING_ALLOWANCE_GROUPS
from raindeer.engines.rules.reference.model import (
    HeatingRegion,
    HousingAllowanceGroup,
    HousingNorm,
    Municipality,
)
from raindeer.engines.rules.reference.municipalities import MUNICIPALITIES, TABLE_VERSION
from raindeer.engines.rules.reference.toimeentulotuki_housing_norms import HOUSING_NORMS

__all__ = [
    "HEATING_REGIONS",
    "HOUSING_ALLOWANCE_GROUPS",
    "HOUSING_NORMS",
    "MUNICIPALITIES",
    "TABLE_VERSION",
    "HeatingRegion",
    "HousingAllowanceGroup",
    "HousingNorm",
    "Municipality",
]
