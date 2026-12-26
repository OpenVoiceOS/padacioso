# Padacioso
<!-- agent-hint
covers: what padacioso is, how to install it, one example, and how to enable it in OpenVoiceOS
source: padacioso/__init__.py, padacioso/opm.py, pyproject.toml, test/test_padacioso.py
generated: no
verify: python3 docs/check_examples.py
see: docs/index.md
-->

Padacioso is an intent parser for [OpenVoiceOS](https://openvoiceos.org) and for Python programs. It compares an utterance with example templates that you write. It needs no training and no model files.

Padacioso is a pattern matcher, not a language understanding model. It matches only what the templates cover.

The package holds two parts:

- `IntentContainer`, a Python class that registers intents and matches text.
- A pipeline plugin, `ovos-padacioso-pipeline-plugin`, for `ovos-core`. It reads the `padatious:register_intent` message and the OVOS-INTENT-4 template messages.

## Install

```bash
uv pip install --prerelease=allow padacioso
```

These pages describe the 2.x releases, which are prereleases. Without the flag, `uv` installs 1.0.0, which has its own template parser and no OVOS-INTENT-4 support.

For OpenVoiceOS, install the plugin dependencies in the environment that runs `ovos-core`:

```bash
uv pip install --prerelease=allow "padacioso[extras]"
```

The 2.x plugin needs `ovos-bus-client` 2.4.0a1 or later. The stable `ovos-core` 2.1.1 requires `ovos-bus-client` below 2.0, so the 2.x plugin does not work with it. Use a prerelease of `ovos-core`. This command upgrades `ovos-core` and installs padacioso with it:

```bash
uv pip install --upgrade --prerelease=allow "ovos-core[plugins]"
```

## Quickstart

```python
from padacioso import IntentContainer

container = IntentContainer()
container.add_intent("buy", ["buy {item}", "purchase {item}", "get {item}", "get {item} for me"])
container.add_entity("item", ["milk", "cheese"])

container.calc_intent("buy milk")
# {'entities': {'item': 'milk'}, 'conf': 1.0, 'name': 'buy'}

container.calc_intent("buy beer")
# {'entities': {'item': 'beer'}, 'conf': 0.9, 'name': 'buy'}

container.calc_intent("bye")
# {'name': None, 'entities': {}}
```

An entity lists example values. A slot also takes other values, with a lower confidence.

## Use in OpenVoiceOS

The default pipeline does not include padacioso. Add its stage IDs to the `intents.pipeline` list in `mycroft.conf`:

- `ovos-padacioso-pipeline-plugin-high`
- `ovos-padacioso-pipeline-plugin-medium`
- `ovos-padacioso-pipeline-plugin-low`

Your list replaces the [default list](https://github.com/OpenVoiceOS/ovos-config/blob/dev/ovos_config/mycroft.conf), so keep the other stages that you need. Then restart OpenVoiceOS.

The settings of the plugin, with their default values:

```json
{
  "intents": {
    "ovos-padacioso-pipeline-plugin": {
      "conf_high": 0.95,
      "conf_med": 0.8,
      "conf_low": 0.5,
      "fuzz": false
    }
  }
}
```

| Key | Default | Effect |
| :--- | :--- | :--- |
| `conf_high` | `0.95` | The high stage takes a match with a confidence above this value. |
| `conf_med` | `0.8` | The medium stage takes a match with a confidence above this value. |
| `conf_low` | `0.5` | The low stage takes a match with a confidence above this value. |
| `fuzz` | unset (off) | Turns on [fuzzy matching](docs/matching.md#fuzzy-matching). |
| `workers` | `4` | The plugin reads this value and does not use it. |

## Documentation

| Page | What you get there |
| :--- | :--- |
| [Templates](docs/templates.md) | the template syntax, entities, and the expansion limit |
| [Matching](docs/matching.md) | the confidence rules, the order of templates, and fuzzy matching |
| [Python API](docs/python-api.md) | the methods of `IntentContainer`, keywords, and context |
| [Pipeline plugin](docs/pipeline.md) | languages, session rules, context slots, and typed slots |
| [Bus messages](docs/bus-messages.md) | the messages that the plugin reads and their fields |
| [Prerelease quirks](docs/prerelease-quirks.md) | how 2.x differs from the stable release 1.0.0 |
| [OpenVoiceOS technical manual: Padacioso](https://openvoiceos.github.io/beta-technical-manual/padacioso/) | padacioso in the OpenVoiceOS intent system |

## Credits

[Padaos](https://github.com/MycroftAI/padaos) inspired padacioso. [simplematch](https://github.com/tfeldmann/simplematch) does the pattern matching.

## License

[Apache License 2.0](LICENSE.md)
