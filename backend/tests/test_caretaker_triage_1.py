import unittest
from testforge.defects.triage import words

class TestStopWords(unittest.TestCase):
    def test_apostrophe_stop_word(self):
        self.assertEqual(words("can't"), set(), "Words with apostrophes should be filtered as stop words")

if __name__ == "__main__":
    unittest.main()