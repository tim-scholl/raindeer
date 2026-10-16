"""The extraction eval's config, `evals/extraction/suite.yaml`: its version and the thresholds."""

from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from raindeer.evals.documents.paths import REPO_DIR

SUITE_FILE: Final = REPO_DIR / "evals" / "extraction" / "suite.yaml"


class SuiteError(ValueError):
    """The suite config is missing or malformed."""


class _Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Thresholds(_Config):
    classification_accuracy: float = Field(ge=0, le=1)
    critical_accuracy_pdf: float = Field(ge=0, le=1)
    critical_accuracy_scan: float = Field(ge=0, le=1)
    wrong_critical: int = Field(ge=0)


class Suite(_Config):
    version: str = Field(min_length=1)
    thresholds: Thresholds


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
