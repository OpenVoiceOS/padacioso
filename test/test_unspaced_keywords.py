"""OVOS-INTENT-2 §4.3: keyword boundaries in scripts without spaces."""
import unittest

from padacioso import IntentContainer


class TestUnspacedKeywords(unittest.TestCase):
    def assert_keyword(self, text, keyword, present):
        required = IntentContainer()
        required.add_intent("it", [text])
        required.require_keywords("it", [keyword])
        self.assertEqual(required.calc_intent(text)["name"], "it" if present else None)

        excluded = IntentContainer()
        excluded.add_intent("it", [text])
        excluded.exclude_keywords("it", [keyword])
        self.assertEqual(excluded.calc_intent(text)["name"], None if present else "it")

    def test_characters_form_a_keyword_without_spaces(self):
        for text, keyword in [("播放音乐", "音乐"), ("音楽を流す", "音楽"),
                              ("พูดสวัสดี", "สวัสดี")]:
            with self.subTest(text=text):
                self.assert_keyword(text, keyword, True)

    def test_keyword_characters_must_be_consecutive(self):
        self.assert_keyword("播放音乐", "播音", False)

    def test_latin_words_keep_their_boundaries(self):
        self.assert_keyword("在WordNet中", "wordnet", True)
        self.assert_keyword("在WordNet中", "word", False)
