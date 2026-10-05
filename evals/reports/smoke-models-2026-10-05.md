# Model smoke report 2026-10-05

TEST: every input is synthetic and fictional. Suite v1, mode record, gateway localhost:4000, started 2026-10-05T11:57:44+03:00. Aliases: all.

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
| raindeer-rerank | skipped: not mapped until phase 5 | — |
| raindeer-ocr | 1/1 pass | 1/1 pass |

## Checks

| Alias | Check | Level | Result | Reason | Latency (s) | Attempts | Retries |
| --- | --- | --- | --- | --- | --- | --- | --- |
| raindeer-extract | json_schema | required | pass | valid on the first answer | 2.28 | 1 | 0 |
| raindeer-extract | tool_call | informational | pass | one call with valid arguments | 0.76 | 1 | 0 |
| raindeer-extract | finnish | informational | pass | 5 Finnish and 0 English stopwords in 34 words | 2.34 | 1 | 0 |
| raindeer-extract | long_context | required | pass | code found; 22263 prompt tokens of 32768 (68%) | 0.69 | 1 | 0 |
| raindeer-vision | json_schema | informational | pass | valid on the first answer | 2.02 | 1 | 0 |
| raindeer-vision | tool_call | informational | pass | one call with valid arguments | 0.79 | 1 | 0 |
| raindeer-vision | finnish | informational | pass | 15 Finnish and 0 English stopwords in 70 words | 4.41 | 1 | 0 |
| raindeer-vision | long_context | informational | pass | code found; 22263 prompt tokens of 32768 (68%) | 0.67 | 1 | 0 |
| raindeer-vision | vision_code | required | pass | code found in the answer | 1.33 | 1 | 0 |
| raindeer-explain | json_schema | informational | pass | valid on the first answer | 1.99 | 1 | 0 |
| raindeer-explain | tool_call | required | pass | one call with valid arguments | 0.79 | 1 | 0 |
| raindeer-explain | finnish | required | pass | 13 Finnish and 0 English stopwords in 61 words | 3.04 | 1 | 0 |
| raindeer-explain | long_context | informational | pass | code found; 22263 prompt tokens of 32768 (68%) | 0.67 | 1 | 0 |
| raindeer-draft | json_schema | informational | pass | valid on the first answer | 2.23 | 1 | 0 |
| raindeer-draft | tool_call | informational | pass | one call with valid arguments | 0.77 | 1 | 0 |
| raindeer-draft | finnish | required | pass | 6 Finnish and 0 English stopwords in 39 words | 2.12 | 1 | 0 |
| raindeer-draft | long_context | informational | pass | code found; 22263 prompt tokens of 32768 (68%) | 0.62 | 1 | 0 |
| raindeer-verify | json_schema | required | pass | valid on the first answer | 14.07 | 1 | 0 |
| raindeer-verify | tool_call | informational | pass | one call with valid arguments | 0.76 | 1 | 0 |
| raindeer-verify | finnish | informational | pass | 11 Finnish and 0 English stopwords in 47 words | 1.80 | 1 | 0 |
| raindeer-verify | long_context | informational | pass | code found; 11143 prompt tokens of 16384 (68%) | 3.33 | 1 | 0 |
| raindeer-small | json_schema | required | pass | valid on the first answer | 9.73 | 1 | 0 |
| raindeer-small | tool_call | informational | pass | one call with valid arguments | 0.82 | 1 | 0 |
| raindeer-small | finnish | informational | pass | 7 Finnish and 0 English stopwords in 79 words | 1.64 | 1 | 0 |
| raindeer-small | long_context | informational | pass | code found; 5584 prompt tokens of 8192 (68%) | 0.87 | 1 | 0 |
| raindeer-embed | embed_dimension | required | pass | 1024 dimensions, configured 1024 | 0.19 | 1 | 0 |
| raindeer-embed | embed_same_vector | required | pass | largest difference 0.0e+00 | 0.65 | 2 | 0 |
| raindeer-embed | embed_paraphrase | required | pass | cosine to the paraphrase 0.921, to the unrelated 0.475 | 0.20 | 1 | 0 |
| raindeer-rerank | — | — | skip | not mapped until phase 5 | 0.00 | 0 | 0 |
| raindeer-ocr | ocr_image | required | pass | code found, word recall 1.00, 1 page(s) | 1.47 | 1 | 0 |
| raindeer-ocr | ocr_pdf | informational | pass | code found, word recall 1.00, 1 page(s) | 1.44 | 1 | 0 |

## Finnish outputs for rating

### raindeer-extract (informational, pass)

> Asumistukihakemukseen myönnettiin 312,40 euroa kuukaudessa. Tuki on voimassa kymmenen vuoden ajan alkavaan 1. lokakuuta 2026 ja päättyy 30. syyskuuta 2027. Mikäli päätökseen ei ole tyytyväinen, muutosvoimaa voi hakea 30 päivän kuluessa päätöksen tiedoksisaannista.

### raindeer-vision (informational, pass)

> Asumistukea myönnettiin testihakijalle 312,40 euroa kuukaudessa kymmenen vuoden alkuvuodesta, ja tukijakso ulottuu ajalle 1. lokakuuta 2026 alkaen 30. syyskuuta 2027 loppuun. Päätös perustuu yhden hengen ruokakuntaan ja huomioituihin 780 euron kuukausivuokraan, vaikka asiakirja onkin nimenomaisesti merkitty keksityksi testidokumengiksi. Jos päätökseen ei tyydy, siihen voi hakea muutosta kirjallisesti tai sähköisesti 30 päivän kuluessa siitä, kun päätös on tullut tiedoksisaantiasiakkaalle. Muistathan, että kyseessä on vain esimerkki, eikä se ole virallinen viranomaispäätös.

### raindeer-explain (required, pass)

> Asumistukea myönnettiin 312,40 euroa kuukaudessa ajalle, joka alkaa 1. lokakuuta 2026 ja päättyy 30. syyskuuta 2027.
>
> Päätöksessä on huomioitu kuukausivuokra 780,00 euroa, ja tukijakso on tarkoitettu yhden hengen ruokakunnalle.
>
> Jos haluat hakea muutosta tässä määrättyyn tukeen, sinun on jätettävä valitus 30 päivän kuluessa siitä, kun sait päätöksen tiedoksi.
>
> Tämä on kokeiluasiakirja, ja kaikki mainitut tiedot sekä päätös ovat keksittyjä.

### raindeer-draft (required, pass)

> Testi Henkilölle myönnettiin asumistukea 312,40 euroa kuukaudessa. Tämä tuki on voimassa ajalta 1. lokakuuta 2026 ja 30. syyskuuta 2027. Määräykseen voi hakea muutosta 30 päivän kuluessa siitä, kun päätös on tullut hakijalle tiedoksi. Tarkistuskoodi on TEST-Z8JF-JZ33.

### raindeer-verify (informational, pass)

> Tässä on päätöksen selitys selkeällä suomen kielellä:
>
> Sinulle on myönnetty asumistuki 312,40 euroa kuukaudessa vuokra-asumisesi tueksi. Tukijakso on voimassa 1.10.2026 – 30.9.2027. Mikäli et ole samaa mieltä päätöksen kanssa, voit hakea sitä muutettua 30 päivän kuluessa siitä, kun olet saanut päätöksen tiedoksi.

### raindeer-small (informational, pass)

> Päätöksessä myönnetään testihenkilölle asumistukea summassa 312,40 euroa kuukaudessa jaksolle 1. lokakuuta 2026 välisenä aikana 30. heinäkuuta 2027 loppuun lukien. Tukin määrä on laskettu huomioiden kuvitteellisen vuokran 780 euroa kuukaudessa ja sen, että taloudenhoidon vastuullaan olevia henkilöitä on yksin yksi. 
>
> Muutoksenhakua harjoitetaan hakeudumalla viranomaiselle, jolta päätös perään, enintään 30 päivän kuluessa siitä, milloin päätös on tiedoksi annettu hakijalle. Hakemuksessa tulee selittää perusteellisesti, miksi alkuperäisen päätöksen katsoa olevan virheellinen tai epäoikeudenmukainen, jotta asia voidaan tarkastella uudelleen riippumatta hakeudutaan tekemään muutoshaku.
