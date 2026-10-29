"""The smoke checks: one async function per `Check`, each a verdict on what a model answered.

A check returns pass or fail for a wrong answer. Model call errors (`LlmError`) propagate, so
the runner reports them as errors, apart from a structured answer that stays invalid after the
retry: that is the model's answer, so a fail. Every input is synthetic and marked TEST, committed
with the suite, and goes out as public text (ADR-0022): a hosted alias gets it unredacted, so
the checks test the model and not the redaction.
"""

import math
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date

from pydantic import BaseModel, ConfigDict, ValidationError

from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import StructuredOutputError
from raindeer.llm.smoke.suite import AliasSuite, Check, RerankInputs, Suite
from raindeer.llm.types import (
    CallContext,
    CallResult,
    ImagePart,
    Message,
    PdfDocument,
    ToolSpec,
)
from raindeer.prompts.registry import Prompt, load
from raindeer.security.public import PublicText, public_text

# The smoke prompts under evals/smoke/prompts. A changed prompt is a new version, and its
# cassettes must be re-recorded (their request bodies change).
PROMPTS: dict[Check, tuple[str, str]] = {
    Check.JSON_SCHEMA: ("smoke_json_schema", "v1"),
    Check.TOOL_CALL: ("smoke_tool_call", "v1"),
    Check.FINNISH: ("smoke_finnish", "v1"),
    Check.LONG_CONTEXT: ("smoke_long_context", "v1"),
    Check.VISION_CODE: ("smoke_vision_code", "v1"),
}

# Common words that tell Finnish from English. Words both languages share ("on") are left out.
_FINNISH_WORDS = (
    "ja ei et en että se sen sitä siitä siihen tämä tämän tätä tässä ne nämä ovat oli olla "
    "ole olet olen voit voi voidaan jos kun mutta tai myös sinun sinulle sinulla sinä sinut "
    "joka jonka jota mikä mitä kuin niin vain nyt kanssa mukaan jälkeen asti saakka eli sekä "
    "kuluessa hän koska vaikka siis"
)
_ENGLISH_WORDS = (
    "the and is are you your of to this that for with it be was will can in have has if not "
    "from by an"
)
FINNISH_STOPWORDS = frozenset(_FINNISH_WORDS.split())
ENGLISH_STOPWORDS = frozenset(_ENGLISH_WORDS.split())
MIN_FINNISH_STOPWORDS = 3
# Share of the test page's words an OCR answer must contain; Markdown may reflow the lines.
MIN_OCR_WORD_RECALL = 0.9
MAX_SAME_VECTOR_DIFFERENCE = 1e-6
# The Swedish rerank check asks for fewer hits than passages, to check the gateway honours top_n.
RERANK_SWEDISH_TOP_N = 2
# A long-context prompt counted at this share of the context or more has probably been cut.
CONTEXT_OVERFLOW_SHARE = 0.95
# Answers kept in the report for failed checks are cut to this length.
EXCERPT_CHARS = 500

_WORD = re.compile(r"[0-9a-zåäö]+")
# Hyphen, non-breaking hyphen, en dash and em dash read as "-".
_DASHES = str.maketrans(dict.fromkeys("\u2010\u2011\u2013\u2014", "-"))

# Varied, numbered sentences, so the filler doesn't repeat one string the model could skip.
_FILLER_SENTENCES = (
    "Kohta {n}. Testikaupungin kuvitteellinen virasto käsitteli hakemuksen numero {n} "
    "tavanomaisessa järjestyksessä.",
    "Kohta {n}. Tämä osa asiakirjaa on keksittyä täytetekstiä, jolla ei ole merkitystä.",
    "Kohta {n}. Kuvitteellisen ruokakunnan menot kirjattiin testijärjestelmään ilman muutoksia.",
    "Kohta {n}. Perustelut toistavat samaa testisisältöä useaan kertaan pituuden vuoksi.",
)


class SmokePeriod(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: date
    end: date


# The small nested schema of the JSON-schema check. No docstrings on these models: Pydantic
# puts them into the JSON schema, which the model sees.
class SmokeDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    benefit: str
    monthly_amount_eur: float
    period: SmokePeriod
    household_size: int
    appeal_days: int


# The arguments of the tool-calling check's one tool.
class AppealFacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_date: date
    appeal_days: int


APPEAL_TOOL = ToolSpec(
    name="record_appeal_facts",
    description="Record the decision's date and how many days the appeal window lasts.",
    parameters=AppealFacts,
)


@dataclass
class Calls:
    """What the client calls of one case reported, summed for the report."""

    # Requests the case meant to send: one per call, two for a repaired structured answer.
    count: int = 0
    # Requests sent, retries included.
    attempts: int = 0
    model: str | None = None

    def add(self, result: CallResult, *, requests: int = 1) -> None:
        self.count += requests
        self.attempts += result.attempts
        self.model = result.model


@dataclass(frozen=True)
class Verdict:
    passed: bool
    # Counts and measures only; the model's text goes in `output`.
    reason: str
    output: str | None = None


@dataclass
class CaseContext:
    client: LlmClient
    suite: Suite
    entry: AliasSuite
    check: Check
    calls: Calls

    @property
    def alias(self) -> Alias:
        return self.entry.alias

    def prompt(self) -> Prompt:
        name, version = PROMPTS[self.check]
        return load(name, version, root=self.suite.prompts_dir)

    def context(self, prompt: Prompt | None = None) -> CallContext:
        # Ids only (task 2.5): the correlation id is traced even with content tracing off.
        correlation_id = f"smoke-{self.entry.role}-{self.check.value}"
        if prompt is not None:
            return prompt.context(correlation_id)
        return CallContext(f"smoke_{self.check.value}", self.suite.version, correlation_id)


type CheckFunction = Callable[[CaseContext], Awaitable[Verdict]]


def _public(messages: Sequence[Message]) -> list[Message]:
    """The suite's messages as public text (see the module docstring)."""
    return [replace(message, content=public_text(message.content)) for message in messages]


def _public_texts(texts: Sequence[str]) -> list[PublicText]:
    return [public_text(text) for text in texts]


async def json_schema(case: CaseContext) -> Verdict:
    prompt = case.prompt()
    messages = _public(prompt.render(document_text=case.suite.page.text))
    try:
        result = await case.client.structured(
            case.alias, messages, SmokeDecision, case.context(prompt)
        )
    except StructuredOutputError as error:
        # Both answers came back; the error doesn't say whether either request was retried.
        case.calls.count += error.answers
        case.calls.attempts += error.answers
        return Verdict(False, f"no valid answer after the retry ({', '.join(error.error_types)})")
    case.calls.add(result, requests=2 if result.repaired else 1)
    when = "after the retry" if result.repaired else "on the first answer"
    return Verdict(True, f"valid {when}")


async def tool_call(case: CaseContext) -> Verdict:
    prompt = case.prompt()
    messages = _public(prompt.render(document_text=case.suite.page.text))
    result = await case.client.chat(case.alias, messages, case.context(prompt), tools=[APPEAL_TOOL])
    case.calls.add(result)
    if len(result.tool_calls) != 1:
        return Verdict(
            False,
            f"{len(result.tool_calls)} tool calls, expected exactly one",
            output=_excerpt(result.text),
        )
    call = result.tool_calls[0]
    if call.name != APPEAL_TOOL.name:
        return Verdict(
            False, f"called {call.name!r}, expected {APPEAL_TOOL.name}", output=call.arguments
        )
    try:
        AppealFacts.model_validate_json(call.arguments)
    except ValidationError as error:
        types = sorted({e["type"] for e in error.errors(include_url=False)})
        return Verdict(
            False,
            f"arguments don't match the tool's schema ({', '.join(types)})",
            output=call.arguments,
        )
    return Verdict(True, "one call with valid arguments", output=call.arguments)


async def finnish(case: CaseContext) -> Verdict:
    prompt = case.prompt()
    messages = _public(prompt.render(document_text=case.suite.page.text))
    result = await case.client.chat(case.alias, messages, case.context(prompt))
    case.calls.add(result)
    text = result.text or ""
    words = _WORD.findall(text.lower())
    finnish_count = sum(word in FINNISH_STOPWORDS for word in words)
    english_count = sum(word in ENGLISH_STOPWORDS for word in words)
    passed = finnish_count >= MIN_FINNISH_STOPWORDS and finnish_count >= 2 * english_count
    reason = f"{finnish_count} Finnish and {english_count} English stopwords in {len(words)} words"
    # Kept whether it passes or not: the owner rates the Finnish (task 2.8).
    return Verdict(passed, reason, output=text)


async def long_context(case: CaseContext) -> Verdict:
    context = case.entry.context
    assert context is not None  # the suite loader refuses long_context without it
    settings = case.suite.long_context
    filler = build_filler(
        round(context * settings.fill * settings.chars_per_token),
        case.suite.inputs.needle_code,
        settings.needle_at,
    )
    prompt = case.prompt()
    messages = _public(prompt.render(filler=filler))
    result = await case.client.chat(case.alias, messages, case.context(prompt))
    case.calls.add(result)
    found = contains_code(result.text or "", case.suite.inputs.needle_code)
    tokens = result.usage.prompt_tokens if result.usage is not None else None
    # The gateway's token count shows how full the context really was, so the estimate in
    # the suite config can be corrected from a live run.
    share = (
        f"{tokens} prompt tokens of {context} ({tokens / context:.0%})"
        if tokens is not None
        else "prompt tokens not reported"
    )
    reason = f"code {'found' if found else 'not found'}; {share}"
    # A cut prompt loses the early needle, which would read as a wrong answer: say so.
    if tokens is not None and tokens >= CONTEXT_OVERFLOW_SHARE * context:
        reason += "; the prompt likely overflowed the context (lower chars_per_token)"
    return Verdict(found, reason, output=None if found else _excerpt(result.text))


async def vision_code(case: CaseContext) -> Verdict:
    prompt = case.prompt()
    system, user = prompt.render()
    image = ImagePart("image/png", case.suite.page.png)
    messages = _public([system, Message("user", user.content, images=(image,))])
    result = await case.client.chat(case.alias, messages, case.context(prompt))
    case.calls.add(result)
    found = contains_code(result.text or "", case.suite.page.code)
    return Verdict(
        found,
        f"code {'found' if found else 'not found'} in the answer",
        output=None if found else _excerpt(result.text),
    )


async def embed_dimension(case: CaseContext) -> Verdict:
    inputs = _public_texts([case.suite.inputs.embed_anchor])
    result = await case.client.embed(case.alias, inputs, case.context())
    case.calls.add(result)
    size = len(result.vectors[0])
    expected = case.entry.dimension
    return Verdict(size == expected, f"{size} dimensions, configured {expected}")


async def embed_same_vector(case: CaseContext) -> Verdict:
    inputs = _public_texts([case.suite.inputs.embed_anchor])
    first = await case.client.embed(case.alias, inputs, case.context())
    case.calls.add(first)
    second = await case.client.embed(case.alias, inputs, case.context())
    case.calls.add(second)
    a, b = first.vectors[0], second.vectors[0]
    if len(a) != len(b):
        return Verdict(False, f"lengths differ: {len(a)} and {len(b)}")
    difference = max((abs(x - y) for x, y in zip(a, b, strict=True)), default=0.0)
    passed = difference <= MAX_SAME_VECTOR_DIFFERENCE
    return Verdict(passed, f"largest difference {difference:.1e}")


async def embed_paraphrase(case: CaseContext) -> Verdict:
    inputs = case.suite.inputs
    result = await case.client.embed(
        case.alias,
        _public_texts([inputs.embed_anchor, inputs.embed_paraphrase, inputs.embed_unrelated]),
        case.context(),
    )
    case.calls.add(result)
    anchor, paraphrase, unrelated = result.vectors
    near, far = cosine(anchor, paraphrase), cosine(anchor, unrelated)
    return Verdict(near > far, f"cosine to the paraphrase {near:.3f}, to the unrelated {far:.3f}")


async def ocr_image(case: CaseContext) -> Verdict:
    return await _ocr(case, ImagePart("image/png", case.suite.page.png))


async def ocr_pdf(case: CaseContext) -> Verdict:
    return await _ocr(case, PdfDocument(case.suite.page.pdf))


async def _ocr(case: CaseContext, document: ImagePart | PdfDocument) -> Verdict:
    result = await case.client.ocr(case.alias, document, case.context())
    case.calls.add(result)
    text = "\n".join(page.markdown for page in result.pages)
    found = contains_code(text, case.suite.page.code)
    recall = word_recall(case.suite.page.text, text)
    passed = found and recall >= MIN_OCR_WORD_RECALL
    reason = (
        f"code {'found' if found else 'not found'}, word recall {recall:.2f}, "
        f"{len(result.pages)} page(s)"
    )
    return Verdict(passed, reason, output=None if passed else _excerpt(text))


async def rerank_finnish(case: CaseContext) -> Verdict:
    return await _rerank(case, case.suite.inputs.rerank_finnish, top_n=None)


async def rerank_swedish(case: CaseContext) -> Verdict:
    return await _rerank(case, case.suite.inputs.rerank_swedish, top_n=RERANK_SWEDISH_TOP_N)


async def _rerank(case: CaseContext, inputs: RerankInputs, *, top_n: int | None) -> Verdict:
    result = await case.client.rerank(
        case.alias,
        public_text(inputs.query),
        _public_texts(inputs.passages),
        case.context(),
        top_n=top_n,
    )
    case.calls.add(result)
    order = [hit.index for hit in result.hits]
    expected_hits = len(inputs.passages) if top_n is None else top_n
    passed = order[:1] == [inputs.relevant] and len(order) == expected_hits
    scores = ", ".join(f"{hit.index}: {hit.score:.3f}" for hit in result.hits)
    reason = (
        f"order {order}, expected {inputs.relevant} first; "
        f"{len(order)} hit(s), expected {expected_hits}; scores {scores}"
    )
    return Verdict(passed, reason)


CHECKS: dict[Check, CheckFunction] = {
    Check.JSON_SCHEMA: json_schema,
    Check.TOOL_CALL: tool_call,
    Check.FINNISH: finnish,
    Check.LONG_CONTEXT: long_context,
    Check.VISION_CODE: vision_code,
    Check.EMBED_DIMENSION: embed_dimension,
    Check.EMBED_SAME_VECTOR: embed_same_vector,
    Check.EMBED_PARAPHRASE: embed_paraphrase,
    Check.OCR_IMAGE: ocr_image,
    Check.OCR_PDF: ocr_pdf,
    Check.RERANK_FINNISH: rerank_finnish,
    Check.RERANK_SWEDISH: rerank_swedish,
}


def build_filler(target_chars: int, needle_code: str, needle_at: float) -> str:
    """Deterministic Finnish filler of about `target_chars`, with one needle sentence at the
    share `needle_at` of its sentences."""
    sentences: list[str] = []
    length = 0
    number = 1
    while length < target_chars:
        sentence = _FILLER_SENTENCES[number % len(_FILLER_SENTENCES)].format(n=number)
        sentences.append(sentence)
        length += len(sentence) + 1
        number += 1
    sentences.insert(round(len(sentences) * needle_at), f"Tarkistuskoodi on {needle_code}.")
    return " ".join(sentences)


def contains_code(text: str, code: str) -> bool:
    """Whether `text` holds `code`, ignoring case, whitespace and the kind of dash."""
    normalised = re.sub(r"\s+", "", text.translate(_DASHES)).upper()
    return code.upper() in normalised


def word_recall(expected: str, actual: str) -> float:
    """The share of `expected`'s distinct words that `actual` contains."""
    wanted = set(_WORD.findall(expected.lower()))
    if not wanted:
        return 1.0
    return len(wanted & set(_WORD.findall(actual.lower()))) / len(wanted)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    if norm == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm


def _excerpt(text: str | None) -> str | None:
    if text is None:
        return None
    return text if len(text) <= EXCERPT_CHARS else text[:EXCERPT_CHARS] + "…"
