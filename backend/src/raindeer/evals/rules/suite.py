"""The rules eval's config, `evals/rules/suite.yaml`: its version, the tolerance and what each
persona's assessment is expected to be."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Final

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from raindeer.domain.kinds import BenefitCode
from raindeer.domain.statuses import BenefitStatus
from raindeer.evals.documents.paths import REPO_DIR

SUITE_FILE: Final = REPO_DIR / "evals" / "rules" / "suite.yaml"

Euros = Annotated[Decimal, Field(decimal_places=2)]


class SuiteError(ValueError):
    """The suite config is missing or malformed."""


class _Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Thresholds(_Config):
    tolerance_eur: Euros = Field(gt=0)


class ExpectedBenefit(_Config):
    status: BenefitStatus
    # The monthly amount; None when the status has none.
    amount: Euros | None


class ExpectedDiffers(_Config):
    """A decision row whose first month doesn't follow from its basis: one finding."""

    benefit: BenefitCode
    month: date
    decision_amount: Euros
    calculated_amount: Euros


class ExpectedPersona(_Config):
    benefits: dict[BenefitCode, ExpectedBenefit]
    calculation_differs: tuple[ExpectedDiffers, ...]


class Suite(_Config):
    version: str = Field(min_length=1)
    thresholds: Thresholds
    personas: dict[str, ExpectedPersona] = Field(min_length=1)


def load_suite(path: Path = SUITE_FILE) -> Suite:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return Suite.model_validate(data)
    except (OSError, yaml.YAMLError) as error:
        raise SuiteError(f"{path}: cannot read the suite ({type(error).__name__})") from None
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors(include_url=False, include_context=False)
        )
        raise SuiteError(f"{path}: {problems}") from None
