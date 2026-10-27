# Smoke cassettes (TEST)

One cassette per smoke case: `<role>/<check>.json`, in the record-and-replay format of
`backend/src/raindeer/llm/replay.py` (task 2.3). `outcomes.json` holds each case's outcome at
record time (pass, fail or error). `just test` replays every case from its cassette with no network
and checks it reproduces that outcome (`backend/tests/llm/test_smoke_replay.py`), so a recording
with failed or errored checks still replays green, and a code change that flips a verdict shows
up. `--record --alias <role>` replaces that alias's entries and keeps the others.

## Live recordings

Recorded 2026-10-05 (task 2.8) against the owner's gateway with the mapping in
`docs/local-environment.md`; the run's report is `evals/reports/smoke-models-2026-10-05.md`. The
answers name the alias as the model (LiteLLM reports it so), not the Ollama tag. After a change to a
smoke prompt, the suite inputs, the test page or an alias's model, re-record the affected aliases on
the owner's machine and commit the cassettes with `outcomes.json`:

```sh
just smoke-models --record --alias vision
```

Task 2.7's placeholders came from a fake gateway script, deleted in 2.8 once the live recordings
replaced them (it would have overwritten them).

`rerank/` was recorded 2026-10-27 (task 5.5) with `--record --alias rerank`, report
`evals/reports/smoke-models-2026-10-27-rerank.md`. The answers carry no model name (LiteLLM's
`hosted_vllm/` rerank route doesn't report one), and the scores come from the GPU instance; the CPU
instance gives the same scores.

## What a cassette holds

Request bodies up to 64 KiB as JSON (the PDF check's request carries the PDF as base64, about
27 KB); larger ones, such as the page image and the long-context fillers, as their SHA-256 only.
No headers apart from the response content type, so no `Authorization` header or key. The
`include_image_base64` key in the OCR cassettes is the request's own `false`, not an answer field.
Embedding vectors take one line per value, which makes up most of the lines.
