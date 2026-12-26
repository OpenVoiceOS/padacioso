# Prerelease quirks
<!-- agent-hint
covers: how a 2.x prerelease differs from the stable release 1.0.0
source: padacioso/__init__.py, padacioso/opm.py, pyproject.toml
generated: no
verify: python3 docs/check_examples.py
see: templates.md, pipeline.md
-->

This page lists what a 2.x prerelease does differently from the stable release 1.0.0. Read it before you move code from 1.0.0 to 2.x. [CHANGELOG.md](../CHANGELOG.md) lists the changes by version.

## Templates and matching

| Topic | 1.0.0 | 2.x |
| :--- | :--- | :--- |
| Template expansion | a parser inside padacioso | `ovos-spec-tools`, which rejects a malformed template |
| The `:0` mark | becomes a word slot | is not syntax |
| Typed slot | `{name:type}`: `{number:int}` is a slot `number` that returns an integer | `{type:name}`: `{number:int}` is a slot `int` of the type `number` that returns text |
| Text | matched as written, then without case | folded: case, diacritics, and punctuation |
| Expansion limit | none | `max_expansions`, 50000 by default |
| `*` penalty | 0.15 | from 0.05 to 0.25 |
| Tie between intents | no fixed rule | the [tie rules](matching.md#ties-between-intents) |
| `exclude_keywords` | matches a part of a word | matches whole words |
| `require_keywords` | not present | present |
| A second `add_intent` or `add_entity` with a name | raises `RuntimeError` | replaces the entry |
| `n_workers` | number of worker processes | no effect |

## Pipeline plugin

The 2.x plugin reads the OVOS-INTENT-4 messages in addition to the `padatious:` and `detach_` messages of 1.0.0. It also applies [context gates](pipeline.md#context-gates), [context slots](pipeline.md#context-slots), the [slot blacklist](pipeline.md#slot-blacklist), and [typed slots](pipeline.md#typed-slots).

## Dependencies

The base install of 1.0.0 needs only `simplematch`. The base install of 2.x also needs `ovos-spec-tools` and `ovos-utils`.

---
[← Prev](bus-messages.md) · [Home](index.md)
