# AGENTS.md

Padacioso is an intent parser that matches templates, with no training. The package holds the `IntentContainer` library and an `opm.pipeline` plugin for `ovos-core`.

## Map

| Path | Content |
| :--- | :--- |
| `padacioso/__init__.py` | `IntentContainer`: registration, expansion limit, matching, confidence |
| `padacioso/opm.py` | `PadaciosoPipeline`: bus messages, languages, session and context rules |
| `padacioso/version.py` | version block that the release workflows write |
| `pyproject.toml` | dependencies, extras, entry point |
| `test/` | unit tests. `test/end2end/` and `test/test_ovoscope_e2e.py` use ovoscope |
| `benchmark/` | `accuracy.py` and its utterance set, run by hand |
| `docs/` | user pages, and `check_examples.py` to compare them with the code and tests |

## Setup

```bash
uv venv
uv pip install --python .venv/bin/python --prerelease=allow -e ".[test]" pytest
```

## Test and lint

| Command | Workflow |
| :--- | :--- |
| `.venv/bin/pytest test/` | `build-tests.yml`, `coverage.yml` |
| `.venv/bin/pytest test/test_ovoscope_e2e.py test/end2end/` | `ovoscope.yml` |
| `ruff check .` | `lint.yml` |
| `python3 docs/check_examples.py` | none, run it after a change to the docs, the code, or the tests |

## Rules

- Open a pull request against `dev`. A merge to `dev` publishes an alpha (`release_workflow.yml`).
- Use a conventional commit title (`conventional-label.yml` sets the label from it).
- Do not edit `padacioso/version.py`. The release workflows write it.
- `opm-check.yml` installs the `extras` extra and requires that the `opm.pipeline` entry point loads and passes the interface check.

Rules of the code:

- A slot returns the words of the utterance, not the folded text (`test/test_slot_value_is_spoken.py`).
- Matching folds text with `ovos_spec_tools.normalize_for_match`. Do not add a second fold.
- The plugin takes both `padatious:register_intent` and `ovos.intent.register.template` for one intent and keeps one entry (`test/test_registration_collapse.py`).
- When you change a default, a bus message, or a public method, change the page in `docs/` that names it.
