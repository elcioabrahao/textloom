# 0009. Project name (Q-1)

- Status: accepted (2026-11-29, by the project owner)
- Date: 2026-11-29
- Requirements: Q-1, NFR-OSS-01

## Context

Q-1: keep "Textloom" if free on PyPI and GitHub, otherwise choose at M0. On 2026-11-29:

- PyPI: **`textloom` is taken** (an unrelated MIT project: Unicode normalisation and
  transliteration, `avtomatik/textloom`, version 0.2.0).
- GitHub: an organisation/user named `textloom` exists and about a dozen repositories use the
  name. The project would live under the owner's account (`elcioabrahao/textloom`), which is
  free.
- Free on PyPI at that date: `textloom-kg`, `textloom-nlp`, `ontoloom`, `loomtext`.

## Decision

Keep **Textloom** as the project and import name (`import textloom`, CLI `textloom`), and
publish the distribution as **`textloom-kg`** on PyPI (`pip install textloom-kg`). The
repository is `elcioabrahao/textloom`. `textloom-kg` was still free on PyPI on 2026-11-29.
Nothing is published before M3.

## Consequences

- Changing only the distribution name keeps code, docs and the Lakeloom family name intact.
- If the owner prefers a full rename, it is cheap now (one package directory) and expensive
  after M1.
