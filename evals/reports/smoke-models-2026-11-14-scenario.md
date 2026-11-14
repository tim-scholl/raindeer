# Model smoke report 2026-11-14

TEST: every input is synthetic and fictional. Suite v1, mode record, gateway localhost:4000, started 2026-11-14T17:20:10+02:00. Aliases: raindeer-scenario.

Required checks decide the exit code; informational ones inform the model choice. An error is a model call that failed (its class is shown), not a wrong answer.

## Summary

| Alias | Required | Informational |
| --- | --- | --- |
| raindeer-scenario | 2/2 pass | 2/2 pass |

## Checks

| Alias | Check | Level | Result | Reason | Latency (s) | Attempts | Retries |
| --- | --- | --- | --- | --- | --- | --- | --- |
| raindeer-scenario | json_schema | informational | pass | valid on the first answer | 0.87 | 1 | 0 |
| raindeer-scenario | tool_call | required | pass | one call with valid arguments | 0.38 | 1 | 0 |
| raindeer-scenario | finnish | required | pass | 4 Finnish and 0 English stopwords in 39 words | 1.09 | 1 | 0 |
| raindeer-scenario | long_context | informational | pass | code found; 22299 prompt tokens of 32768 (68%) | 1.46 | 1 | 0 |

## Finnish outputs for rating

### raindeer-scenario (required, pass)

>
>
> Keksityssä testiasiakirjassa olevassa päätöksessä testihenkilölle myönnettiin asumistukea 312,40 euroa kuukaudessa ajalle lokakuun 2026 alusta syyskuun 2027 loppuun.  
> Tuohon päätökseen on huomioitu 780,00 euron kuukausivuokra ja yhden hengen ruokakunta.  
> Päätökseen voi hakea muutosta 30 päivän kuluessa sen tiedoksisaannista.
