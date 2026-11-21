# Reference data for the rules engine (phase 6)

Public sources fetched once in the phase 6 planning session (2026-11-10), so the run and the
tests need no network. Nothing here is personal data. The parameter seed checks its quotes
against these files (ADR-0021 amendment 2026-11-10), and the reference tables of
`engines/rules` are generated from them (task 6.2).

| Path | Source | Read | Licence |
| --- | --- | --- | --- |
| `finlex/2024-144/fin@20250965.xml.gz` | Finlex open data API, consolidated Valtioneuvoston asetus toimeentulotuen tarpeellisen suuruisten asumismenojen määrästä 144/2024, as amended by 965/2025: annex "Perustoimeentulotuessa hyväksyttävien asumismenojen kuntakohtaiset rajat 1.1.–31.12.2026" | 2026-11-10 | CC BY 4.0 |
| `finlex/2024-144/fin@20260765.xml.gz` | The same decree as amended by 765/2026 (in force 1.12.2026): the annex for 1.1.–31.12.2027 | 2026-11-10 | CC BY 4.0 |
| `finlex/2002-1290/fin@20260629.xml.gz` | Finlex open data API, consolidated Työttömyysturvalaki 1290/2002 after 629/2026: 4 luku 5 § (50 % of earned income), 6 luku 1 § (perusosa 33,33 EUR at the index level of January 2019, 14 luku 1 §; Kela pays the indexed 37,21 EUR) and 2 § 3 mom (21,5 days a month). Not in the corpus registry; quoted as an external source | 2026-11-10 | CC BY 4.0 |
| `statfi/municipalities-2026.json` | Statistics Finland classification API: municipalities 1.1.2026 (`kunta_1_20260101`) with their regions (`maakunta_1_20260101`), 308 codes, 292 on the mainland | 2026-11-10 | CC BY 4.0 |
| `kela/asumismenojen-ylarajat.txt` | kela.fi/asumismenojen-ylarajat, "Sivu päivitetty 26.9.2026": maximum housing costs per municipality group, water and heating amounts, the basic deductible formula | 2026-11-10 | excerpt, © Kela |
| `kela/yleistuki.txt` | kela.fi/yleistuki, "Sivu päivitetty 3.11.2026": the full daily amount 37,21 EUR, the 311 EUR income limit | 2026-11-10 | excerpt, © Kela |
| `kela/saitko-toita.txt` | kela.fi/saitko-toita, "Sivu päivitetty 28.10.2026": each euro of wages reduces yleistuki by 50 cents | 2026-11-10 | excerpt, © Kela |
| `kela/toimeentulotuki-ohje.txt` | Kela's benefit guideline "Toimeentulotuki 30.10.2026" (kela.fi/etti/Toimeentulotuki.pdf), 1.1.4 Perusosan määrä, pages 15–16 | 2026-11-10 | excerpt, © Kela |
| `kela/opintotuki-tulot-korkeakoulu.txt` | kela.fi/tulojen-vaikutus-korkeakoulussa, "Sivu päivitetty 26.9.2026": the study grant's annual income limits for 2025 and 2026 (1 118 and 3 355 EUR a month, 374 EUR tolerance), the income counted, the recovery table (steps of 2 237 EUR) and the 7,5 % surcharge, Kela's worked example (phase 12 planning) | 2026-11-21 | excerpt, © Kela |
| `kela/opintotuki-palautus-korkeakoulu.txt` | kela.fi/opintotuen-peruminen-ja-palauttaminen-korkeakoulussa, "Sivu päivitetty 29.9.2026": whole months, study grant and housing supplement together, the smallest months first, the return by 30 April of the following year (phase 12 planning) | 2026-11-21 | excerpt, © Kela |

The Kela files are short excerpts (the lines the seed quotes), kept as served so a quote can be
checked character for character. Refetching: the Finlex API URLs follow
`corpus/finlex.py` (`/akn/fi/act/statute-consolidated/<year>/<number>/fin@<version>`); a newer
version is a new file next to these, never an edit.

Reference calculations from Kela's own calculators, for the engine's tests: 
`evals/golden/rules/kela-calculators-2026-11-10.yaml`.
