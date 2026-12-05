# 0007. M0 preview: parse + profile label matching

- Status: accepted; amended by [0018](0018-pipeline-preview-on-the-worker.md)
- Date: 2026-11-29
- Requirements: FR-GDE-05 (G10), FR-AGT-05, §4.3 step 2

## Context

M0 must ship guide signal G10 ("profile or pipeline changed with no preview since"), whose
step calls `preview_extraction`, but the NLP stages arrive in M1. The specification also says
the preview has "no persistence", while the guide needs to know that a preview happened.

## Decision

- In M0, `preview_extraction` parses up to N documents (or a passage) and finds the profile's
  lexical patterns with a regex built from the compiled patterns. Labels of up to 4
  characters and all-caps acronyms match with exact case; labels shorter than 2 characters
  ("A") are not matched and are reported in the quality report (`unmatchable_labels`, signal
  G11). M1 replaces the matcher with the configured pipeline behind the same tool.
- Results are not persisted. Only a `previews` row is written (profile hash, pipeline hash,
  summary counts), and the parsed document's state/language/pages are updated.
- G10 compares hashes, not timestamps: a preview is current when its `(profile_hash,
  pipeline_hash)` equals the workspace's.
- Passages in results are wrapped as `{"untrusted_text": ..., "note": ...}` and rendered in
  Markdown as a quoted JSON string with a warning marker.

## Consequences

- The tool is annotated as a local write (it records the preview), not read-only.
- Users can calibrate synonyms and stop terms from M0 on.
