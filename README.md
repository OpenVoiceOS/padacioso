# Padacioso

Padacioso is a dependency-light intent parser for [OpenVoiceOS](https://openvoiceos.org). It reads the same intent file format as [Padatious](https://github.com/OpenVoiceOS/ovos-padatious-pipeline-plugin), so it works as a drop-in replacement, but it matches with regex instead of a neural network.

## Features

- `(one|of|these)` alternation and `[optional]` syntax
- `{entity}` slots, with an optional type before the name: `{number:amount}`
- Fuzzy matching fallback
- Context gating and keyword exclusion
- Symmetric normalization: apostrophe variants and extra whitespace are handled identically in training data and at query time

## Install

```bash
pip install padacioso
```

## Quick start

```python
from padacioso import IntentContainer

container = IntentContainer()
container.add_intent("play", ["play {song}", "play some {song}", "put on {song}"])
container.add_intent("weather", ["what is the weather [today]", "weather forecast"])
container.add_entity("song", ["bohemian rhapsody", "stairway to heaven"])

result = container.calc_intent("play bohemian rhapsody")
# {'name': 'play', 'entities': {'song': 'bohemian rhapsody'}, 'conf': 1.0}
```

### Template syntax

| Syntax | Meaning | Example |
|---|---|---|
| `(a\|b)` | one of the words | `(hi\|hey\|hello)` |
| `[a]` | optional | `hello [world]` |
| `{name}` | a slot that takes any text | `buy {item}` |
| `{type:name}` | a slot with a type of OVOS-INTENT-1 | `wait {number:amount} minutes` |
| `*` | any text, which is not returned | `say *` |

One template can hold more than one slot. The values of an entity are examples, and a slot also takes other text:

```python
container = IntentContainer()
container.add_intent("search", ["search for {query} on {engine}", "find {query} (with|using) {engine}"])
container.add_entity("engine", ["abc", "xyz"])

container.calc_intent("find cats using xyz")
# {'name': 'search', 'entities': {'query': 'cats', 'engine': 'xyz'}, 'conf': 0.96}
```

The type comes first and the name second. In the pipeline plugin, the value of a typed slot must share a word with a value of that type that the assistant found in the sentence. Without this list of values, a typed slot takes any text.

### Confidence scoring

| Situation | Confidence |
|---|---|
| Exact, cased match, registered entity value | 1.00 |
| Exact match, entity value not in samples | 0.90 |
| Exact match, unregistered entity | 0.96 |
| Wildcard (`*`), proportional to open-token ratio | −0.05 … −0.25 |

Queries and training samples are both lowercased before matching (`OVOS-INTENT-1` normalization), so a query never reaches `calc_intent` with different casing than its pattern. The case-insensitive path exists in the matcher for callers that bypass this normalization, but `calc_intent`/`calc_intents` always see already-lowercased input.

### Fuzzy matching

```python
container = IntentContainer(fuzz=True)
```

Enables approximate matching for utterances that are close but not exact.

### Context gating

```python
container.require_context("purchase", "authenticated")
container.set_context("purchase", "authenticated")
container.exclude_keywords("music", ["stop"])
container.require_keywords("wikihow", ["wikihow", "wiki how"])
```

`exclude_keywords` suppresses an intent when one of its keywords occurs in the query. `require_keywords` suppresses an intent when none of its keywords occurs. A keyword occurs as a sequence of whole words, so `wikihow` does not occur in `wikihowto`.

## Accuracy

Run `python benchmark/accuracy.py` to reproduce. 268 test cases: 244 labelled match utterances across 22 intents, 24 deliberate no-match cases.

### Template coverage (utterances close to training patterns)

When test utterances are paraphrases that stay close to the training templates:

| Mode | Accuracy | Precision | Recall | F1 | False positives |
|---|---|---|---|---|---|
| `fuzz=False` | **98.5%** | **100%** | 98.4% | 0.992 | 0 / 24 |
| `fuzz=True` | 97.8% | 98.4% | 99.2% | 0.988 | 4 / 24 |

### Natural language recall (real human utterances)

When test utterances are genuinely natural, with contractions, idioms, indirect phrasing, and British
colloquialisms, the benchmark uses the same training templates unchanged:

| Mode | Accuracy | Precision | Recall | F1 | False positives |
|---|---|---|---|---|---|
| `fuzz=False` | 30% | **100%** | 23% | 0.38 | 0 / 24 |
| `fuzz=True` | 51% | 97% | 48% | 0.64 | 4 / 24 |

This is expected and by design. Padacioso is a **pattern matcher**, not an NLU engine. It matches
exactly what its training templates cover. For `"it's dark in here"` to trigger `lights_on`, the
skill author must add that phrasing (or a generalisation of it) to the intent file. This gives
deterministic, auditable behaviour at the cost of requiring broader training coverage.

The natural-language dataset is included (`benchmark/dataset.py`) to make this tradeoff visible
and to help skill authors understand which phrasings need explicit template coverage.

### Engine comparison (natural language, same dataset)

Run `uv run python benchmark/compare.py` to reproduce. All engines use identical training templates
and are evaluated on the same 268 natural-language cases.

| Engine | Accuracy | Precision | Recall | F1 | False positives | Query latency |
|---|---|---|---|---|---|---|
| padaos (regex) | 25.4% | **100%** | 18.0% | 0.306 | 0 / 24 | 0.10 ms |
| padacioso `fuzz=False` | 30.2% | **100%** | 23.4% | 0.379 | 0 / 24 | **0.17 ms** |
| padacioso `fuzz=True` | **51.1%** | 96.7% | **48.0%** | **0.641** | 4 / 24 | 26.9 ms |
| padatious (neural) | 48.9% | 95.7% | 45.9% | 0.620 | 5 / 24 | 0.79 ms |
| rapidfuzz token_set_ratio | 42.9% | 94.2% | 39.8% | 0.559 | 6 / 24 | 0.44 ms |

padaos and padacioso `fuzz=False` are the most precise (zero false positives) but only match
utterances that closely follow the training templates. `fuzz=True` reaches the same recall
as the neural padatious at lower latency on cache-warm queries, but costs ~27 ms per query.
For production use, `fuzz=False` is recommended. Add `fuzz=True` only when recall on
natural phrasing matters more than latency.

## Performance

Benchmarks on a mid-range laptop (single thread, Python 3.11, 500 iterations):

| Scenario | Median | p95 |
|---|---|---|
| Register 20 intents | 2.7 ms | 3.2 ms |
| Query, exact match (20 intents) | 0.46 ms | 0.72 ms |
| Query, entity match (20 intents) | 0.48 ms | 0.69 ms |
| Query, no match (20 intents) | 0.48 ms | 0.73 ms |
| Query, exact match (100 intents) | 0.61 ms | 0.84 ms |
| Query, exact match (500 intents) | 1.05 ms | 1.39 ms |
| Query, exact match (10 000 intents) | 13.8 ms | 16.2 ms |
| Query, no match (10 000 intents) | 31.0 ms | 33.4 ms |

Matched queries short-circuit at 0.95 confidence, so they scan only a fraction of the intent list.
No-match queries must exhaust every intent. Above ~1 000 intents, a pre-filter (BM25 or token-set) would help.

### Fuzzy vs non-fuzzy (20 intents)

| Query type | `fuzz=False` | `fuzz=True` | Overhead |
|---|---|---|---|
| Exact match | 0.57 ms | 2.9 ms | ~5× |
| Entity match | 0.46 ms | 0.6 ms | ~1.3× |
| Near miss | 0.42 ms | 8.3 ms | ~20× |
| No match | 0.42 ms | 0.8 ms | ~2× |

Fuzz variants are pre-computed at registration time. Two runtime gates keep per-query work low:
a **word-count filter** skips patterns whose length differs too much from the query, and a
**token-overlap filter** skips patterns that share no literal words with the query at all.
Entity matches and no-match cases benefit most. Near-miss queries (partial word overlap) still
pay the full similarity cost. Prefer `fuzz=False` (the default) for production deployments.

## OVOS plugin

Padacioso ships as an OVOS pipeline plugin (`ovos-padacioso-pipeline-plugin`) and is a drop-in replacement for Padatious when loaded via the plugin manager.

```json
// ~/.config/mycroft/mycroft.conf
{
  "intents": {
    "pipeline": [
      "ovos-padacioso-pipeline-plugin-high",
      "ovos-padacioso-pipeline-plugin-medium",
      "ovos-padacioso-pipeline-plugin-low"
    ]
  }
}
```

A skill or another program can turn one intent off with the bus message `ovos.intent.disable`, and on again with `ovos.intent.enable`. Send it with a bus client, such as [ovos-bus-client](https://github.com/OpenVoiceOS/ovos-bus-client). Both messages have the same fields:

```json
{
  "type": "ovos.intent.disable",
  "data": {"skill_id": "music.skill", "intent_name": "play_music"},
  "context": {"session": {"session_id": "kitchen-satellite"}}
}
```

- `skill_id` and `intent_name` are required. `ovos-core` lists both names in its reply to `ovos.intent.list`.
- `intent_name` has no `.intent` suffix. For the file `play_music.intent`, send `play_music`. The plugin ignores a name that it does not know.
- `lang` is optional, for example `"lang": "en-US"`. With it, the message acts on that language only. Without it, the message acts on all languages.
- `session_id` is the session of the device, such as a satellite. It sets the scope, as the table below shows.

**Limit:** skills made with `ovos-workshop`, the usual library for OVOS skills, do not follow the table with the default bus settings. A disable from any session turns the intent off for all sessions and all languages. An enable from any session turns it on again for all of them. The cause is that the bus client also sends each message on its legacy topic. The legacy message has no `skill_id`. Each `ovos-workshop` skill that has an intent with this name removes or restores it, also when the message was for another skill.

These skills follow the table when the environment variable `OVOS_BUS_EMIT_LEGACY=false` is set for each OVOS process. Components that listen only to legacy topics then stop receiving those messages. Other skills always follow the table.

| Session in the message | `ovos.intent.disable` | `ovos.intent.enable` |
|---|---|---|
| A named session, such as `kitchen-satellite` | Turns the intent off for that session only | Cancels a disable from that session only |
| `default`, or no `context` | Turns the intent off for all sessions | Cancels a disable from `default` only |

The plugin sends no reply. These events change the state of a disabled intent:

| Event | State of the intent |
|---|---|
| The skill registers it again, and did not remove it first | Stays off |
| The skill reloads, which removes the intent and registers it again | On |
| The plugin restarts, and the skill registers the intent again | On |

To keep the intent off after a reload or a restart, send the disable again when the skill is loaded.

## Related projects

- [ovos-padatious-pipeline-plugin](https://github.com/OpenVoiceOS/ovos-padatious-pipeline-plugin): the neural-network intent parser that Padacioso can replace
- [Padaos](https://github.com/MycroftAI/padaos): the regex intent parser that inspired Padacioso
- [simplematch](https://github.com/tfeldmann/simplematch): the pattern-matching library Padacioso builds on

## License

Apache 2.0
