# Task 9.2: the live runs on the showcase mapping (2026-11-18)

Live reports of `just eval agents --live` and `just eval what_if --live`, and the console output of
`just record-chat --live`, on the showcase mapping (Sonnet 5.5, Haiku 5.5). A live run writes
`eval-<suite>-<date>.live.local.*`, gitignored, and a second run the same day overwrites it, so each
run's report was moved here under its own name (phase 9's R3). None of these is a baseline: the
committed baselines stay `evals/reports/eval-<suite>-<date>.{md,json}` of the recorded runs.

- `judge-{1,2,3}.*`: `--only judge/`, the 78 labelled claims judged three times by Haiku 5.5;
  `judge-agreement.txt` compares them claim by claim.
- `what-if-1-schema-refused.*`: Anthropic refused the answers' schemas (`discriminator`).
- `what-if-2-grammar-refused.*`: after the gateway hook dropped it, Anthropic refused the What if
  answer's grammar beside LiteLLM's dummy tool.
- `what-if-3.*`: with the hook also sending `tool_choice` none; the subset's result.
- `agents-explain-answers.*`: Aleksi's three explanations and the answers in-01, in-02, in-03,
  in-05, in-11 live. `agents-drafts-1.*`: the appeal and change report of the revised housing
  allowance live; `agents-drafts-2.*`: the two of yleistuki. In each the other cases replay their
  cassettes, so the gates read a mixed run, and a failed or cut-off turn in a replay is the
  development recording's (e.g. in-11's).
- `record-chat-track-deadline.console.txt`: `--case aleksi-track-deadline` live, the rest replayed;
  its "1 turn(s) failed" is the replayed `aleksi-payslip` cassette, not a live turn.

`*.console.txt` is the command's output without the tracing exporter's lines. Notes and the
figures: `docs/tasks/phase-9.md`, 9.2.
