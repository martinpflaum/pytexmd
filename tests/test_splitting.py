import unittest

from pytexmd.filter.splitting import begin_end_split, position_of, split_on_next


class PositionOfTests(unittest.TestCase):
    def test_command_boundaries(self):
        cases = [
            (r"\section", r"\section", 0),
            (r"x\section{title}", r"\section", 1),
            ("\\section\n", r"\section", 0),
            (r"\sectional \section*", r"\section", 11),
            (r"\sectional", r"\section", -1),
            ("\\section\t", r"\section", -1),
            (r"\section2", r"\section", -1),
            (r"\section*{title}", r"\section*", 0),
            (r"\section*more", r"\section*", -1),
        ]
        for source, token, expected in cases:
            with self.subTest(source=source, token=token):
                self.assertEqual(position_of(source, token), expected)

    def test_missing_and_literal_tokens(self):
        for safe in (True, False):
            with self.subTest(safe=safe):
                self.assertEqual(position_of("", r"\section", safe), -1)
                self.assertEqual(position_of("text", r"\section", safe), -1)
                self.assertEqual(position_of(r"\sectional", r"\section", safe), -1 if safe else 0)
                self.assertEqual(position_of(r"x\begin{env}", r"\begin{env}", safe), 1)
        self.assertEqual(position_of("text", "", True), 0)

    def test_invalid_inputs_and_empty_separator(self):
        with self.assertRaisesRegex(ValueError, "Input must be a string"):
            position_of(None, r"\section")
        with self.assertRaisesRegex(ValueError, "begin_name must be a string"):
            position_of("text", None)
        with self.assertRaisesRegex(ValueError, "empty separator"):
            position_of("text", "", False)

    def test_malformed_delimiters_keep_existing_split_results(self):
        self.assertEqual(split_on_next("text", r"\missing"), ("text", ""))
        self.assertEqual(begin_end_split(r"before\begin{x}unfinished", r"\begin{x}", r"\end{x}"),
                         ("before", "unfinished", ""))


if __name__ == "__main__":
    unittest.main()
