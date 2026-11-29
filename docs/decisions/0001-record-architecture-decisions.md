# 0001. Record architecture decisions

- Status: accepted
- Date: 2026-11-29
- Requirements: REQUIREMENTS.md §0.6

## Context

Textloom is built incrementally, largely by an AI coding assistant, against libraries and
models that change often. Decisions made to resolve ambiguity must survive between sessions.

## Decision

Record every significant or ambiguity-resolving decision as an ADR in `docs/decisions/`,
numbered `NNNN-kebab-title.md`, using `0000-template.md`. Reference the requirement IDs it
touches. ADRs are immutable once accepted; a change is a new ADR that supersedes the old one.

## Consequences

Future sessions read the ADRs before coding. Differences between this specification and real
APIs (FR verification rule, §0.4) always produce an ADR.
