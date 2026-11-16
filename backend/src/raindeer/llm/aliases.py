"""The LiteLLM role aliases (ADR-0004, ADR-0013). The only place in code that names them."""

from enum import StrEnum


class Alias(StrEnum):
    EXTRACT = "raindeer-extract"
    VISION = "raindeer-vision"
    EXPLAIN = "raindeer-explain"
    DRAFT = "raindeer-draft"
    VERIFY = "raindeer-verify"
    SMALL = "raindeer-small"
    EMBED = "raindeer-embed"
    RERANK = "raindeer-rerank"
    OCR = "raindeer-ocr"
    SCENARIO = "raindeer-scenario"


# Aliases whose provider is external: a hosted provider or a shared service (ADR-0017). The
# default of RAINDEER_LLM_EXTERNAL_ALIASES; a test checks it against infra/litellm/config.*.yaml.
# Every alias: the development and showcase mappings are hosted (ADR-0022).
DEFAULT_EXTERNAL_ALIASES = frozenset(Alias)

# The local mapping's external aliases (infra/litellm/config.local.yaml): only raindeer-ocr is
# hosted there. The phase 2-3 cassettes were recorded under it until task 7.5 recorded them again
# under DEFAULT_EXTERNAL_ALIASES (ADR-0022).
LOCAL_EXTERNAL_ALIASES = frozenset({Alias.OCR})

# External aliases the owner approved as data-safe for their provider (ADR-0017): they may receive
# unredacted text, images and documents. The approval names the provider, which a test checks in
# infra/litellm/config.*.yaml. Change only in a reviewed commit that cites ADR-0017.
# raindeer-ocr: hosted OCR under a zero-data-retention agreement (owner, 2026-10-07).
APPROVED_EXTERNAL_ALIASES = frozenset({Alias.OCR})
