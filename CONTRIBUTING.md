# Contributing

Thank you for helping. Read [CLAUDE.md](CLAUDE.md) and [REQUIREMENTS.md](REQUIREMENTS.md)
first; they hold the rules every change follows.

## Set up

```bash
uv sync --all-extras
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run pytest               # unit tests
uv run pytest -m models     # tests that need Docling (the nlp extra)
```

macOS note: if `import textloom` fails inside `.venv`, check `ls -lO .venv/lib/python3.12/site-packages/*.pth`.
Python skips `.pth` files with the `hidden` flag; clear it with `chflags -R nohidden .venv`.
Tests do not depend on this (`pythonpath = ["src"]`).

## Rules

- Requirement IDs in commit messages, docstrings and test names
  (`test_fr_gde_04_ranking_is_deterministic`).
- [Conventional Commits](https://www.conventionalcommits.org/) and DCO sign-off
  (`git commit -s`): by signing off you certify the
  [Developer Certificate of Origin](https://developercertificate.org/).
- A new tool or state needs a guide signal (if users should hear about it), a `next` hint in
  its result and a mention in the relevant MCP prompt.
- New models or datasets: verify the licence on the model card, add them to the model registry
  and `THIRD_PARTY.md`.
- Ambiguity: choose the simplest option and write an ADR in `docs/decisions/`.
