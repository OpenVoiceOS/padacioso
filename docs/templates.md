# Templates
<!-- agent-hint
covers: the template syntax, entities, malformed templates and the expansion limit
source: padacioso/__init__.py, test/test_padacioso.py
generated: no
verify: python3 docs/check_examples.py
see: matching.md
-->

A template is one example line of an intent. This page shows what you can write in it.

## Example

```python
from padacioso import IntentContainer

container = IntentContainer()
container.add_intent("test3", ["I see {thing} (in|on) {place}"])

container.calc_intent("I see a bin in there")
# {'entities': {'thing': 'a bin', 'place': 'there'}, 'conf': 0.92, 'name': 'test3'}
```

## Syntax

`add_intent` expands each template into the sentences that it describes. [ovos-spec-tools](https://github.com/OpenVoiceOS/ovos-spec-tools) does the expansion, with the grammar of OVOS-INTENT-1.

| Template | Sentences |
| :--- | :--- |
| `(hello\|hi\|hey) world` | `hello world`, `hi world`, `hey world` |
| `hey [world]` | `hey`, `hey world` |
| `set [the] (light\|fan)` | `set light`, `set fan`, `set the light`, `set the fan` |
| `(buy\|purchase) {item}` | `buy {item}`, `purchase {item}` |

| Syntax | Meaning |
| :--- | :--- |
| `(a\|b)` | one of the choices |
| `[a]` | an optional part |
| `{name}` or `{{name}}` | a slot that takes text from the utterance |
| `{type:name}` | a typed slot, see below |
| `*` | any text, which the result does not return |

Write `*` as a separate word, for example `say *`.

## Typed slots

In `{number:amount}`, the type is `number` and the slot name is `amount`. `ovos-spec-tools` holds the list of registered types in `REGISTERED_TYPES`. A type outside the list gives a warning, and the slot becomes an untyped slot.

`IntentContainer.add_intent` removes the type from the template and does not record it. The [pipeline plugin](pipeline.md#typed-slots) records and uses types.

## Malformed templates

`add_intent` raises `MalformedTemplate` for a template that breaks the grammar. These are examples:

- The brackets do not balance.
- A slot name has a capital letter, such as `{Number}`. A name holds lowercase letters, digits, and underscores, and starts with a letter.
- Two slots have no word between them.
- The template is only a slot.
- The template holds a `<name>` vocabulary reference, because `add_intent` gets no vocabularies.

`ovos-workshop` replaces each `<name>` reference before it sends a template to an engine. The pipeline plugin skips a malformed line, logs a warning, and keeps the other lines.

The `:0` mark of Padatious is not template syntax. The `#` mark is not template syntax either (issue [#13](https://github.com/OpenVoiceOS/padacioso/issues/13)).

## Entities

An entity is a list of example values for a slot:

```python
container.add_entity("item", ["milk", "cheese"])
```

- A slot takes a value that is not in the list, with a [lower confidence](matching.md#confidence).
- A value list also uses the template syntax.
- Padacioso stores an entity name in lowercase.
- A second `add_entity` call with the same name replaces the list.

## Expansion limit

A template with many choices expands into many sentences. Each sentence stays in memory. `max_expansions` limits the sentences of each intent and the values of each entity. The default is `MAX_EXPANSIONS`, which is 50000.

- The lines of one intent share the limit.
- A line that fits in its share keeps all its sentences, and it gives the rest of its share to the longer lines.
- A line that does not fit keeps a sample of its sentences. The sample is the same on each run.
- Each line keeps at least one sentence.
- Padacioso logs a warning that names the intent and the line.

A dropped sentence does not match through the templates. Write templates with fewer choices, or give a larger `max_expansions`. To split a line does not help, because all lines of the intent share the limit:

```python
container = IntentContainer(max_expansions=200000)
```

The pipeline plugin has no setting for this limit.

---
[Home](index.md) · [Next →](matching.md)
