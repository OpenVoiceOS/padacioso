# Pipeline plugin
<!-- agent-hint
covers: what the ovos-core pipeline plugin does with an utterance
source: padacioso/opm.py, pyproject.toml, test/test_pipeline.py, test/test_typed_slot_binding.py
generated: no
verify: python3 docs/check_examples.py
see: bus-messages.md, matching.md
-->

This page says how the plugin matches an utterance inside `ovos-core`. The [README](../README.md#use-in-openvoiceos) shows how to enable it.

## Plugin names

| Item | Value |
| :--- | :--- |
| Entry point group | `opm.pipeline` |
| Entry point name | `ovos-padacioso-pipeline-plugin` |
| Class | `padacioso.opm:PadaciosoPipeline` |
| Stage IDs | `ovos-padacioso-pipeline-plugin-high`, `ovos-padacioso-pipeline-plugin-medium`, `ovos-padacioso-pipeline-plugin-low` |
| Settings section | `intents.ovos-padacioso-pipeline-plugin` |

## Settings

| Key | Default | Effect |
| :--- | :--- | :--- |
| `conf_high` | `0.95` | threshold of the high stage |
| `conf_med` | `0.8` | threshold of the medium stage |
| `conf_low` | `0.5` | threshold of the low stage |
| `fuzz` | unset (off) | turns on fuzzy matching |
| `workers` | `4` | no effect |

A stage takes a match only when the confidence is above its threshold. A value of `0` for a threshold gives the default.

With the default thresholds, one slot with no entity (0.96) passes the high stage. A slot with a value outside its entity (0.9) goes to the medium stage. A template with `*` never passes the high stage.

## Languages

The plugin makes one container for `lang` and one for each language in `secondary_langs`. It reads these keys when it starts. Padacioso holds no language data: the templates give the language.

The plugin ignores a registration for another language. For an utterance, `closest_lang` of `ovos-spec-tools` picks the closest configured language. When none is close enough, there is no match.

## From utterance to match

```mermaid
flowchart TD
    A[utterance and its transcriptions] --> B[container of the closest language]
    B --> C[remove the intents and skills that the session blocks]
    C --> D[best intent of each transcription]
    D --> E[context gates]
    E --> F[highest confidence]
    F --> G[typed slots, slot blacklist, context slots]
    G --> H{confidence above the stage threshold}
```

- The plugin skips a transcription of 50 words or more.
- `blacklisted_intents` and `blacklisted_skills` of the session remove candidates. An intent ID with the suffix `.intent` also works, and gives a warning.
- The result has the intent ID `<skill_id>:<intent_name>`, the slots, the `skill_id`, and the utterance.

## Context gates

A registration can carry `requires_context` and `excludes_context`. Each entry is a key, or an object with `key` and `scope`. The plugin checks them against `intent_context` of the session. A private key belongs to the skill. The `shared` scope uses the key as it is.

The gate acts on the best intent of each transcription. When the gate rejects it, the plugin does not try the second-best intent (issue [#138](https://github.com/OpenVoiceOS/padacioso/issues/138)).

## Context slots

A live context entry with the name of a slot can give the slot its value:

- The utterance leaves the slot empty. The context value fills it.
- The slot value is not in its entity, and the context value is. The context value replaces it.

Otherwise the value from the utterance stays. A private entry of the skill comes before a shared entry.

## Slot blacklist

A registration can carry `slot_blacklist`, a map from a slot name to values. The plugin removes a slot value that is equal to a listed value, after text normalization. A value that only contains a listed word stays. A context entry can then fill the empty slot.

## Typed slots

The utterance message can carry `typed_slots`, the map of typed values in OVOS-INTENT-1. When the map lists a span of the slot's type, the slot must share a word with a listed span. The plugin then gives the slot the listed text.

Take the template `set a timer for {number:amount} minutes` and the utterance `set a timer for about twenty minutes`. Without a map, `amount` is `about twenty`. With a map that lists `twenty` as a number, `amount` is `twenty`.

When the map lists no span of the type, the slot takes any text.

## Use the plugin from Python

This script needs `padacioso[extras]`, and `en-US` as the configured language, which is the default.

```python
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus
from padacioso.opm import PadaciosoPipeline

pipeline = PadaciosoPipeline(FakeBus(), {"fuzz": False})
pipeline.handle_register_template(Message("ovos.intent.register.template", {
    "skill_id": "music.skill",
    "intent_name": "play_music",
    "lang": "en-US",
    "samples": ["play {query}", "i want to listen to {query}"],
}))

intent = pipeline.calc_intent("play the beatles", "en-US")
print(intent.name)     # music.skill:play_music
print(intent.matches)  # {'query': 'the beatles'}
```

---
[← Prev](python-api.md) · [Home](index.md) · [Next →](bus-messages.md)
