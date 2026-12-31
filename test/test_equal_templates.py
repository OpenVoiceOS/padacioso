"""Two templates of one intent can have one rank and match one utterance.

The answer must not depend on ``PYTHONHASHSEED``, which each restart of the
assistant changes, so every case runs in a fresh interpreter per seed.
"""
import json
import os
import subprocess
import sys
import unittest

SEEDS = range(8)


def answers(intents, entities, utterance):
    """The distinct ``calc_intent`` results for *utterance* over the seeds."""
    script = (
        "import json, sys\n"
        "from padacioso import IntentContainer\n"
        "intents, entities, utterance = json.loads(sys.argv[1])\n"
        "container = IntentContainer()\n"
        "for name, values in entities: container.add_entity(name, values)\n"
        "for name, lines in intents: container.add_intent(name, lines)\n"
        "print(json.dumps(container.calc_intent(utterance)))\n")
    results = []
    for seed in SEEDS:
        run = subprocess.run(
            [sys.executable, "-c", script, json.dumps([intents, entities, utterance])],
            env={**os.environ, "PYTHONHASHSEED": str(seed)},
            stdout=subprocess.PIPE, check=True, universal_newlines=True)
        result = json.loads(run.stdout.splitlines()[-1])
        if result not in results:
            results.append(result)
    return results


class TestEqualTemplates(unittest.TestCase):
    ENTITIES = [["schedkind", ["alarme"]],
                ["mediakind", ["música", "rádio"]],
                ["mediaform", ["uma gravação", "um arquivo"]]]
    TO_KIND = "mude o som do meu {schedkind} para {mediakind}"
    TO_FORM = "mude o som do meu {schedkind} para {mediaform}"

    def test_the_template_whose_slot_lists_the_value_wins(self):
        # "alarme de prioridade alta" is no listed schedkind: 1 - 0.1 = 0.9
        for lines in ([self.TO_KIND, self.TO_FORM], [self.TO_FORM, self.TO_KIND]):
            with self.subTest(lines=lines):
                self.assertEqual(
                    answers([["change_media", lines]], self.ENTITIES,
                            "mude o som do meu alarme de prioridade alta para música"),
                    [{"name": "change_media", "conf": 0.9,
                      "entities": {"schedkind": "alarme de prioridade alta",
                                   "mediakind": "música"}}])

    def test_the_wrong_template_does_not_lose_the_request_to_another_intent(self):
        # reschedule scores 1 - 0.04 * 3 = 0.88, between the 0.9 of the
        # template that lists "música" and the 0.8 of the one that does not
        self.assertEqual(
            [a["name"] for a in answers(
                [["change_media", [self.TO_FORM, self.TO_KIND]],
                 ["reschedule", ["mude o {what} de {old} para {time}"]]],
                self.ENTITIES,
                "mude o som do meu alarme de prioridade alta para música")],
            ["change_media"])

    def test_registration_order_decides_at_equal_confidence(self):
        for first, second in (("artist", "record"), ("record", "artist")):
            with self.subTest(first=first):
                self.assertEqual(
                    answers([["play", [f"play {{{first}}}", f"play {{{second}}}"]]],
                            [], "play blue"),
                    [{"name": "play", "conf": 0.96, "entities": {first: "blue"}}])

    def test_a_longer_template_wins_over_a_better_scored_short_one(self):
        self.assertEqual(
            answers([["play", ["play {listed}", "play the {anything}"]]],
                    [["listed", ["the wall"]]], "play the wall"),
            [{"name": "play", "conf": 0.96, "entities": {"anything": "wall"}}])


if __name__ == "__main__":
    unittest.main()
