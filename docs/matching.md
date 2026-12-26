# Matching
<!-- agent-hint
covers: text normalization, the order of templates, confidence values, ties and fuzzy matching
source: padacioso/__init__.py, test/test_padacioso.py
generated: no
verify: python3 docs/check_examples.py
see: templates.md, python-api.md
-->

This page says why an utterance matches an intent and what confidence it gets.

## Text normalization

Padacioso folds the templates and the utterance with `normalize_for_match` of `ovos-spec-tools`. The fold ignores case, diacritics, punctuation, and repeated spaces. For example, `olá` matches `ola`.

A template must cover the whole utterance. A slot returns the words of the utterance, with their case and diacritics:

```python
from padacioso import IntentContainer

container = IntentContainer()
container.add_intent("test2", ["tell me about {thing}", "what is {thing}"])

container.calc_intent("tell me about Mycroft")
# {'entities': {'thing': 'Mycroft'}, 'conf': 0.96, 'name': 'test2'}
```

## Order of templates

Inside one intent, Padacioso tries the templates in this order:

1. Templates with no slot and no `*`, the longest first.
2. Templates with a slot or a `*`, the longest first.

The first group of equally long templates of one kind that fits the utterance decides the match. If several templates of that group fit, the highest confidence wins.

## Confidence

A match starts at 1.0. These causes lower it:

| Cause | Change |
| :--- | :--- |
| A slot with no registered entity, for each slot | `-0.04` |
| A slot with a value that is not in its registered entity, for each slot | `-0.1` |
| A template with `*` | `-(0.05 + 0.20 * s)`, where `s` is the share of words that hold `*` |

```python
container = IntentContainer()
container.add_intent("test", ["say *"])

container.calc_intent("say something, whatever")
# {'entities': {}, 'conf': 0.85, 'name': 'test'}
```

## Ties between intents

When two intents have the highest confidence, Padacioso picks one in this order:

1. A template with no slot and no `*`.
2. The template with the smaller share of slot and `*` words.
3. The smaller `*` penalty.
4. The intent name that sorts first.

`calc_intent` can stop early. After a match of 0.95 or more from a template with no slot and no `*`, it stops at the next lower match. It does not try the intents that were registered after that one.

## Fuzzy matching

`IntentContainer(fuzz=True)` turns on fuzzy matching. Padacioso uses it for an intent when no template of that intent matches.

It makes variants of each template. A variant has `*` in the place of one word, or `*` before or after the template. The utterance must match the variant.

Padacioso skips a template in these cases:

- Its number of words differs from that of the utterance by more than 2, and by more than half of the utterance.
- It has literal words, and none of them is in the utterance.

The confidence of a fuzzy match is the mean of two numbers. One number is the string similarity of the utterance and the variant. The other grows with the looseness of the variant: 0.35, plus 0.05 when the variant has a slot, plus 0.01 for each character that the variant is longer than the utterance, to a maximum of 1. Do not compare it with the values in the table above.

## Benchmark

In a checkout of the repository, this command prints precision and recall for the utterances in `benchmark/dataset.py`:

```bash
python benchmark/accuracy.py
```

---
[← Prev](templates.md) · [Home](index.md) · [Next →](python-api.md)
