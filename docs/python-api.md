# Python API
<!-- agent-hint
covers: the constructor and public methods of IntentContainer, keyword rules and context rules
source: padacioso/__init__.py, test/test_required_keywords.py
generated: no
verify: python3 docs/check_examples.py
see: matching.md, pipeline.md
-->

Use `IntentContainer` to match text in your own program.

## Example: keyword rules

```python
from padacioso import IntentContainer

container = IntentContainer()
container.add_intent("skill.a:wikihow", ["how do i {query}", "search {query}"])
container.require_keywords("skill.a:wikihow", ["wikihow", "wiki how"])

container.calc_intent("how do i tie a tie on wikihow")["name"]
# 'skill.a:wikihow'

container.calc_intent("how do i tie a tie")["name"]
# None
```

## Methods

| Call | Effect |
| :--- | :--- |
| `IntentContainer(fuzz=False, n_workers=4, max_expansions=MAX_EXPANSIONS)` | makes an empty container |
| `add_intent(name, lines)` | registers an intent, and replaces an intent with the same name |
| `remove_intent(name)` | removes the templates of an intent |
| `add_entity(name, lines)` | registers example values for a slot |
| `remove_entity(name)` | removes an entity |
| `calc_intent(query)` | returns the best match |
| `calc_intents(query, slot_context=None, typed_spans=())` | yields a match for each intent that fits |
| `exclude_keywords(intent_name, samples)` | rejects the intent when the query holds one of the keywords |
| `require_keywords(intent_name, samples)` | rejects the intent when the query holds none of the keywords |
| `require_context(intent_name, context_name)` | rejects the intent until the context is set |
| `unrequire_context(intent_name, context_name)` | removes that requirement. The intent stays rejected if `set_context` never set a context for it |
| `exclude_context(intent_name, context_name)` | rejects the intent while the context is set |
| `unexclude_context(intent_name, context_name)` | removes that exclusion |
| `set_context(intent_name, context_name, context_val=None)` | sets a context for one intent |
| `unset_context(intent_name, context_name)` | clears it |

`n_workers` has no effect. Padacioso tries the intents one after the other.

## Results

`calc_intent` returns a dictionary with `name`, `entities`, and `conf`. When no intent fits, the dictionary is `{'name': None, 'entities': {}}`, with no `conf` key.

`calc_intents` yields the same three keys for each intent that fits. A dictionary can also hold a private key that starts with `_`.

## Keywords

A keyword matches whole words only, after the [text normalization](matching.md#text-normalization). A keyword can have several words. Each call adds its keywords to the list of the intent.

For scripts that omit spaces between words, such as Chinese, Japanese, and Thai, the keyword check treats each character as a word. For example, `音乐` matches `播放音乐`. Latin words keep their boundaries, so `word` does not match `在WordNet中`.

## Context

The container keeps a context for each intent name. The rules check only that the context is set. The container stores the value of `set_context` and does not use it.

```python
container.require_context("purchase", "authenticated")
container.set_context("purchase", "authenticated")
```

`remove_intent` keeps the keyword rules and context rules of the name.

---
[← Prev](matching.md) · [Home](index.md) · [Next →](pipeline.md)
