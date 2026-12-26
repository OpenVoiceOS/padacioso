# Padacioso documentation
<!-- agent-hint
covers: the reading order of the docs and one line for each page
source: docs/
generated: no
verify: python3 docs/check_examples.py
see: ../README.md
-->

Padacioso matches what a person says against example templates, with no training step.

The install command and the first example are in the [README](../README.md).

## Pages

| Page | What you get there |
| :--- | :--- |
| [Templates](templates.md) | the template syntax, entities, and the expansion limit |
| [Matching](matching.md) | the confidence rules, the order of templates, and fuzzy matching |
| [Python API](python-api.md) | the methods of `IntentContainer`, keywords, and context |
| [Pipeline plugin](pipeline.md) | languages, session rules, context slots, and typed slots |
| [Bus messages](bus-messages.md) | the messages that the plugin reads and their fields |
| [Prerelease quirks](prerelease-quirks.md) | how 2.x differs from the stable release 1.0.0 |
