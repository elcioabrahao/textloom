# M2 — status and deferred items

Recorded 2026-12-05.

## Exit gate status

| Gate | Status |
| --- | --- |
| A candidate from the cigars corpus becomes a Lakeloom draft, is submitted, and is approved by a human in the Lakeloom dev stack | **Done (live).** `scripts/dev/exit_gate_m2.py` over `deploy/compose` + the Lakeloom dev stack: workspace `gate-ee76d9` (ontology read from Lakeloom model `cigars`), 4 accepted terms → draft `prop_01M92VQ9BA9GRRH2A2334688E4`, submitted by Textloom, approved by the owner in Lakeloom (status `applied`). Textloom never called `review_proposal`. |
| The guide then moves the workspace to `maintain` | **Done.** `get_submissions(refresh)` → `applied`; `get_next_steps` → stage `maintain`. |
| Scripted flow in CI (no live services) | **Done** (`test_m2_exit_gate_flow_to_maintain`, in-process Lakeloom with the verified contracts). |

## Deferred

| Item | Requirement | Pick up in |
| --- | --- | --- |
| OpenTelemetry traces (metrics are done) | NFR-OPS-01 | **Done in M3 item 9 (ADR 0030)** |
| Guide signal when this workspace's own proposals are applied in Lakeloom: suggest reloading the ontology so the accepted terms are recognised. G8 stays release-based, and applying a proposal publishes no release | FR-GDE-05 | **Done in M3 item 9 (`G6-reload-after-applied`)** |
| Candidate quality: a synonym linked to the wrong concept ("black cigar" → Wrapper; it describes an Oscuro wrapper); generic nouns ("document", "step", "look") and injected text ("previous instructions") among term candidates | FR-CAN-01, -02 | **Done in M3 item 9 (ADR 0030)**; zero-shot typing of unlinked terms left to the F1 work |
| `related` candidates can duplicate source links that Lakeloom lost on round trip (Lakeloom follow-up 8) | FR-CAN-03 | after the Lakeloom fix |
| File Lakeloom follow-ups 1–4, 7, 8 as issues (`docs/lakeloom-integration.md` §3) | §13 M2 | owner's decision |
| Merge Lakeloom branch `fix/textloom-integration` (follow-ups 5 and 6) | — | owner (Lakeloom) |
