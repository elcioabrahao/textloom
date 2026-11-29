# 0012. Text2KGBench data provenance

- Status: accepted
- Date: 2026-11-29
- Requirements: FR-LIC-03, FR-EVAL-01, ADR 0003

## Context

ADR 0003 lists Text2KGBench data as CC BY 4.0. The repository README (read 2026-11-29) badges
the data as CC BY 4.0, but its text says "Creative Commons Attribution-ShareAlike 4.0" and
states that the data derives from **TekGen (CC BY-SA 2.0)** and **WebNLG 3.0 (CC BY-NC-SA
4.0)**. The code is Apache-2.0.

## Decision

- Treat Text2KGBench data as **not redistributable** by Textloom. `benchmarks/fetch_text2kgbench.py`
  downloads a pinned commit at evaluation time into `benchmarks/data/` (git-ignored). Nothing
  from the dataset is committed, including small samples and test fixtures. Unit tests of the
  adapter use hand-written records in the same format.
- Reports in `docs/benchmarks/results/` contain only numbers, the dataset commit, and a
  provenance note: "DBpedia-WebNLG derives from WebNLG 3.0, CC BY-NC-SA 4.0 (non-commercial)".
- Using the data for evaluation is allowed under ADR 0003 ("evaluations ... are allowed and
  labelled as such").

## Consequences

The CI subset needs a network download (cached in CI). ADR 0003's table is superseded for
this row.
