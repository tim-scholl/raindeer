# Model smoke report 2026-10-29

TEST: every input is synthetic and fictional. Suite v1, mode record, gateway localhost:4000, started 2026-10-29T13:34:09+02:00. Aliases: all.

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
| raindeer-extract | json_schema | required | pass | valid on the first answer | 1.18 | 1 | 0 |
| raindeer-extract | tool_call | informational | pass | one call with valid arguments | 0.60 | 1 | 0 |
| raindeer-extract | finnish | informational | pass | 4 Finnish and 0 English stopwords in 30 words | 0.77 | 1 | 0 |
| raindeer-extract | long_context | required | pass | code found; 22299 prompt tokens of 32768 (68%) | 0.58 | 1 | 0 |
| raindeer-vision | json_schema | informational | pass | valid on the first answer | 0.60 | 1 | 0 |
| raindeer-vision | tool_call | informational | pass | one call with valid arguments | 0.50 | 1 | 0 |
| raindeer-vision | finnish | informational | pass | 9 Finnish and 0 English stopwords in 54 words | 1.03 | 1 | 0 |
| raindeer-vision | long_context | informational | pass | code found; 22299 prompt tokens of 32768 (68%) | 0.48 | 1 | 0 |
| raindeer-vision | vision_code | required | pass | code found in the answer | 0.55 | 1 | 0 |
| raindeer-explain | json_schema | informational | pass | valid on the first answer | 0.71 | 1 | 0 |
| raindeer-explain | tool_call | required | pass | one call with valid arguments | 0.42 | 1 | 0 |
| raindeer-explain | finnish | required | pass | 7 Finnish and 0 English stopwords in 58 words | 0.93 | 1 | 0 |
| raindeer-explain | long_context | informational | pass | code found; 22299 prompt tokens of 32768 (68%) | 1.32 | 1 | 0 |
| raindeer-draft | json_schema | informational | pass | valid on the first answer | 0.57 | 1 | 0 |
| raindeer-draft | tool_call | informational | pass | one call with valid arguments | 0.46 | 1 | 0 |
| raindeer-draft | finnish | required | pass | 4 Finnish and 0 English stopwords in 31 words | 0.49 | 1 | 0 |
| raindeer-draft | long_context | informational | pass | code found; 22299 prompt tokens of 32768 (68%) | 0.59 | 1 | 0 |
| raindeer-verify | json_schema | required | pass | valid on the first answer | 0.48 | 1 | 0 |
| raindeer-verify | tool_call | informational | pass | one call with valid arguments | 0.32 | 1 | 0 |
| raindeer-verify | finnish | informational | pass | 6 Finnish and 0 English stopwords in 56 words | 0.54 | 1 | 0 |
| raindeer-verify | long_context | informational | pass | code found; 9824 prompt tokens of 16384 (60%) | 0.35 | 1 | 0 |
| raindeer-small | json_schema | required | pass | valid on the first answer | 2.76 | 1 | 0 |
| raindeer-small | tool_call | informational | pass | one call with valid arguments | 0.49 | 1 | 0 |
| raindeer-small | finnish | informational | pass | 6 Finnish and 0 English stopwords in 45 words | 0.97 | 1 | 0 |
| raindeer-small | long_context | informational | pass | code found; 5620 prompt tokens of 8192 (69%) | 0.41 | 1 | 0 |
| raindeer-embed | embed_dimension | required | pass | 1024 dimensions, configured 1024 | 0.98 | 1 | 0 |
| raindeer-embed | embed_same_vector | required | pass | largest difference 0.0e+00 | 0.59 | 2 | 0 |
| raindeer-embed | embed_paraphrase | required | pass | cosine to the paraphrase 0.959, to the unrelated 0.335 | 0.44 | 1 | 0 |
| raindeer-rerank | rerank_finnish | required | pass | order [2, 0, 1], expected 2 first; 3 hit(s), expected 3; scores 2: 0.766, 0: 0.408, 1: 0.232 | 0.54 | 1 | 0 |
| raindeer-rerank | rerank_swedish | required | pass | order [1, 2], expected 1 first; 2 hit(s), expected 2; scores 1: 0.919, 2: 0.357 | 0.21 | 1 | 0 |
| raindeer-ocr | ocr_image | required | pass | code found, word recall 1.00, 1 page(s) | 1.18 | 1 | 0 |
| raindeer-ocr | ocr_pdf | informational | pass | code found, word recall 1.00, 1 page(s) | 1.13 | 1 | 0 |

## Finnish outputs for rating

### raindeer-extract (informational, pass)

>
>
> Päätöksessä myönnettiin asumistukea 312,40 euroa kuukaudessa. Tukea maksetaan ajalta 1.10.2026–30.9.2027. Muutosta päätökseen voi hakea 30 päivän kuluessa siitä, kun päätös on tullut hakijalle tiedoksiksi.

### raindeer-vision (informational, pass)

>
>
> Tämä on keksitty testiasiakirja, joten se ei ole todellinen virallinen päätös. Siinä on päätetty myöntää asumistukea 312,40 euroa kuukaudessa. Tukijaksoksi on annettu 1. lokakuuta 2026–30. syyskuuta 2027, ja tukimäärään on vaikuttanut muun muassa huomioitu vuokra 780,00 euroa kuukaudessa. Muutosta päätökseen voi hakea 30 päivän kuluessa siitä, kun päätös on tullut tiedoksiasi.

### raindeer-explain (required, pass)

>
>
> Testipäätöksessä myönnettiin Testi Henkilölle asumistukea 312,40 euroa kuukaudessa.
>
> Tuki myönnettiin ajalle 1. lokakuuta 2026 – 30. syyskuuta 2027, ja päätöksessä huomioitiin vuokra 780,00 euroa kuukaudessa.
>
> Muutosta päätökseen voi hakea 30 päivän kuluessa siitä, kun päätöksestä on saatettu tiedoksi.
>
> Valitus on hyvä lähettää päätöksessä mainittuun asiointikohteeseen, ja hakijan nimi sekä tarkistuskoodi TEST-Z8JF-JZ33 voivat auttaa asian jäljittämisessä.

### raindeer-draft (required, pass)

>
>
> Päätöksessä myönnettiin Testi Henkilölle asumistukea 312,40 euroa kuukaudessa.  
> Määrätty tukijakso on 1.10.2026–30.9.2027.  
> Muutosta päätökseen voi hakea 30 päivän kuluessa siitä, kun päätöksestä on tullut tiedoksi.

### raindeer-verify (informational, pass)

> Päätöksessä myönnettiin hakijalle Testi Henkilölle asumistukea 312,40 euroa kuukaudessa. Tukia maksetaan 1.10.2026–30.9.2027, kun vuokra on 780,00 euroa kuukaudessa ja ruokakunnan koko on yksi. Jos haluat tehdä muutoksenhaun, se on tehtävä viimeistään 30 päivää päätöksen tiedoksisaannista (15.09.2026). Muutoksenhaku tehdään kirjallisesti ja liitetään mukaan päätöksen tarkistuskoodi TEST‑Z8JF‑JZ33.

### raindeer-small (informational, pass)

>
>
> Testipäätöksessä myönnettiin asumistukea 312,40 euroa kuukaudessa ja huomioitiin 780,00 euron kuukausivuokra yhden hengen ruokakunnalle. Asumistukea maksetaan 1. lokakuuta 2026 alkaen 30. syyskuuta 2027 saakka. Päätökseen voi hakea muutosta 30 päivän kuluessa siitä, kun päätöksestä on tullut tiedoksi. Päätöksen tarkistuskoodi on TEST-Z8JF-JZ33.
