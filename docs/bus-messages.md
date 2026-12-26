# Bus messages
<!-- agent-hint
covers: the bus messages that the plugin reads and the fields of each one
source: padacioso/opm.py
generated: no
verify: python3 docs/check_examples.py
see: pipeline.md
-->

The plugin learns intents from messages on the OpenVoiceOS bus. It sends no message of its own.

## Messages

| Message | Fields | Effect |
| :--- | :--- | :--- |
| `ovos.intent.register.template` | `skill_id`, `intent_name`, `samples`, `lang` | registers an intent |
| `ovos.entity.register` | `skill_id`, `entity_name`, `samples`, `lang` | registers an entity |
| `ovos.intent.deregister` | `skill_id`, `intent_name` | removes an intent |
| `ovos.entity.deregister` | `skill_id`, `entity_name`, `lang` | removes an entity |
| `ovos.skill.deregister` | `skill_id` | removes all intents and entities of a skill |
| `ovos.intent.disable` | `skill_id`, `intent_name`, `lang` | stops the matching of an intent |
| `ovos.intent.enable` | `skill_id`, `intent_name`, `lang` | starts it again |
| `padatious:register_intent` | `name`, `samples`, `file_name`, `lang` | registers an intent |
| `padatious:register_entity` | `name`, `samples`, `file_name`, `lang` | registers an entity |
| `detach_intent` | `intent_name` | removes an intent |
| `detach_skill` | `skill_id` | removes all intents and entities of a skill |

The plugin does not read `ovos.intent.register.keyword`, because it matches templates only.

## Optional fields of an intent registration

| Field | Effect |
| :--- | :--- |
| `blacklist` | phrases that reject the intent (`ovos.intent.register.template` only) |
| `slot_blacklist` | [values that a slot must not take](pipeline.md#slot-blacklist) |
| `required_keywords` | phrases of which the utterance must hold one |
| `requires_context`, `excludes_context` | [context gates](pipeline.md#context-gates) |
| `slot_types` | a map from slot name to type, which wins over the types in the templates |

`ovos-workshop` fills `blacklist`, `slot_blacklist`, and `required_keywords` from the `.blacklist` and `.required` files of a skill.

## Rules

- A registration without `lang` uses the configured language.
- The intent ID is `<skill_id>:<intent_name>`. The `ovos.intent.*` messages give the two parts in separate fields.
- The `name` field of `padatious:register_intent` and the `intent_name` field of `detach_intent` hold this full ID. The plugin removes a `.intent` suffix from both.
- A second registration with the same ID and language replaces the templates.
- A second registration adds its `blacklist` phrases to the phrases that the intent already has.

The lines of a registration follow these rules:

- A `padatious:register_intent` or `padatious:register_entity` message can give `file_name` instead of `samples`. The plugin then reads the lines from that file.
- The plugin skips a malformed template line and logs a warning. It rejects the registration when no line is valid.
- `ovos.intent.enable` and `ovos.intent.disable` without `lang` act on all languages.

## Limits

- A disable stops the intent for every session (issue [#98](https://github.com/OpenVoiceOS/padacioso/issues/98)).
- A new registration of a disabled intent enables it (issue [#99](https://github.com/OpenVoiceOS/padacioso/issues/99)).
- `ovos.intent.deregister` removes the intent from all languages, also when it has `lang` (issue [#99](https://github.com/OpenVoiceOS/padacioso/issues/99)).
- The plugin does not check `required_slots` or reserved intent names (issue [#100](https://github.com/OpenVoiceOS/padacioso/issues/100)).

---
[← Prev](pipeline.md) · [Home](index.md) · [Next →](prerelease-quirks.md)
