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
