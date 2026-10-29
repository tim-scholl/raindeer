# Model smoke report 2026-10-29

TEST: every input is synthetic and fictional. Suite v1, mode live, gateway localhost:4000, started 2026-10-29T13:32:24+02:00. Aliases: all.

Required checks decide the exit code; informational ones inform the model choice. An error is a model call that failed (its class is shown), not a wrong answer.

## Summary

| Alias | Required | Informational |
| --- | --- | --- |
| raindeer-extract | 2/2 pass | 2/2 pass |
| raindeer-vision | 1/1 pass | 4/4 pass |
| raindeer-explain | 2/2 pass | 2/2 pass |
| raindeer-draft | 1/1 pass | 3/3 pass |
| raindeer-verify | 1/1 pass | 3/3 pass |
| raindeer-small | 1/1 pass | 3/3 pass |
| raindeer-embed | 3/3 pass | — |
| raindeer-rerank | 2/2 pass | — |
| raindeer-ocr | 1/1 pass | 1/1 pass |

## Checks

| Alias | Check | Level | Result | Reason | Latency (s) | Attempts | Retries |
| --- | --- | --- | --- | --- | --- | --- | --- |
| raindeer-extract | json_schema | required | pass | valid on the first answer | 1.52 | 1 | 0 |
| raindeer-extract | tool_call | informational | pass | one call with valid arguments | 0.41 | 1 | 0 |
| raindeer-extract | finnish | informational | pass | 9 Finnish and 0 English stopwords in 37 words | 0.65 | 1 | 0 |
| raindeer-extract | long_context | required | pass | code found; 22287 prompt tokens of 32768 (68%) | 1.38 | 1 | 0 |
| raindeer-vision | json_schema | informational | pass | valid on the first answer | 0.52 | 1 | 0 |
| raindeer-vision | tool_call | informational | pass | one call with valid arguments | 0.49 | 1 | 0 |
| raindeer-vision | finnish | informational | pass | 5 Finnish and 0 English stopwords in 39 words | 0.47 | 1 | 0 |
| raindeer-vision | long_context | informational | pass | code found; 22287 prompt tokens of 32768 (68%) | 0.56 | 1 | 0 |
| raindeer-vision | vision_code | required | pass | code found in the answer | 1.21 | 1 | 0 |
| raindeer-explain | json_schema | informational | pass | valid on the first answer | 0.45 | 1 | 0 |
| raindeer-explain | tool_call | required | pass | one call with valid arguments | 0.47 | 1 | 0 |
| raindeer-explain | finnish | required | pass | 5 Finnish and 0 English stopwords in 46 words | 0.49 | 1 | 0 |
| raindeer-explain | long_context | informational | pass | code found; 22287 prompt tokens of 32768 (68%) | 1.82 | 1 | 0 |
| raindeer-draft | json_schema | informational | pass | valid on the first answer | 0.99 | 1 | 0 |
| raindeer-draft | tool_call | informational | pass | one call with valid arguments | 0.42 | 1 | 0 |
| raindeer-draft | finnish | required | pass | 6 Finnish and 0 English stopwords in 32 words | 0.50 | 1 | 0 |
| raindeer-draft | long_context | informational | pass | code found; 22287 prompt tokens of 32768 (68%) | 0.46 | 1 | 0 |
| raindeer-verify | json_schema | required | pass | valid on the first answer | 0.54 | 1 | 0 |
| raindeer-verify | tool_call | informational | pass | one call with valid arguments | 0.35 | 1 | 0 |
| raindeer-verify | finnish | informational | pass | 13 Finnish and 0 English stopwords in 69 words | 0.57 | 1 | 0 |
| raindeer-verify | long_context | informational | pass | code found; 9824 prompt tokens of 16384 (60%) | 0.49 | 1 | 0 |
| raindeer-small | json_schema | required | pass | valid on the first answer | 0.41 | 1 | 0 |
| raindeer-small | tool_call | informational | pass | one call with valid arguments | 0.40 | 1 | 0 |
| raindeer-small | finnish | informational | pass | 4 Finnish and 0 English stopwords in 30 words | 0.49 | 1 | 0 |
| raindeer-small | long_context | informational | pass | code found; 5608 prompt tokens of 8192 (68%) | 0.53 | 1 | 0 |
| raindeer-embed | embed_dimension | required | pass | 1024 dimensions, configured 1024 | 0.57 | 1 | 0 |
| raindeer-embed | embed_same_vector | required | pass | largest difference 0.0e+00 | 0.80 | 2 | 0 |
| raindeer-embed | embed_paraphrase | required | pass | cosine to the paraphrase 0.959, to the unrelated 0.335 | 0.43 | 1 | 0 |
| raindeer-rerank | rerank_finnish | required | pass | order [2, 0, 1], expected 2 first; 3 hit(s), expected 3; scores 2: 0.765, 0: 0.406, 1: 0.233 | 0.44 | 1 | 0 |
| raindeer-rerank | rerank_swedish | required | pass | order [1, 2], expected 1 first; 2 hit(s), expected 2; scores 1: 0.919, 2: 0.357 | 0.22 | 1 | 0 |
| raindeer-ocr | ocr_image | required | pass | code found, word recall 1.00, 1 page(s) | 1.35 | 1 | 0 |
| raindeer-ocr | ocr_pdf | informational | pass | code found, word recall 1.00, 1 page(s) | 1.35 | 1 | 0 |

## Finnish outputs for rating

### raindeer-extract (informational, pass)

>
>
> Hakijalle myönnettiin asumistukea 312,40 euroa kuukaudessa. Tuki maksetaan ajalle, joka alkaa 1. lokakuuta 2026 ja päättyy 30. syyskuuta 2027. Jos päätökseen ei ole tyytyväinen, muutosta voi hakea 30 päivän kuluessa siitä, kun päätös on tullut tiedoksia.

### raindeer-vision (informational, pass)

>
>
> Asumistukihakemukseen on myönnetty asumistukea 312,40 euroa kuukaudessa. Tuki on myönnetty ajalle 1. lokakuuta 2026 – 30. syyskuuta 2027. Päätökseen voi hakea muutosta kirjaamalla valituskirjeen 30 päivän kuluessa siitä, kun päätöstä on saatettu tiedoksi. Valitus osoitetaan sosiaalitoimisto- ja asuinpalvelukeskuksen esittelijälle.

### raindeer-explain (required, pass)

>
>
> Testi Henkilölle on myönnetty asumistukea 312,40 euroa kuukaudessa ajalle 1. lokakuuta 2026 – 30. syyskuuta 2027. Päätöksessä on huomioitu vuokra 780 euroa kuukaudessa ja yhden hengen ruokakunta. Jos päätökseen on tyytymätön, siitä voi hakea muutosta 30 päivän kuluessa päätöksen tiedoksisaannista. Muutoksenhaku tehdään esittämällä kirjallinen valitus Kelaan.

### raindeer-draft (required, pass)

>
>
> Asumistukea myönnettiin 312,40 euroa kuukaudessa. Tuki myönnettiin ajalle 1. lokakuuta 2026 – 30. syyskuuta 2027. Muutosta päätökseen voi hakea 30 päivän kuluessa siitä, kun päätös on tullut tiedoksiksi. Muutoksenhakemus ei ole maksullinen.

### raindeer-verify (informational, pass)

> Päätöksessä Testi Henkilölle myönnetään asumistuki 312,40 euroa kuukaudessa. Tuki maksetaan 1.10.2026–30.9.2027 välisenä tukijaksona, jonka aikana vuokra on 780,00 euroa kuukaudessa ja hakijan ruokakunnan koko on yksi henkilö. Jos haluat hakea muutosta päätökseen, voit tehdä sen 30 päivän kuluessa siitä, kun olet saanut päätöksen tiedoksesi. Muutoksenhakemus on toimitettava kirjallisesti omaan kunnan tai kaupungin sosiaalitoimeen, ja liitä mukaan hakemuksen kopio päätöksestä sekä mahdolliset perustelut.

### raindeer-small (informational, pass)

>
>
> Päätöksessä on myönnetty asumistukea 312,40 euroa kuukaudessa. Tukea maksetaan ajalle 1. lokakuuta 2026 – 30. syyskuuta 2027. Päätökseen voi hakea muutosta 30 päivän kuluessa siitä, kun päätöksen on saanut tiedoksensa.
