"""What the extraction report shows, computed from a run's records (task 3.14).

- Gates: the owner's thresholds (`suite.yaml`) on the born-digital PDFs and on the scans on the
  default image path; every other path is reported, not gated.
- Field counts per path, per type and path, per field and path; critical fields separately.
- The register extracts per design (plain, restyled; task 3.3d), PDF and scan side by side.
- Latency per stage and end to end, from a live or recording run only.
- Redaction recall per PII category on every text a model reads, against the values the
  generator placed (`golden.pii`): identifiers with `redact_identifiers`, which intake applies
  before every model call; names and addresses with `redact`, which text gets on its way to an
  external alias (ADR-0017). A name counts as redacted only when none of its words is left.
"""

import re
import statistics
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from raindeer.domain.kinds import DocumentType
from raindeer.evals.documents.sources import PiiCategory
from raindeer.evals.extraction.runner import (
    EVAL_PATHS,
    TEXT_SOURCES,
    ClassificationRecord,
    EvalPath,
    ExtractionRecord,
    Records,
    TextRecord,
    TextSource,
    design,
    path_settings,
    source_of,
)
from raindeer.evals.extraction.scoring import FieldOutcome, FieldResult, field_pattern
from raindeer.evals.extraction.suite import Thresholds
from raindeer.security.pii import redact, redact_identifiers

IDENTIFIER_CATEGORIES: Final = (
    PiiCategory.HETU,
    PiiCategory.IBAN,
    PiiCategory.PHONE,
    PiiCategory.EMAIL,
)
RedactionLevel = Literal["identifiers", "full"]


@dataclass
class Counts:
    ok: int = 0
    review: int = 0
    # Flagged, with a golden value of null: counted in `review` and as correct.
    correct_null: int = 0
    wrong: int = 0
    missing: int = 0

    def add(self, outcome: FieldOutcome) -> None:
        if outcome.result is FieldResult.OK:
            self.ok += 1
        elif outcome.result is FieldResult.REVIEW:
            self.review += 1
            self.correct_null += outcome.correct_null
        elif outcome.result is FieldResult.WRONG:
            self.wrong += 1
        else:
            self.missing += 1

    @property
    def total(self) -> int:
        return self.ok + self.review + self.wrong + self.missing

    @property
    def correct(self) -> int:
        return self.ok + self.correct_null

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.total if self.total else None


def counts(outcomes: Iterable[FieldOutcome]) -> Counts:
    result = Counts()
    for outcome in outcomes:
        result.add(outcome)
    return result


@dataclass(frozen=True)
class FieldCounts:
    fields: Counts
    critical: Counts


def field_counts(records: Iterable[ExtractionRecord]) -> FieldCounts:
    outcomes = [outcome for record in records for outcome in record.outcomes]
    return FieldCounts(counts(outcomes), counts(o for o in outcomes if o.critical))


@dataclass(frozen=True)
class PathSummary:
    path: EvalPath
    documents: int
    failed: int
    counts: FieldCounts


@dataclass(frozen=True)
class ClassificationSummary:
    source: TextSource
    correct: int
    total: int
    misses: tuple[ClassificationRecord, ...]

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.total if self.total else None


@dataclass(frozen=True)
class Gate:
    name: str
    label: str
    # None when the run didn't cover it (a run limited to some paths or documents).
    value: float | int | None
    threshold: float | int
    # `min`: value at least the threshold; `max`: at most.
    kind: Literal["min", "max"]

    @property
    def passed(self) -> bool | None:
        if self.value is None:
            return None
        return self.value >= self.threshold if self.kind == "min" else self.value <= self.threshold


@dataclass(frozen=True)
class DesignRow:
    document_id: str
    design: Literal["plain", "restyled"]
    # The PDF's counts on `text_layer`, the scan's on each image path.
    by_path: dict[EvalPath, FieldCounts]


@dataclass(frozen=True)
class Latency:
    count: int
    median: float
    p90: float
    max: float


@dataclass(frozen=True)
class RedactionRow:
    source: TextSource
    category: PiiCategory
    level: RedactionLevel
    # Golden values found in the text before redaction, and of those, the ones gone after.
    found: int
    redacted: int
    # Golden values the text doesn't hold as written (an OCR misread, another layout).
    not_in_text: int
    # (rendering, value) of every value left in the redacted text.
    leaks: tuple[tuple[str, str], ...]

    @property
    def recall(self) -> float | None:
        return self.redacted / self.found if self.found else None


@dataclass(frozen=True)
class Metrics:
    default_path: EvalPath
    gates: tuple[Gate, ...]
    paths: dict[EvalPath, PathSummary]
    classification: dict[TextSource, ClassificationSummary]
    by_type: dict[tuple[DocumentType, EvalPath], FieldCounts]
    # (type, field pattern) → path → counts, for the fields with any result other than ok.
    by_field: dict[tuple[DocumentType, str], dict[EvalPath, Counts]]
    designs: tuple[DesignRow, ...]
    # Every field not correct: (rendering, path, outcome).
    findings: tuple[tuple[str, EvalPath, FieldOutcome], ...]
    # Typed failures: (stage, rendering, path or source, error type).
    errors: tuple[tuple[str, str, str, str], ...]
    # None in replay: the cassettes answer at once.
    latency: dict[str, Latency] | None
    redaction: tuple[RedactionRow, ...] | None

    @property
    def failed(self) -> bool:
        return any(gate.passed is False for gate in self.gates)


def compute(
    records: Records,
    thresholds: Thresholds,
    default_path: EvalPath,
    *,
    timed: bool,
    with_redaction: bool = True,
) -> Metrics:
    extractions = records.extractions
    by_path: dict[EvalPath, list[ExtractionRecord]] = defaultdict(list)
    for record in extractions:
        by_path[record.path].append(record)
    paths = {
        path: PathSummary(
            path,
            len(by_path[path]),
            sum(record.error is not None for record in by_path[path]),
            field_counts(by_path[path]),
        )
        for path in EVAL_PATHS
        if by_path[path]
    }
    classification = _classification(records.classifications)
    return Metrics(
        default_path=default_path,
        gates=_gates(paths, records.classifications, thresholds, default_path),
        paths=paths,
        classification=classification,
        by_type=_by_type(extractions),
        by_field=_by_field(extractions),
        designs=_designs(extractions),
        findings=tuple(
            (record.case.name, record.path, outcome)
            for record in extractions
            for outcome in record.outcomes
            if not outcome.correct
        ),
        errors=_errors(records),
        latency=_latency(records) if timed else None,
        redaction=redaction_rows(records.texts) if with_redaction else None,
    )


def _classification(
    records: Sequence[ClassificationRecord],
) -> dict[TextSource, ClassificationSummary]:
    summaries = {}
    for source in TEXT_SOURCES:
        chosen = [record for record in records if record.source == source]
        if chosen:
            summaries[source] = ClassificationSummary(
                source,
                sum(record.correct for record in chosen),
                len(chosen),
                tuple(record for record in chosen if not record.correct),
            )
    return summaries


def _gates(
    paths: dict[EvalPath, PathSummary],
    classifications: Sequence[ClassificationRecord],
    thresholds: Thresholds,
    default_path: EvalPath,
) -> tuple[Gate, ...]:
    default_source = source_of(path_settings(default_path)[0])
    gated = [r for r in classifications if r.source in ("text_layer", default_source)]
    accuracy = sum(r.correct for r in gated) / len(gated) if gated else None
    pdf = paths.get("text_layer")
    scan = paths.get(default_path)
    wrong = None
    if pdf is not None or scan is not None:
        wrong = sum(s.counts.critical.wrong for s in (pdf, scan) if s is not None)
    return (
        Gate(
            "classification_accuracy",
            f"Classification, PDFs and scans ({default_source} text)",
            accuracy,
            thresholds.classification_accuracy,
            "min",
        ),
        Gate(
            "critical_accuracy_pdf",
            "Critical fields correct, born-digital PDFs (text_layer)",
            pdf.counts.critical.accuracy if pdf else None,
            thresholds.critical_accuracy_pdf,
            "min",
        ),
        Gate(
            "critical_accuracy_scan",
            f"Critical fields correct, scans on the default path ({default_path})",
            scan.counts.critical.accuracy if scan else None,
            thresholds.critical_accuracy_scan,
            "min",
        ),
        Gate(
            "wrong_critical",
            f"Critical fields proposed wrong (text_layer and {default_path})",
            wrong,
            thresholds.wrong_critical,
            "max",
        ),
    )


def _by_type(
    records: Sequence[ExtractionRecord],
) -> dict[tuple[DocumentType, EvalPath], FieldCounts]:
    groups: dict[tuple[DocumentType, EvalPath], list[ExtractionRecord]] = defaultdict(list)
    for record in records:
        assert record.case.golden.type is not None  # extracted documents have a type
        groups[(record.case.golden.type, record.path)].append(record)
    return {key: field_counts(group) for key, group in sorted(groups.items())}


def _by_field(
    records: Sequence[ExtractionRecord],
) -> dict[tuple[DocumentType, str], dict[EvalPath, Counts]]:
    table: dict[tuple[DocumentType, str], dict[EvalPath, Counts]] = defaultdict(dict)
    for record in records:
        assert record.case.golden.type is not None  # extracted documents have a type
        for outcome in record.outcomes:
            key = (record.case.golden.type, field_pattern(outcome.path))
            table[key].setdefault(record.path, Counts()).add(outcome)
    return {
        key: by_path
        for key, by_path in sorted(table.items())
        if any(c.ok != c.total for c in by_path.values())
    }


def _designs(records: Sequence[ExtractionRecord]) -> tuple[DesignRow, ...]:
    """The documents with a second design: each design's PDF (on `text_layer`) and scan."""
    restyled = {r.case.golden.id for r in records if r.case.golden.renderings.restyled}
    rows: dict[tuple[str, Literal["plain", "restyled"]], dict[EvalPath, FieldCounts]] = {}
    for record in records:
        if record.case.golden.id not in restyled:
            continue
        key = (record.case.golden.id, design(record.case))
        rows.setdefault(key, {})[record.path] = field_counts([record])
    return tuple(
        DesignRow(document_id, kind, rows[(document_id, kind)])
        for document_id, kind in sorted(rows)
    )


def _errors(records: Records) -> tuple[tuple[str, str, str, str], ...]:
    errors: list[tuple[str, str, str, str]] = []
    for text in records.texts:
        if text.error is not None:
            errors.append(("ocr", text.case.name, text.source, text.error))
    for classification in records.classifications:
        if classification.error is not None:
            errors.append(
                ("classify", classification.case.name, classification.source, classification.error)
            )
    for extraction in records.extractions:
        if extraction.error is not None:
            errors.append(("extract", extraction.case.name, extraction.path, extraction.error))
    return tuple(errors)


# --- Latency -----------------------------------------------------------------------------------


def latency_stats(seconds: Sequence[float]) -> Latency:
    ordered = sorted(seconds)
    # Nearest rank: the smallest value with at least 90 % of the values at or below it.
    rank = max(1, -(-9 * len(ordered) // 10))
    return Latency(len(ordered), statistics.median(ordered), ordered[rank - 1], ordered[-1])


def _latency(records: Records) -> dict[str, Latency]:
    """Per stage, and end to end per rendering and path (OCR + classification + extraction)."""
    samples: dict[str, list[float]] = defaultdict(list)
    ocr: dict[tuple[str, TextSource], float] = {}
    classify: dict[tuple[str, TextSource], float] = {}
    for text in records.texts:
        if text.source != "text_layer":
            samples[f"ocr {text.source}"].append(text.seconds)
        ocr[(text.case.name, text.source)] = text.seconds
    for record in records.classifications:
        samples[f"classify {record.source}"].append(record.seconds)
        classify[(record.case.name, record.source)] = record.seconds
    for extraction in records.extractions:
        samples[f"extract {extraction.path}"].append(extraction.seconds)
        if extraction.path == "text_layer":
            source: TextSource = "text_layer"
        else:
            source = source_of(path_settings(extraction.path)[0])
        key = (extraction.case.name, source)
        if key in ocr and key in classify:
            total = ocr[key] + classify[key] + extraction.seconds
            samples[f"end to end {extraction.path}"].append(total)
    return {name: latency_stats(values) for name, values in sorted(samples.items())}


# --- Redaction ---------------------------------------------------------------------------------


def _normal(text: str) -> str:
    return " ".join(text.split()).casefold()


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


def _name_forms(name: str) -> tuple[str, ...]:
    """The name as written and surname first, the way registers print it."""
    words = name.split()
    return (name, " ".join(words[-1:] + words[:-1]))


def pii_found(category: PiiCategory, value: str, text: str) -> bool:
    """`value` is in `text` as written, case and whitespace aside; a name also surname first."""
    forms = _name_forms(value) if category is PiiCategory.NAME else (value,)
    normal = _normal(text)
    return any(_normal(form) in normal for form in forms)


def pii_redacted(category: PiiCategory, value: str, redacted_text: str) -> bool:
    """`value` is gone from the redacted text; for a name, every word of it."""
    normal = _normal(redacted_text)
    if category is PiiCategory.NAME:
        return not any(_has_word(normal, word) for word in _normal(value).split() if len(word) > 1)
    return _normal(value) not in normal


def redaction_rows(texts: Sequence[TextRecord]) -> tuple[RedactionRow, ...]:
    tallies: dict[tuple[TextSource, PiiCategory], list[int]] = defaultdict(lambda: [0, 0, 0])
    leaks: dict[tuple[TextSource, PiiCategory], list[tuple[str, str]]] = defaultdict(list)
    for record in texts:
        if record.pages is None:
            continue
        raw = "\n".join(record.pages)
        after: dict[RedactionLevel, str] = {
            "identifiers": redact_identifiers(raw),
            "full": redact(raw),
        }
        for category, values in record.case.golden.pii.items():
            level: RedactionLevel = "identifiers" if category in IDENTIFIER_CATEGORIES else "full"
            tally = tallies[(record.source, category)]
            for value in values:
                if not pii_found(category, value, raw):
                    tally[2] += 1
                elif pii_redacted(category, value, after[level]):
                    tally[0] += 1
                    tally[1] += 1
                else:
                    tally[0] += 1
                    leaks[(record.source, category)].append((record.case.name, value))
    return tuple(
        RedactionRow(
            source,
            category,
            "identifiers" if category in IDENTIFIER_CATEGORIES else "full",
            found,
            redacted,
            not_in_text,
            tuple(leaks[(source, category)]),
        )
        for (source, category), (found, redacted, not_in_text) in sorted(
            tallies.items(), key=lambda item: (TEXT_SOURCES.index(item[0][0]), item[0][1])
        )
    )
