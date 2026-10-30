# Model smoke report 2026-10-29

TEST: every input is synthetic and fictional. Suite v1, mode live, gateway localhost:4000, started 2026-10-29T13:23:08+02:00. Aliases: all.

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
| raindeer-extract | json_schema | required | pass | valid on the first answer | 0.87 | 1 | 0 |
| raindeer-extract | tool_call | informational | pass | one call with valid arguments | 0.50 | 1 | 0 |
| raindeer-extract | finnish | informational | pass | 4 Finnish and 0 English stopwords in 39 words | 0.99 | 1 | 0 |
| raindeer-extract | long_context | required | pass | code found; 22299 prompt tokens of 32768 (68%) | 1.63 | 1 | 0 |
| raindeer-vision | json_schema | informational | pass | valid on the first answer | 0.65 | 1 | 0 |
| raindeer-vision | tool_call | informational | pass | one call with valid arguments | 0.51 | 1 | 0 |
| raindeer-vision | finnish | informational | pass | 3 Finnish and 0 English stopwords in 35 words | 0.76 | 1 | 0 |
| raindeer-vision | long_context | informational | pass | code found; 22299 prompt tokens of 32768 (68%) | 0.53 | 1 | 0 |
| raindeer-vision | vision_code | required | pass | code found in the answer | 1.68 | 1 | 0 |
| raindeer-explain | json_schema | informational | pass | valid on the first answer | 0.61 | 1 | 0 |
| raindeer-explain | tool_call | required | pass | one call with valid arguments | 0.44 | 1 | 0 |
| raindeer-explain | finnish | required | pass | 6 Finnish and 0 English stopwords in 37 words | 0.79 | 1 | 0 |
| raindeer-explain | long_context | informational | pass | code found; 22299 prompt tokens of 32768 (68%) | 0.62 | 1 | 0 |
| raindeer-draft | json_schema | informational | pass | valid on the first answer | 0.62 | 1 | 0 |
| raindeer-draft | tool_call | informational | pass | one call with valid arguments | 0.40 | 1 | 0 |
| raindeer-draft | finnish | required | pass | 10 Finnish and 0 English stopwords in 61 words | 1.00 | 1 | 0 |
| raindeer-draft | long_context | informational | pass | code found; 22299 prompt tokens of 32768 (68%) | 0.77 | 1 | 0 |
| raindeer-verify | json_schema | required | pass | valid on the first answer | 0.54 | 1 | 0 |
| raindeer-verify | tool_call | informational | pass | one call with valid arguments | 0.52 | 1 | 0 |
| raindeer-verify | finnish | informational | pass | 7 Finnish and 0 English stopwords in 43 words | 0.70 | 1 | 0 |
| raindeer-verify | long_context | informational | pass | code found; 11177 prompt tokens of 16384 (68%) | 0.43 | 1 | 0 |
| raindeer-small | json_schema | required | pass | valid on the first answer | 0.64 | 1 | 0 |
| raindeer-small | tool_call | informational | pass | one call with valid arguments | 0.71 | 1 | 0 |
| raindeer-small | finnish | informational | pass | 4 Finnish and 0 English stopwords in 35 words | 0.80 | 1 | 0 |
| raindeer-small | long_context | informational | pass | code found; 5620 prompt tokens of 8192 (69%) | 0.81 | 1 | 0 |
| raindeer-embed | embed_dimension | required | pass | 1024 dimensions, configured 1024 | 0.54 | 1 | 0 |
| raindeer-embed | embed_same_vector | required | pass | largest difference 0.0e+00 | 0.65 | 2 | 0 |
| raindeer-embed | embed_paraphrase | required | pass | cosine to the paraphrase 0.959, to the unrelated 0.335 | 1.41 | 1 | 0 |
| raindeer-rerank | rerank_finnish | required | pass | order [2, 0, 1], expected 2 first; 3 hit(s), expected 3; scores 2: 0.766, 0: 0.408, 1: 0.232 | 1.22 | 1 | 0 |
| raindeer-rerank | rerank_swedish | required | pass | order [1, 2], expected 1 first; 2 hit(s), expected 2; scores 1: 0.919, 2: 0.357 | 0.25 | 1 | 0 |
| raindeer-ocr | ocr_image | required | pass | code found, word recall 1.00, 1 page(s) | 1.26 | 1 | 0 |
| raindeer-ocr | ocr_pdf | informational | pass | code found, word recall 1.00, 1 page(s) | 1.27 | 1 | 0 |

## Finnish outputs for rating

### raindeer-extract (informational, pass)

>
>
> Antamassasi testipäätöksessä myönnettiin Testi Henkilölle asumistuki, joka on 312,40 euroa kuukaudessa.
>
> Tukijakso on 1. lokakuuta 2026 – 30. syyskuuta 2027, ja päätöksessä huomioitiin 780,00 euron kuukausivuorada yhden hengen ruokakunnalle.
>
> Muutosta päätökseen voi hakea 30 päivän kuluessa päätöksen tiedoksisaannista.

### raindeer-vision (informational, pass)

>
>
> Testiasiakirjan mukaan Testi Henkilölle myönnettiin asumistukea 312,40 euroa kuukaudessa.
> Tuki myönnettiin ajalle 1.10.2026–30.9.2027.
> Päätökseen voidaan hakea muutosta 30 päivän kuluessa päätöksen tiedoksisaannista.
> Asiakirja on keksitty testiasiakirja eikä oikea viranomaispäätös.

### raindeer-explain (required, pass)

>
>
> Tässä testi-asiakirjassa on päätetty myöntää Testi Henkilölle asumistukea 312,40 euroa kuukaudessa.  
> Tukijakso on 1. lokakuuta 2026 alkaen ja 30. syyskuuta 2027 loppuun.  
> Muutosta päätökseen voi hakea 30 päivän kuluessa siitä, kun päätökset on saatu tietoonsa.

### raindeer-draft (required, pass)

>
>
> Testiasiakirjan mukaan Testi Henkilölle myönnettiin asumistukea 312,40 euroa kuukaudessa.  
> Tuki koskee jaksoa 1. lokakuuta 2026 alkaen 30. syyskuuta 2027 saakka, ja päätöksessä huomioitiin vuokra 780,00 euroa kuukaudessa sekä perheen koko yksi.  
> Päätökseen voi hakea muutosta 30 päivän kuluessa siitä, kun päätös on tullut hakijalle tiedoksi.  
> Asiakirja on merkitty testitiedoksi, joten sen sisältöä ei tule pitää oikeana voimassa olevana päätöksenä.

### raindeer-verify (informational, pass)

>
>
> Tässä keksityssä testipäätöksessä myönnettiin Testi Henkilölle asumistukea 312,40 euroa kuukaudessa. Tukijakso alkoi 1. lokakuuta 2026 ja päättyy 30. syyskuuta 2027, ja tukena huomioitiin 780,00 euron kuukausivuora yhdelle henkilölle. Muutosta päätökseen voi hakea 30 päivän kuluessa siitä, kun päätös on tullut tiedoksisi.

### raindeer-small (informational, pass)

>
>
> Keksityssä testipäätöksessä Testi Henkilölle myönnettiin asumistukea 312,40 euroa kuukaudessa.  
> Tukijaksoksi määrättiin 1.10.2026–30.9.2027, ja päätöksessä huomioitiin vuokra 780,00 euroa kuukaudessa.  
> Päätökseen voi hakea muutosta 30 päivän kuluessa sen tiedoksisaannista.
