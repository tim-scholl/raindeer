# rAIndeer — product concept, feasibility and technical stack

Revised Sep 25, 2026

## Summary verdict

The product is feasible, but not as an integration product. Almost no personal data flows through APIs a private third party can use today.

The durable design is **user-side capture + public-knowledge corpus + deterministic rules engine + LLM explanation layer**. The user brings their documents; the product reads, explains, simulates, monitors and drafts. Nothing acts on the user's behalf.

In product terms, rAIndeer is **a case file that fills itself from the user's documents**, organised as Understand, Explore and Act. See Product concept, User flow and Object model below. The Finnish tagline stays: "Tiedä, mihin sinulla on oikeus."

Two public-sector developments in 2026–2027 could turn it into a much stronger integrated product:

- **Digi ensin, phase 2:** private digital mailboxes may display authority mail via a DVV interface. Decisions would then arrive automatically, with delivery dates.
- **EUDI wallet:** DVV's wallet launches in December 2026. Later, users could present verified status attributes to the app.

Rule volatility is both the biggest maintenance cost and the strongest value proposition. Yleistuki started 1 May 2026, toimeentulotuki changed 1 February 2026, and more changes are proposed from 1 August 2026.

## Product concept

The case file is the product. The views show it, the chat answers questions about it, and drafts act on it. It is not a chat product with extra panels.

### What it provides

| Part | What the user gets | Where in the app |
| --- | --- | --- |
| Intake (background) | Documents and answers become facts in the file, each with its source | Documents, Your file |
| Understand | What is happening now — decisions, benefits, deadlines, obligations — in euros and dates | Now, Benefits, Timeline, Documents |
| Explore | What would happen if something changed: a job, a move, a household change, studies | What if |
| Act | What the user has to send, prepared and tracked until answered | Drafts |

Chat is available everywhere, scoped to what the user is looking at. It is one way in, not the place where results live.

### Design principles

- **Agents propose, users confirm, engines compute.** Extracted facts, detected deadlines and household changes need confirmation. Amounts and dates come from the rules and deadline engines, never from the model (one exception since 2026-11-14: the What if assistant's labelled AI estimates, ADR-0033).
- **Buttons and chat call the same commands.** "Draft request" on a decision card and "help me appeal this" in chat create the same draft object.
- **LLM text never becomes an object directly.** Models fill validated schemas or call typed tools. Their prose is explanation or draft text inside a structure the system controls.
- **Finite, visible catalogs.** Supported documents, benefits, scenario types and draft types are listed openly. Questions are open; actions are bounded. Out-of-scope requests get an honest refusal and a referral.
- **Every capability has a non-chat entry point.** If something can only be done by chatting, it isn't finished.
- **Every value shows its origin:** from a document, calculated, estimated, told by the user, or unknown.
- **Calm urgency.** Days remaining instead of alarms; escalate the channel (in-app, push, SMS), not the tone.

### MVP scope

One life situation: unemployed, renting, possibly on toimeentulotuki. Benefits covered: yleistuki, housing allowance, basic toimeentulotuki.

- **Documents v1:** Kela decisions, Incomes Register extract, payslip, rental agreement, employment services letters, invoices and receipts.
- **Scenario types v1:** take a job, job ends, move or rent change, household change.
- **Draft types v1:** reconsideration request, change report, data request (GDPR Art. 15), benefit application preparation, request for a decision's grounds, reply to a request for more information.

The screens are sketched in the clickable [rAIndeer prototype v1](https://claude.ai/artifact/2mV2fTxD5KUUHwhN8xjJfD) (desktop and mobile).

## User flow

Persona: Aleksi, 34, Tampere. His earnings-related allowance ended in April 2026; he is now on yleistuki with a part-time job and rents a one-bedroom flat for 780 €.

1. **Signup (about 2 min).** Bank ID once via the FTN broker, then a passkey for daily logins. One screen states the deal: rAIndeer reads what you give it, never logs in anywhere for you, and never sends anything on your behalf. He picks a language and plain-language preference.
2. **Onboarding interview (about 5 min).** A guided questionnaire, one question per screen: household, housing and rent, main situation, current benefits, recent large expenses. Answers become facts marked "You told us". First result before any upload: "Three benefits likely apply to you; one you may not be claiming."
3. **Bringing documents (about 10 min).** A checklist tailored to the answers, with where-to-find instructions: OmaKela decisions, Incomes Register extract, rental agreement, payslip, the dental invoice. Upload via the phone's share sheet or forward to a personal intake address. Each document is classified and extracted, then shown for a quick fact review.
4. **First Now view.** Built entirely by intake, cross-checks and engines — no chat needed (see the table below).
5. **Understand → Explore → Act.** He reads the decision, asks the scoped chat whether reconsideration is worth it, and tracks the deadline. He starts the reconsideration draft from the decision card, fills one missing field, submits it himself in OmaKela, and marks it submitted.
6. **Ongoing loop.** Reminders; new decisions shown as differences; life changes explored in What if and turned into obligations once confirmed; a 30-second monthly check-in; findings when rules change. Export or full deletion at any time.

| Card on the first Now view | How it was created |
| --- | --- |
| Housing allowance revised | Finding from ingesting the decision; the rules engine reproduced the 412 € |
| Possible income mismatch | Cross-check: income in the decision vs. the Incomes Register extract |
| Deadline found: 23 October | Deadline engine, from extracted appeal instructions and the sending date; waits for "Track" |
| September pay lower than estimated | Payslip compared with the decision's income estimate |
| Maybe eligible: toimeentulotuki | Rules engine on the onboarding answer, the invoice and income |
| Expected in October: 1 245 € | Calculated from confirmed decisions |

## Object model

The case file is a set of typed objects. Every object belongs to one user, carries its origin chain, and has a status.

| Object | What it is | Created by | Appears in |
| --- | --- | --- | --- |
| Document | An uploaded or received file, stored encrypted | Upload, email intake, later digipost | Documents |
| Fact | One piece of the situation (rent, household, income) with validity period and source | Extraction (proposed), onboarding, user edit | Your file, provenance badges |
| Decision | A structured authority decision: authority, benefit, period, amount, grounds, legal basis, appeal instructions | Extraction from a Document | Documents, decision detail |
| Benefit | Status per benefit: paid, changed, maybe eligible, ended, not relevant | Rules engine over facts and decisions | Benefits, Now |
| Deadline | A date by which the user must act, with the rule that produced it | Deadline engine | Timeline, Now |
| Obligation | A recurring duty such as job applications or income reporting | Deadline engine, confirmed scenarios | Timeline |
| Finding | A proposal to review: new decision, mismatch, deadline, possible entitlement, rule change | Intake pipeline, cross-checks, rules engine | Now (findings inbox) |
| Scenario | A saved what-if with inputs and computed results | User form or chat tool call | What if |
| Draft | A prepared document of a catalog type, with a status | User button or chat tool call | Drafts |
| Citation | A link from a claim to a specific corpus section version | Retrieval and verifier | Wherever claims appear |
| Event | Append-only record of every command and who issued it | Command layer | Audit, "why do you think…" answers |

### Lifecycle and commands

- Facts, deadlines and findings start as **proposed** and become **confirmed** or **dismissed** by the user.
- Drafts move through drafting → ready → submitted by you → awaiting reply → answered.
- Every change goes through a typed command, e.g. `confirm_fact`, `dismiss_finding`, `track_deadline`, `create_draft`, `advance_draft_status`, `save_scenario`, `confirm_life_event`. The UI calls commands directly; agents get them as tools, with a propose flag where confirmation is required.

```mermaid
flowchart TD
  A[Document arrives<br/>extracted to schema] --> C
  B[Button or form<br/>user action] --> C
  Q[Chat request<br/>agent tool call] --> C
  C[Command layer<br/>typed, validated, logged] --> R[Rules engine<br/>amounts, eligibility]
  C --> T[Deadline engine<br/>dates, reminders]
  R --> P[Proposal<br/>user confirms]
  T --> P
  P --> F[Case file<br/>objects with sources]
  F --> V[Now, Benefits, Timeline, What if, Drafts]
```

## Data availability: public knowledge

Public knowledge — the rules themselves — is in good shape, better than in most EU countries.

**Finlex (legislation).** Finlex offers a REST API and daily bulk packages in Akoma Ntoso XML. No registration or authentication is required. A June 2026 update added a `latest` value that returns the newest temporal version. Point-in-time versions let the product answer "what was the law when my decision was made". [Finlex open data](https://www.finlex.fi/fi/avoin-data) · [integration guide](https://www.finlex.fi/fi/avoin-data/integraation-pikaopas)

**Palvelutietovaranto (PTV).** PTV provides structured service descriptions for authorities, municipalities and wellbeing services counties. It is mid-migration: users must move to API version 12 by 2027 at the latest, and the new search APIs require an API key. [PTV API reform clinic, Apr 2026](https://cdn.verkkopalvelu.suomi.fi/files/PTV-rajapintauudistuksen%20klinikka%20pe%2024.4.2026-60ab11ebdf62eadee3d9ec3dcfe868a8.pdf)

**Kela.** Kela's open data is aggregate statistics only, with small cells suppressed. Useful for take-up estimates, not individual cases. [Kela on avoindata.fi](https://avoindata.suomi.fi/data/fi/organization/kela) The bigger asset is crawlable content: benefit pages, calculators, and Kela's published benefit guidelines (etuusohjeet). Those guidelines show how caseworkers actually apply the law.

**SISU microsimulation model.** Statistics Finland's model code is freely downloadable and supports example calculations for user-defined households. It currently runs only on SAS; an R port has a beta planned for early 2027. Use it as a validation oracle for the product's own calculators, not as the runtime engine. [SISU download](https://stat.fi/fi/palvelut/palvelut-tutkijoille/sisu-mikrosimulointimalli/mallin-lataus-ja-kaytto) · [SISU overview](https://stat.fi/fi/palvelut/palvelut-tutkijoille/sisu-mikrosimulointimalli)

## Data availability: personal data

There is no general consent-based API into Kela, Vero or municipal systems for a private service. The brief's constraints hold.

**Tulorekisteri (Incomes Register).** Only authorities and other parties with a statutory right may use its data. [Vero: about the register](https://www.vero.fi/tulorekisteri/tietoa-meist%C3%A4/) But the user can download an extract of all wages, pensions and benefits reported for them. That includes payments from unemployment funds and pension companies — the actors without mandate support. One user-downloaded PDF becomes a near-universal payment ledger. Social assistance payments are not reported there, so that gap is covered by Kela decisions.

**Suomi.fi-valtuudet (mandates).** Individuals can authorise another person or organisation to act for them. Using this means staff log in and act, which contradicts the positioning. Keep it as a possible future "human advisor" tier. [Suomi.fi-valtuudet overview](https://rotary.fi/hyvinkaa/wp-content/uploads/sites/82/2024/04/SuomifiValtuudet.pdf)

**Kanta (health data).** A real API exists: Kanta can release patient data to a wellness app the citizen uses. [Kanta wellness-app API status, Sep 2025](https://www.hl7.fi/wp-content/uploads/Hyvinvointisovellusten-Kanta-rajapinnat-kuulumiset.pdf) The app must meet THL regulations 4/2024 and 5/2024, including the profile for apps using client data. [Draft requirements](https://hl7.fi/wp-content/uploads/LUONNOS-Hyvinvointisovellusten-rajapintaa-potilastietoihin-koskevat-vaatimukset-ja-toiminnalliset-m%C3%A4%C3%A4rittelyt-20.9.2024.pdf) Relevant for sickness, rehabilitation and disability benefits. A phase-3 item.

**PSD2 and FIDA.** PSD2 account information via a licensed aggregator is available now and shows Kela and fund payments arriving. FIDA would extend this to insurance and pension data, but was still in trilogue in April 2026. [Council non-paper, Apr 2026](https://data.consilium.europa.eu/doc/document/WK-5041-2026-INIT/en/pdf) Don't plan around FIDA before about 2028.

### Developments that could change the picture

**Digi ensin: private digital mailboxes.** Since 2026, adults who use authority e-services receive authority mail in Suomi.fi Messages by default. [Työmarkkinatori](https://tyomarkkinatori.fi/uutiset/viranomaisposti-toimitetaan-ensisijaisesti-digitaalisesti-vuoden-2026-alusta-alkaen) A proposed amendment would let those notices appear in private digipost services that contract with DVV and meet strict security requirements. [Valtioneuvosto](https://valtioneuvosto.fi/-/10623/viranomaisposti-on-jatkossa-mahdollista-saada-myos-kaupallisiin-digipostipalveluihin) DVV's target is for citizens to choose their mailbox during 2026–2027. [DVV survey, Nov 2025](https://cdn.verkkopalvelu.suomi.fi/files/DVV_Digi%20ensin_Organisaatiokysely_hyvinvointialueet%202025-3958c18bf24f35af37d4839433133b8d.pdf) Becoming or partnering with such a service would deliver decisions automatically, with legal delivery dates. **This should be a core strategic bet.**

**EUDI wallet.** DVV plans to release the wallet in December 2026, with a police-issued digital identity card. [Verkkouutiset](https://www.verkkouutiset.fi/a/verkossa-tunnistautuminen-muuttuu-taysin-nama-uudistukset-tulevat-ensi-vuonna/) First it helps with login and identity. Later, if authorities issue status attestations, users could share verified facts without the product touching authority systems.

## Data source overview

Six sources are usable today without a partnership; the rest need a licence, certification or pending legislation.

| Source | Access today | Best use | Phase |
| --- | --- | --- | --- |
| Finlex open data API | Open, no registration | Versioned legal corpus, citations | MVP |
| Kela web content + etuusohjeet | Crawlable | Application rules, knowledge base | MVP |
| PTV API (v12) | Open, API key | Services by municipality and region | MVP |
| Kela, OmaVero, tulorekisteri PDFs | User download | Core personal data | MVP |
| GDPR Art. 15 / Julkisuuslaki 12 § requests | Always available | Funds, pension companies, insurers, ulosotto | MVP |
| SISU model | Open code (SAS; R beta 2027) | Validation oracle for calculators | MVP (testing) |
| PSD2 aggregator | Licensed partner | Payment verification, income tracking | Phase 2 |
| Digipost via DVV | Legislation pending, 2026–27 | Automatic decision intake | Phase 2–3 |
| Kanta wellness-app API | THL certification | Health-dependent benefits | Phase 3 |
| EUDI wallet attestations | Wallet from Dec 2026 | Login, verified status attributes | Phase 3 |

## Technical stack

LLM agents explain, extract and draft; **numbers and dates come from deterministic services**. In this domain the worst failure is a confidently wrong euro amount or deadline.

```mermaid
flowchart TD
  W[Next.js PWA<br/>dashboard + scoped chat] --> API[FastAPI<br/>command layer + chat stream]
  API --> DB[(Postgres + pgvector<br/>case file, corpus, jobs)]
  API --> S3[(Object storage<br/>encrypted documents)]
  API --> WK[Worker<br/>intake, engines, reminders]
  WK --> DB
  API --> GW[LiteLLM gateway<br/>model aliases per role]
  WK --> GW
  GW --> LM[Local models<br/>Ollama, vLLM]
  GW --> CM[Cloud model<br/>EU region]
  API --> ID[Keycloak<br/>+ FTN broker]
  GW --> LF[Langfuse tracing]
```

Agents are workers behind the command layer: they fill schemas and call typed tools, and the case file is their shared state. They never talk to each other in free form. The [implementation plan](https://claude.ai/code/artifact/42bcf273-dba4-4df7-8a88-81aa3e1134cc) has the full setup.

### Frontend

- **Decided:** a custom Next.js PWA assembled from components — assistant-ui + AI SDK for chat, shadcn/ui for accessible primitives.
- Not built on a complete chat app. Open WebUI and similar tools are chat-first, conversation-centred and designed for internal organisational use; Open WebUI's licence also requires visible branding above 50 users. [Open WebUI licence](https://docs.openwebui.com/license/)
- Open WebUI is used internally as a test workbench, pointed at the same backend.
- Views: Now, Benefits, Timeline, Documents, What if, Drafts, Your file; chat scoped to the current object.
- Generative UI: agent tool results render as the same typed components as the dashboard.
- Plan a Capacitor wrapper early. iOS web push for home-screen PWAs is less reliable than native push, and deadline warnings must arrive.
- Always send email or SMS as a fallback for any deadline under 7 days away.

### Backend and orchestration

- **Decided:** Python 3.12 + FastAPI. The core is a command layer: typed domain commands with schemas, permissions and an audit log.
- Agents (Pydantic AI) run behind it and use the commands as tools, with a propose flag where the user must confirm.
- Background work runs in a Postgres-backed job queue (Procrastinate) at MVP; Temporal only if workflows grow complex.
- An appeal clock, a reporting obligation or a pending GDPR response (one month, Art. 12(3)) is data in the database plus a scheduler, not an agent. Agents run when a timer fires or a document arrives.

### Rules engine

- OpenFisca (Python, used by several governments) or Catala (a DSL that mirrors statute text).
- Encode housing allowance, yleistuki, toimeentulotuki and their interactions. Every rule carries effective dates and a Finlex citation.
- Validate in CI against SISU example calculations and Kela's calculators.
- Rules change often: yleistuki replaced labour market subsidy and basic unemployment allowance on 1 May 2026. [STM](https://stm.fi/en/general-social-security-benefit) Kela adopted a single application model for unemployment benefit and housing allowance in spring 2026.

### Knowledge base

- Ingest Finlex XML as section-level chunks keyed by statute, section and validity period.
- Add Kela etuusohjeet, PTV services and authority web pages.
- Hybrid search (BM25 + embeddings in pgvector). Every query is "as of date X", so a March decision is explained with March law.

### Document understanding

- Vision-capable LLM with OCR fallback, extracting a fixed schema: authority, decision date, delivery method, benefit, period, amount, provisions cited, reasoning, appeal instructions.
- Deadlines are computed by code from the extracted delivery facts. Example: under hallintolaki an ordinary letter is deemed received on the 7th day after sending.
- The LLM never reads off a deadline on its own.

### Identity

- Users log in to the product itself with strong identification via an FTN broker (Signicat, Criipto, Telia) or passkeys. EUDI wallet as an option from 2027.
- The product never handles the user's credentials for other services.

### Models

- A frontier model for explanation and drafting; Finnish legal register and selkokieli quality matter. EU-region inference with zero-data-retention terms; verify each provider's residency terms.
- A self-hosted open model for PII redaction and classification before anything leaves the boundary. Candidate: the Poro 2 family (8B and 70B, Llama 3.1 base, continued pretraining for Finnish). [AMD Silo AI](https://www.amd.com/en/blogs/2025/silo-ai-continued-pretraining-provides-blueprint-for-gla.html) A long-context 8B variant followed in August 2026. [AMD blog](https://www.amd.com/en/blogs/2026/extending-context-and-exploring-multilingual-reasoning-with-poro.html)
- Development runs on local models (Ollama and vLLM on a home server) behind LiteLLM aliases per role: extract, vision, explain, draft, verify, embed, rerank. Code only uses aliases, so production can switch to an EU-region frontier model without code changes.

### Data layer

- Postgres + object storage in an EU or Finnish region.
- Per-user envelope encryption (a KMS-held key per user), so a database leak doesn't expose case files.
- Self-hosted LLM tracing (e.g. Langfuse) and a golden test set per benefit, run on every rule or prompt change.

### Frameworks and ready-made components

Most layers can be assembled from mature open-source or commercial components; the parts worth building in-house are the Finnish-specific ones listed at the end.

| Layer | Candidates | Suggested starting point | Why |
| --- | --- | --- | --- |
| Web app / PWA | Next.js, SvelteKit, Remix | Next.js | Decided; largest ecosystem, first-class AI SDK support |
| Chat and generative UI | Vercel AI SDK, assistant-ui, CopilotKit | AI SDK + assistant-ui | Streaming, tool calls rendered as typed components |
| UI components and charts | shadcn/ui (Radix), Tailwind, Recharts, Tremor | shadcn/ui + Recharts | Accessible primitives; WCAG 2.1 AA matters for this audience |
| Native shell | Capacitor, Expo (React Native) | Capacitor | Reuses PWA code; reliable native push |
| Notifications | Novu, FCM/APNs direct, EU email and SMS providers | Novu (self-hosted) | One pipeline for push, email and SMS fallbacks |
| Strong identification | [Idura (formerly Criipto)](https://www.criipto.com/blog/ftn-broker), Signicat, Telia | Idura or Signicat | Certified FTN brokers; one integration covers bank IDs and Mobiilivarmenne |
| Own identity provider | Keycloak, Zitadel | Keycloak | Passkeys, sessions, later EUDI wallet as another login method |
| Agent framework | LangGraph, Pydantic AI, Claude Agent SDK, OpenAI Agents SDK, Mastra (TS) | Pydantic AI | Typed outputs, model-agnostic, fits FastAPI; LangGraph only if flows become complex graphs |
| Tool interface | Model Context Protocol (MCP) | MCP servers for corpus, rules and deadlines | Agent framework and model stay swappable |
| LLM gateway | LiteLLM, Portkey | LiteLLM | Provider switching, EU routing, cost tracking |
| Durable workflows | Procrastinate, Temporal, Dramatiq, arq | Procrastinate (MVP), Temporal later | Postgres-backed and Python-native; deadline state lives in the database |
| Rules as code | OpenFisca, Catala, PolicyEngine (OpenFisca-based) | Spike OpenFisca vs. Catala | Periods and parameters built in; Catala mirrors statute text |
| Calculation reference | SISU (Statistics Finland) | SISU example calculations in CI | Official model to validate against |
| Document parsing and OCR | Docling, Unstructured, Tesseract, EU-region cloud OCR | Docling (self-hosted) | Layout-aware PDF parsing without sending documents out |
| PII detection and redaction | Microsoft Presidio, spaCy Finnish models | Presidio + custom recognizers | Needs custom rules for henkilötunnus, IBAN, Finnish addresses |
| Finnish morphology | Voikko, Omorfi, TurkuNLP pipelines | Voikko | Lemmatization for keyword search |
| Crawling and ingestion | Scrapy, Crawl4AI, Trafilatura, lxml; Dagster or Prefect | Trafilatura + lxml, Dagster | Clean HTML extraction, Akoma Ntoso parsing, scheduled diffs |
| Search and vectors | pgvector, ParadeDB, OpenSearch, Qdrant, Weaviate | pgvector + Postgres FTS | Corpus is small; one transactional store |
| Embeddings and reranking | BGE-M3, multilingual-e5-large, bge-reranker-v2-m3; hosted Cohere Rerank, Voyage | Self-hosted BGE-M3 + bge-reranker | Multilingual, runs in own EU environment for user documents |
| Self-hosted model serving | vLLM, Hugging Face TGI, Ollama (dev) | vLLM | Serves Poro 2 or embedding models efficiently |
| Evaluation and observability | Langfuse, Ragas, DeepEval, promptfoo, OpenTelemetry | Langfuse + promptfoo | Self-hostable tracing; regression tests on prompts and retrieval |
| Draft documents out | python-docx, docxtemplater, WeasyPrint, Typst | python-docx + WeasyPrint | Appeals and requests as editable Word files and PDFs |
| Open banking (phase 2) | [Enable Banking](https://enablebanking.com/sign-in), Tink, GoCardless Bank Account Data | Enable Banking | Finnish, FIN-FSA-registered AISP |
| EUDI wallet (phase 3) | EU reference implementation libraries, walt.id | EU reference verifier libraries | Standards-aligned presentation of verified attributes |
| Hosting and keys | UpCloud, Hetzner (Helsinki), AWS eu-north-1; Vault/OpenBao or cloud KMS | UpCloud or AWS eu-north-1 + cloud KMS | Finnish/Nordic data location, per-user envelope encryption |

**Build in-house** — no ready-made solution exists for these, and they carry the product's quality:

- The case-file data model: the user's situation across benefits, income, household and documents.
- Finnish benefit rules encoded as code. We know of no public Finnish OpenFisca package; SISU is the closest reference.
- Temporal legal retrieval: validity-period filtering, reference expansion and citation enforcement.
- The verifier and the deemed-service rules for deadlines per delivery channel.

Keep domain commands and retrieval tools framework-neutral (plain Python, exposable over MCP), so switching agent frameworks or models later doesn't mean rewriting domain logic.

## Legal knowledge pipeline (RAG)

A retrieval pipeline over law and guidelines is the backbone of the product, but generic top-k similarity RAG is a poor fit for legal material. It must be built around time, cross-references, source hierarchy and exact citations.

### What makes legal RAG different

- **Time matters.** A section can have several versions; the right one depends on the decision date. Every chunk carries a validity period, and every query is "as of date X".
- **Documents reference each other.** "As referred to in 7 §" or a definitions section won't be found by similarity. Store explicit reference links and follow them.
- **Sources have a hierarchy.** Statute > decree > Kela etuusohjeet > web page. On conflict, show both and say which wins.
- **Decisions tell you what to retrieve.** A Kela decision cites its legal basis. Extract those citations and fetch the exact sections by ID; similarity search is the fallback.
- **Finnish morphology.** Inflection and compounds need lemmatization or a Finnish stemmer for keyword search.
- **Numbers are not text.** Yearly indexed amounts and thresholds live in a versioned parameter table used by the rules engine, never pulled from retrieved text.

### Corpus layers

| Layer | Source | Role | Update cadence |
| --- | --- | --- | --- |
| Statutes and decrees | Finlex API (Akoma Ntoso XML) | Binding rules, primary citations | Poll daily |
| Government proposals (HE) | Finlex | Legislative intent, interpretation | On new law |
| Case law | Finlex oikeuskäytäntö (KHO, Vakuutusoikeus) | How appeals actually go | Weekly |
| Kela etuusohjeet | kela.fi crawl | How caseworkers apply the law | Weekly, diffed |
| Authority web content | Kela, Vero, Työmarkkinatori, DVV | Procedures, forms, plain-language framing | Weekly, diffed |
| Service descriptions | PTV API | Who offers what, per region | Change feed |
| Regional guidelines | Wellbeing services counties, municipalities | Discretionary benefits, local services | Monthly |
| Parameter table | Derived from statutes and decrees | Amounts, thresholds, indexation | On change, human-reviewed |
| User's own documents | Uploads, later digipost | The person's actual case | On arrival |

The last row is personal data and is stored and indexed strictly separately.

### Ingestion

- Chunk by natural structure, not fixed size: statutes per section or subsection (pykälä/momentti), using Akoma Ntoso element IDs as stable citation anchors; Kela guidelines per heading, tagged with the benefit.
- Metadata per chunk: source type, authority, statute number, section, language (fi/sv), validity period, URL, content hash, ingestion time.
- Cross-references stored as edges: section A cites section B; guideline C interprets section D.
- Diff by hash each run and re-embed only changed chunks. A change flags affected rules and golden tests for human review.

### Retrieval tools for agents

- `get_section(statute, section, as_of)`: deterministic fetch by ID, used whenever a citation is known.
- `search_corpus(query, benefit, as_of, region)`: metadata filters, then hybrid search (BM25 + dense embeddings), then a multilingual reranker.
- `expand(chunk_id)`: follow reference edges to definitions, referenced sections, HE rationale and matching guidelines.
- `get_parameter(name, as_of)`: amounts and thresholds from the structured table.

### Source-checking

1. The drafting agent may cite only chunk IDs that were actually retrieved; enforced in code, not the prompt.
2. A verifier splits the answer into atomic claims and checks each against its cited passage.
3. It confirms each cited provision was in force on the relevant date.
4. It checks every number against the parameter table or rules-engine output.
5. Unsupported claims are removed or marked uncertain.

In the UI, each claim links to its passage, with the source text and a link to Finlex or Kela. Users can check the reasoning themselves.

**Evaluation:** a question set mapped to correct sections; measure retrieval recall, citation accuracy and claim faithfulness on every re-index and prompt change.

### Storage

| Store | What it holds | Technology |
| --- | --- | --- |
| Raw source archive | Original XML, HTML, PDF snapshots, immutable, hash-named | S3-compatible object storage, EU/Finnish region, versioning on |
| Canonical corpus | Documents, sections, versions, metadata, reference edges, parameter table | Postgres |
| Search indexes | Embeddings and full-text index over the public corpus | pgvector + Postgres full-text search (`finnish` config) |
| User documents | Uploaded decisions and extracted fields | Separate bucket and schema, per-user encryption keys |
| User embeddings | Vectors of the user's own documents | Per-user namespace, encrypted, deleted with the account |

- The raw archive is the audit trail: what the source said on the date an answer was given.
- The public corpus is likely well under a million chunks, so Postgres + pgvector suffices. Upgrade paths if Finnish keyword quality lags: OpenSearch with Voikko morphology, or ParadeDB (BM25 in Postgres).
- Personal documents never enter the shared index. Their embeddings are personal data too: embed them with a self-hosted model in your own EU environment.

### Build order

1. Finlex ingestion for MVP benefits (housing allowance, yleistuki, toimeentulotuki, Administrative Procedure Act), `get_section` and the parameter table. This alone powers decision explanations.
2. Kela etuusohjeet, hybrid search with reranking, and the verifier.
3. Case law, HE rationale and reference expansion — most valuable for appeal drafting.
4. PTV and regional guidelines when expanding beyond Kela benefits.

Keep retrieval code thin and your own: temporal filtering, reference expansion and citation enforcement are where quality comes from. Check each source's licence and terms before crawling.

## Adaptations for feasibility, richness and safety

The biggest levers are a narrow MVP, accuracy by construction, and turning the "no API" constraint into a feature.

**Data-request engine.** For unemployment funds, pension companies, insurers, ulosotto and municipalities, generate GDPR Art. 15/20 and Julkisuuslaki 12 § requests. Track the response clock and parse the reply. Everything stays user-submitted, and the value is visible: "we got your full file from your fund in three weeks."

**One life situation for the MVP.** Strongest candidate: unemployed, renting, possibly on toimeentulotuki. It combines the 2026 yleistuki transition, the most interacting benefits, frequent decisions, reporting duties and high appeal value. A student pack (opintotuki + housing allowance) is a good second vertical.

**Accuracy by construction.** Every factual claim cites a specific section and version, checked by a verifier pass: no citation, no claim. Calculations show inputs → rule → result, flag missing inputs, and give ranges where rules involve discretion. For the discretionary part of toimeentulotuki, say "Kela decides case by case" rather than inventing a number.

**Escalation to humans.** Build handoffs to free advisors already on the user's side: sosiaaliasiamies, oikeusaputoimistot, talous- ja velkaneuvonta, union advisors. This is a safety net and a distribution channel. It points to B2B2C: unions, NGOs and possibly wellbeing services counties paying per member.

**Privacy architecture.** Two options:

- **Conservative:** server-side processing, per-user encryption, strict retention, no personal identity code storage (redact on ingestion), and a DPIA before launch. Health data (Art. 9) and sensitive financial data will be processed.
- **Local-first:** the case file lives encrypted on the device; the server does stateless inference and stores only deadline timestamps. Harder to build, but makes "the user's side" concrete.

**Regulatory positioning.**

- AI Act Art. 50 transparency obligations apply from 2 August 2026: disclose AI interaction clearly. [ComplianceHub](https://compliancehub.wiki/eu-digital-omnibus-ai-act-deadline-deferral-annex-iii-2027/)
- The Annex III eligibility category targets systems used by or for public authorities. An individual-side tool is very likely outside it; selling it to a wellbeing services county for caseworkers could change that.
- The Digital Omnibus, Regulation (EU) 2026/1744, moved Annex III high-risk obligations to 2 December 2027. [Praxikon](https://www.praxikon.com/en/posts/digital-omnibus-high-risk-postponement-december-2027)
- General legal counselling is, to our knowledge, not a licensed activity in Finland; the asianajaja title and court representation are regulated. Confirm the "decision support, not legal advice" framing with a Finnish lawyer.

**Language as a moat.** Finnish, Swedish, English and selkokieli from day one; then Russian, Ukrainian, Arabic and Somali. Second-language users are underserved, and plain-language explanation is where LLMs are strongest and least risky.

**The strategic bet.** Design intake so "arrived via digipost API" is just another source beside "user uploaded a PDF". Start the DVV conversation early.

## Open questions and next steps

**Decided on 25 September 2026:** MVP persona "unemployed renter"; Python/FastAPI backend; custom Next.js frontend; Open WebUI only as an internal workbench; local models for development behind LiteLLM.

The build is planned in the [technical implementation plan](https://claude.ai/code/artifact/42bcf273-dba4-4df7-8a88-81aa3e1134cc): stack, local setup, data model, commands, phases and agent instructions.

- [ ] Confirm the MVP life situation: unemployed renter vs. student pack.
- [ ] Legal opinion on "decision support, not legal advice" framing and consumer-marketing claims.
- [ ] Contact DVV about Digi ensin phase 2: timeline, contract terms and security requirements for digipost services.
- [ ] Decide privacy architecture: server-side with per-user encryption vs. local-first.
- [ ] Choose rules-as-code framework (OpenFisca vs. Catala) with a spike on yleistuki + housing allowance.
- [ ] Map deemed-service rules per channel (paper, electronic, Suomi.fi Messages) for the deadline engine.
- [ ] Verify EU-region model availability and data-residency terms with the chosen LLM provider.
- [ ] Identify one B2B2C launch partner (union, NGO or advisory service).
- [ ] Check Kela and OmaKela terms of use for any user-side capture beyond PDF download.
- [ ] Specify catalog v1 in detail: document types, scenario types and draft types with their required fields.
- [ ] Build a synthetic test document set (clearly marked as test data) for extraction evaluation.
- [ ] Compare Finnish output quality of local and cloud models on the golden set before choosing production models.

## Sources

Consulted via web search on 23 September 2026; statuses may have changed since.

- [Finlex open data](https://www.finlex.fi/fi/avoin-data) and [integration guide](https://www.finlex.fi/fi/avoin-data/integraation-pikaopas)
- [PTV API reform clinic, 24 Apr 2026](https://cdn.verkkopalvelu.suomi.fi/files/PTV-rajapintauudistuksen%20klinikka%20pe%2024.4.2026-60ab11ebdf62eadee3d9ec3dcfe868a8.pdf)
- [Kela open datasets on avoindata.fi](https://avoindata.suomi.fi/data/fi/organization/kela)
- [SISU model overview](https://stat.fi/fi/palvelut/palvelut-tutkijoille/sisu-mikrosimulointimalli) and [download page](https://stat.fi/fi/palvelut/palvelut-tutkijoille/sisu-mikrosimulointimalli/mallin-lataus-ja-kaytto)
- [Tulorekisteri: about the register](https://www.vero.fi/tulorekisteri/tietoa-meist%C3%A4/)
- [Kanta wellness-app API status, Sep 2025](https://www.hl7.fi/wp-content/uploads/Hyvinvointisovellusten-Kanta-rajapinnat-kuulumiset.pdf)
- [Council FIDA non-paper, Apr 2026](https://data.consilium.europa.eu/doc/document/WK-5041-2026-INIT/en/pdf)
- [Valtioneuvosto: authority mail in commercial digipost services](https://valtioneuvosto.fi/-/10623/viranomaisposti-on-jatkossa-mahdollista-saada-myos-kaupallisiin-digipostipalveluihin)
- [DVV Digi ensin survey, Nov 2025](https://cdn.verkkopalvelu.suomi.fi/files/DVV_Digi%20ensin_Organisaatiokysely_hyvinvointialueet%202025-3958c18bf24f35af37d4839433133b8d.pdf)
- [Verkkouutiset: EUDI wallet release](https://www.verkkouutiset.fi/a/verkossa-tunnistautuminen-muuttuu-taysin-nama-uudistukset-tulevat-ensi-vuonna/)
- [STM: general social security benefit](https://stm.fi/en/general-social-security-benefit)
- [Valtioneuvosto: social security reform, Jan 2026](https://valtioneuvosto.fi/-/1271139/sosiaaliturvaa-uudistetaan-yksinkertaisemmaksi-ja-kannustavammaksi-samalla-turvaten-hyvinvointivaltion-kestavyytta)
- [Praxikon: Digital Omnibus and high-risk postponement](https://www.praxikon.com/en/posts/digital-omnibus-high-risk-postponement-december-2027)
- [AMD Silo AI: Poro 2](https://www.amd.com/en/blogs/2025/silo-ai-continued-pretraining-provides-blueprint-for-gla.html) and [Poro 2 Long](https://www.amd.com/en/blogs/2026/extending-context-and-exploring-multilingual-reasoning-with-poro.html)
- [Idura (formerly Criipto): certified FTN broker](https://www.criipto.com/blog/ftn-broker)
- [Enable Banking: FIN-FSA-registered account information service provider](https://enablebanking.com/sign-in)
- [Open WebUI licence and branding clause](https://docs.openwebui.com/license/)
