# 0015. Model providers: OpenRouter (DeepSeek V4 Flash) and TypeSafe Jev

- Status: accepted
- Date: 2026-11-29
- Requirements: FR-EXT-08, FR-EVAL-02, NFR-SEC-05, NFR-SEC-08
- Supersedes: item 10 of [ADR 0013](0013-m1-pipeline-and-benchmark-choices.md) (Claude API for
  the LLM systems)

## Context

The owner asked to replace the Claude API with a cheap, efficient model on OpenRouter, and to
use TypeSafe Jev where it fits. The default pipeline uses no language model. Two optional
uses do, and in both the output is consumed by code:

- the **adjudicator**, which picks one of the extractors' options or none (FR-EXT-08);
- the **llm-only** baseline, which generates triples (FR-EVAL-02 a).

OpenRouter catalogue, 2026-11-29: `deepseek/deepseek-v4-flash` costs US$0.07–0.09 per million
input tokens and US$0.14–0.18 per million output tokens on providers with `structured_outputs`.
It has 1M context and open weights (MIT, `deepseek-ai/DeepSeek-V4-Flash`).
`openai/gpt-oss-120b` (Apache-2.0) is cheaper on input, but it is a reasoning model, so its
output tokens raise the cost. TypeSafe docs: Jev returns typed Choice/Noul/Score judgments
with calibrated probabilities. It does not generate text. It costs US$0.042 per million input
tokens, and output is free. It is proprietary and hosted, and the docs say it is reachable
through OpenRouter with TypeSafe's request shape (`~typesafe/jev-latest`).

## Decision

- **Generative provider** (`TEXTLOOM_LLM_PROVIDER=openrouter`, default model
  `deepseek/deepseek-v4-flash`): any OpenAI-compatible chat API (`TEXTLOOM_LLM_BASE_URL`;
  OpenRouter by default). Each call uses a strict JSON schema, `temperature: 0`, `seed: 0`,
  and `provider.require_parameters: true` on OpenRouter, so only schema-capable providers
  serve it. The serving provider and the cost OpenRouter reports (`usage.cost`) go into the
  report. This provider serves the `llm-only` baseline.
- **Adjudicator** (`TEXTLOOM_ADJUDICATOR_PROVIDER`): `jev` is the preferred choice. One
  request asks two questions together: a Noul ("does the passage state any of these relations
  for this pair?") and a Choice over the extractors' options. The Choice is used only if the
  Noul is at least 0.5, as TypeSafe recommends instead of a "none of the above" option. The
  generative provider (`openrouter`) is the fallback. Jev is used through OpenRouter if the
  route works, otherwise through `api.typesafe.ai` with `TYPESAFE_API_KEY`.
- Keys come from `OPENROUTER_API_KEY` / `TYPESAFE_API_KEY` or `*_FILE` and are never logged.
  Document text travels only inside a JSON `passage` field (NFR-SEC-05). Jev cannot return
  text at all.
- The Anthropic SDK path and the `llm` extra are removed. No SDK is added: calls use `httpx`.

## Consequences

- Both services are optional and off by default. The open-source default needs no key.
- Results depend on the OpenRouter provider that served each call; reports name it.
- Jev and the generative adjudicator can be compared on the same harness later.
