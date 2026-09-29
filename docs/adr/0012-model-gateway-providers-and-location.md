# ADR-0012: Model gateway with swappable providers and a relocatable instance

- Status: Accepted
- Date: 2026-09-28
- Amends: ADR-0004 (OCR routing)

## Context

ADR-0004 puts every model call behind LiteLLM role aliases, with local models on the owner's
Unraid server in mind. Two things have changed:

- Providers may be hosted APIs instead of, or next to, local models (for example Qwen on
  Cerebras, Mistral models for text, OCR and embeddings). The owner wants to switch per alias
  without large code changes.
- Other developers will join. The owner wants one LiteLLM instance as the single place for
  aliases, usage, cost and keys, and one shared Langfuse. If the Unraid server hosts models, peers
  may reach only the gateway, not the server or its other containers.

For now the gateway and Langfuse run in each developer's compose stack. The shared instance
comes when real model calls happen (phase 2 or later) or the other developers join, whichever
is first.

## Decision

- **One gateway for all model calls.** Chat, structured output, vision, embeddings and rerank go
  through LiteLLM aliases. OCR stays behind the `OcrProvider` interface; an implementation may call
  a hosted OCR model through LiteLLM's `/v1/ocr` route, or a local engine directly. This amends
  ADR-0004's "OCR is not an LLM call".
- **Providers are configuration.** Each alias maps to a local model (Ollama, vLLM) or a hosted
  API. Provider API keys live only in the gateway's environment and are referenced from
  `infra/litellm/config.*.yaml` as `os.environ/<NAME>`.
- **The gateway's location is configuration.** The app reads `RAINDEER_LLM_BASE_URL` and
  `RAINDEER_LLM_API_KEY`. The default is the local compose instance; nothing in the app assumes
  the gateway runs in compose.
- **Alias config stays in git.** A shared instance deploys `infra/litellm/config.*.yaml` from the
  repository; aliases are not edited in the admin UI.
- **Shared gateway (when adopted):**
  - Peers can reach the LiteLLM port and nothing else on the host. Model servers on the same host
    (Ollama, vLLM, OCR) sit on the internal Docker network and are not published.
  - LiteLLM's own authentication is a second layer, not the only one. Each developer gets a
    virtual key limited to the `raindeer-*` aliases. The master key and provider keys stay on the
    server.
  - Traffic to the gateway uses TLS.
  - How it is exposed is chosen when the shared instance is set up. See "Exposure options" below.
- **Langfuse follows the same pattern.** Host and keys come from environment variables, for the
  LiteLLM callback and the app alike. It can run locally, shared and self-hosted, or in Langfuse
  Cloud's EU region.
- **Remapping an alias is gated.** It needs the phase 2 smoke suite and the affected evals to pass.
  Changing `raindeer-embed` also means re-embedding everything: every vector stores its model name,
  and the vector column's dimension is fixed.

## Exposure options for a shared gateway

| Option | How peers are limited to the gateway | Trade-off |
| --- | --- | --- |
| Tailscale sidecar per service | LiteLLM is its own tailnet device; only that device is shared | Encrypted end to end; one extra container |
| Tailscale on the host (e.g. a DMZ box) | Access rules allow peers only the LiteLLM port on that node | Encrypted end to end; the rules must be kept tight, because the node is otherwise reachable |
| Cloudflare Tunnel on an unguessable hostname | No inbound ports; optionally Cloudflare Access (service tokens) in front | Reachable from the internet, and the hostname is obscurity, not access control. Cloudflare terminates TLS and sees prompt content in plaintext, which the data policy must allow |

## Open questions (owner decides before phase 2 planning)

- **Data policy for hosted providers.** Which aliases may send which data to which provider,
  given region, retention and training terms. How AGENTS.md rule 6 ("redact PII before any text
  leaves the local environment") applies when the gateway or a provider is off the dev machine.
  Whether a shared gateway and a shared Langfuse may store prompt and response content, and who
  can see it. Whether a transport that terminates TLS at a third party (Cloudflare Tunnel) is
  acceptable for document text.
- **Local OCR behind `/v1/ocr`.** Not verified whether a local OCR engine can be registered there.
  LiteLLM's pass-through routes would work but don't track cost.

## Consequences

Switching a provider is a config change plus a smoke and eval run. Moving to a shared gateway
means changing two environment variables per developer. Peers get one URL and one key, and usage
and cost show up in one place.

In return, shared mode depends on the server and its network path being up. Hosted providers add cost
and data-residency questions, which the data policy has to answer before real documents go through
them. Traces hold prompt content, so their visibility has to be decided too.

## Alternatives considered

- **Provider SDKs in code:** model names and provider URLs spread through the codebase, which
  contradicts ADR-0004.
- **Each developer's LiteLLM calling the model servers directly:** every peer reaches the model
  servers, configs drift, and there is no central view of usage.
- **A Tailscale subnet router for the Docker network:** shared tailnets don't receive subnet
  routes, and it would expose every container on that network.
