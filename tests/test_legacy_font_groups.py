import unittest
import warnings

from pytexmd.filter.file_maker import string_to_tree


class LegacyFontGroupTests(unittest.TestCase):
    def convert(self, body):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            document = string_to_tree(r"\begin{document}" + body + r"\end{document}")
        return document.to_string(), [str(warning.message) for warning in caught]

    def test_group_scope_nested_braces_and_math(self):
        output, diagnostics = self.convert(
            r"Before {\it relativization of $\phi_{x}$ to {a set}} after; "
            r"{\bf finite} collection. ${\it x}$."
        )
        self.assertIn(r"Before *relativization of $\phi_{x}$ to a set* after", output)
        self.assertIn("**finite** collection", output)
        self.assertIn(r"${\it x}$", output)
        self.assertFalse(any(message.startswith((r"\it:", r"\bf:")) for message in diagnostics))

    def test_font_reset_within_formatted_text_is_not_misrepresented(self):
        output, diagnostics = self.convert(r"\textbf{bold {\it italic} bold}")
        self.assertIn(r"\it italic", output)
        self.assertTrue(any(message.startswith(r"\it:") for message in diagnostics))

    def test_nested_switch_in_unsupported_group_is_not_converted(self):
        output, diagnostics = self.convert(r"{\bf bold {\it italic} bold} outside")
        self.assertIn(r"\it italic", output)
        self.assertTrue(any(message.startswith(r"\it:") for message in diagnostics))

    def test_conflicting_switch_and_ungrouped_declaration_are_diagnosed(self):
        output, diagnostics = self.convert(r"{\it italic \rm roman} outside. \bf ungrouped.")
        self.assertTrue(any(message.startswith(r"\it:") for message in diagnostics))
        self.assertTrue(any(message.startswith(r"\bf:") for message in diagnostics))
        self.assertNotIn("*italic", output)

    def test_command_prefix_and_unclosed_group_are_not_interpreted(self):
        _, diagnostics = self.convert(r"{\itemize text} {\it unfinished")
        self.assertTrue(any(message.startswith(r"\it:") for message in diagnostics))
        self.assertTrue(any(message.startswith(r"\itemize:") for message in diagnostics))


if __name__ == "__main__":
    unittest.main()
