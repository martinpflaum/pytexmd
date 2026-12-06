import tempfile
import unittest
from pathlib import Path

from pytexmd.config import DEFAULT_MATHJAX_MACROS
from pytexmd.filter import string_to_tree
from pytexmd.filter.file_maker import split_document_to_files
from pytexmd.filter.preprocessor import run_preprocessor


class MathPreprocessorFixTests(unittest.TestCase):
    def convert(self, content):
        return string_to_tree(r"\begin{document}" + content + r"\end{document}")

    def test_mathjax_has_safe_text_font_aliases(self):
        self.assertEqual(DEFAULT_MATHJAX_MACROS["textsc"], [r"\mathrm{#1}", 1])
        self.assertEqual(DEFAULT_MATHJAX_MACROS["textsf"], [r"\mathsf{#1}", 1])

    def test_hyp_conditional_is_removed_inside_ensuremath(self):
        preamble = (r"\newcommand{\hyp}[2]{"
                    r"\ensuremath{H_0:#1 \ifhmode\quad\text{versus}\quad\fi\text{ vs. } H_1:#2}}")
        document = string_to_tree(
            preamble + r"\begin{document}"
            r"\[\hyp{\beta_j=0}{\beta_j\neq0}\]"
            r"Wald: $\hyp{\beta_1=0}{\beta_1\neq0}$."
            r"\end{document}"
        )
        output = document.to_string()

        self.assertNotIn(r"\ifhmode", output)
        self.assertNotIn(r"\fi", output)
        self.assertNotIn("versus", output)
        self.assertEqual(output.count(r"\text{ vs. }"), 2)
        self.assertIn(r"H_0:\beta_j=0 \text{ vs. } H_1:\beta_j\neq0", output)
        self.assertIn(r"H_0:\beta_1=0 \text{ vs. } H_1:\beta_1\neq0", output)

    def test_ifhmode_uses_else_in_math_but_horizontal_mode_in_text(self):
        source = (r"\ensuremath{A\ifhmode H\else M\fi"
                  r"\text{\ifhmode T\else F\fi}} \ifhmode Outside\fi")
        self.assertEqual(
            run_preprocessor(source),
            r"\ensuremath{A M\text{ T}} \ifhmode Outside\fi",
        )
        broken = r"\ensuremath{A\ifhmode B}"
        self.assertEqual(run_preprocessor(broken), broken)

    def test_inline_math_footnote_has_matching_marker_and_body(self):
        output = self.convert(
            r"$\text{Notation}\footnotemark$\footnotetext{Math-adjacent note.}"
        ).to_string()

        self.assertIn(r"$\text{Notation}$[^pytexmd-note-math-1]", output)
        self.assertIn("[^pytexmd-note-math-1]: Math-adjacent note.", output)
        self.assertNotIn(r"\footnotemark", output)
        self.assertNotIn(r"\footnotetext", output)

    def test_automatic_math_table_footnote_survives_section_splitting(self):
        document = self.convert(r"""
\section{Discrete Distributions}
\begin{tabular}{@{}l*2{>{\begin{math}\displaystyle}c<{\end{math}}}@{}}
A & \text{Notation}\footnotemark & x
\end{tabular}
\footnotetext{We use $\gamma(s,x)$ for the Gamma function.}
""")
        with tempfile.TemporaryDirectory() as directory:
            split_document_to_files(document, directory)
            output = Path(directory, "discrete_distributions.md").read_text(encoding="utf-8")

        self.assertIn(r"$\displaystyle \text{Notation}$[^pytexmd-note-math-1]", output)
        self.assertIn(
            "[^pytexmd-note-math-1]: We use $\\gamma(s,x)$ for the Gamma function.",
            output,
        )
        self.assertNotIn(r"\footnotemark", output)
        self.assertNotIn(r"\footnotetext", output)


if __name__ == "__main__":
    unittest.main()
