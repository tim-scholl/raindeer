# Smoke cassettes (TEST)

One cassette per smoke case: `<role>/<check>.json`, in the record-and-replay format of
`backend/src/raindeer/llm/replay.py` (task 2.3). `outcomes.json` holds each case's outcome at
record time (pass, fail or error). `just test` replays every case from its cassette with no network
and checks it reproduces that outcome (`backend/tests/llm/test_smoke_replay.py`), so a recording
with failed or errored checks still replays green, and a code change that flips a verdict shows
up. `--record --alias <role>` replaces that alias's entries and keeps the others.

## Placeholders until task 2.8

**These cassettes are not live recordings.** Task 2.7 had no models, so they were recorded through
the real smoke runner from a fake gateway (`backend/tests/llm/smoke_fake_gateway.py`) whose
answers pass every check, so `outcomes.json` lists every case as a pass. Every answer names the
model `TEST-placeholder-not-a-live-recording`. They show that the suite, the client and the
replay transport fit together, not what any model can do.

Task 2.8 replaces them with live recordings:

```sh
just smoke-models --record
```

Until then, after a change to a smoke prompt, the suite inputs or the test page, write the
placeholders again from `backend/`:

```sh
uv run python tests/llm/smoke_fake_gateway.py
```

## What a cassette holds

Request bodies up to 64 KiB as JSON (the PDF check's request carries the PDF as base64, about
27 KB); larger ones, such as the page image and the long-context fillers, as their SHA-256 only.
No headers apart from the response content type, so no `Authorization` header or key. The
`include_image_base64` key in the OCR cassettes is the request's own `false`, not an answer field.
Embedding vectors take one line per value, which makes up most of the lines.
