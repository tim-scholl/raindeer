# Model smoke report 2026-11-18

TEST: every input is synthetic and fictional. Suite v1, mode live, gateway localhost:4000, started 2026-11-18T13:44:04+02:00. Aliases: raindeer-explain, raindeer-draft, raindeer-verify, raindeer-scenario.

Required checks decide the exit code; informational ones inform the model choice. An error is a model call that failed (its class is shown), not a wrong answer.

## Summary

| Alias | Required | Informational |
| --- | --- | --- |
| raindeer-explain | 2/2 pass | 2/2 pass |
| raindeer-draft | 1/1 pass | 3/3 pass |
| raindeer-verify | 1/1 pass | 3/3 pass |
| raindeer-scenario | 2/2 pass | 2/2 pass |

## Checks

| Alias | Check | Level | Result | Reason | Latency (s) | Attempts | Retries |
| --- | --- | --- | --- | --- | --- | --- | --- |
| raindeer-explain | json_schema | informational | pass | valid on the first answer | 2.62 | 1 | 0 |
| raindeer-explain | tool_call | required | pass | one call with valid arguments | 1.27 | 1 | 0 |
| raindeer-explain | finnish | required | pass | 12 Finnish and 0 English stopwords in 59 words | 2.81 | 1 | 0 |
| raindeer-explain | long_context | informational | pass | code found; 32412 prompt tokens of 32768 (99%); the prompt likely overflowed the context (lower chars_per_token) | 1.37 | 1 | 0 |
| raindeer-draft | json_schema | informational | pass | valid on the first answer | 1.57 | 1 | 0 |
| raindeer-draft | tool_call | informational | pass | one call with valid arguments | 1.34 | 1 | 0 |
| raindeer-draft | finnish | required | pass | 12 Finnish and 0 English stopwords in 58 words | 2.44 | 1 | 0 |
| raindeer-draft | long_context | informational | pass | code found; 32412 prompt tokens of 32768 (99%); the prompt likely overflowed the context (lower chars_per_token) | 1.18 | 1 | 0 |
| raindeer-verify | json_schema | required | pass | valid on the first answer | 1.30 | 1 | 0 |
| raindeer-verify | tool_call | informational | pass | one call with valid arguments | 0.85 | 1 | 0 |
| raindeer-verify | finnish | informational | pass | 5 Finnish and 0 English stopwords in 41 words | 1.42 | 1 | 0 |
| raindeer-verify | long_context | informational | pass | code found; 16310 prompt tokens of 16384 (100%); the prompt likely overflowed the context (lower chars_per_token) | 2.31 | 1 | 0 |
| raindeer-scenario | json_schema | informational | pass | valid on the first answer | 1.94 | 1 | 0 |
| raindeer-scenario | tool_call | required | pass | one call with valid arguments | 1.46 | 1 | 0 |
| raindeer-scenario | finnish | required | pass | 15 Finnish and 0 English stopwords in 67 words | 2.77 | 1 | 0 |
| raindeer-scenario | long_context | informational | pass | code found; 32412 prompt tokens of 32768 (99%); the prompt likely overflowed the context (lower chars_per_token) | 0.91 | 1 | 0 |

## Finnish outputs for rating

### raindeer-explain (required, pass)

> Testihenkilölle myönnettiin asumistukea 312,40 euroa kuukaudessa, ja päätös perustuu 780 euron kuukausivuokraan yhden hengen ruokakunnassa. Tuki on voimassa 1.10.2026–30.9.2027, eli yhden vuoden ajan. Jos hakija on päätökseen tyytymätön, hän voi hakea siihen muutosta 30 päivän kuluessa siitä, kun hän on saanut päätöksen tiedoksi. Päätös on keksitty testiasiakirja, joten sillä ei ole oikeaa vaikutusta.

### raindeer-draft (required, pass)

> Testi Henkilölle myönnettiin asumistukea 312,40 euroa kuukaudessa, ja tuen laskennassa huomioitiin 780 euron kuukausivuokra yhden hengen ruokakunnalle. Tuki on voimassa 1.10.2026–30.9.2027, eli vuoden ajan. Jos päätökseen ei ole tyytyväinen, siihen voi hakea muutosta 30 päivän kuluessa siitä, kun päätös on saatu tiedoksi. Päätös on keksitty testiasiakirja, joten sillä ei ole oikeaa vaikutusta.

### raindeer-verify (informational, pass)

> Päätöksellä myönnettiin testihakijalle asumistukea 312,40 euroa kuukaudessa ajalle 1.10.2026–30.9.2027, ja tukeen huomioitiin 780,00 euron kuukausivuokra. Päätös on tehty 15.9.2026. Muutosta päätökseen voi hakea 30 päivän kuluessa siitä, kun päätös on tiedoksi saatu.

### raindeer-scenario (required, pass)

> Testihenkilölle myönnettiin asumistukea 312,40 euroa kuukaudessa, kun huomioitu vuokra on 780,00 euroa kuukaudessa ja ruokakuntaan kuuluu yksi henkilö. Tuki on voimassa 1.10.2026–30.9.2027 eli vuoden ajan. Päätös on tehty 15.9.2026. Jos et ole päätökseen tyytyväinen, voit hakea siihen muutosta 30 päivän kuluessa siitä, kun olet saanut päätöksen tiedoksi.
>
> Huomaa, että tämä on keksitty testiasiakirja, eikä sillä ole oikeudellista merkitystä.
