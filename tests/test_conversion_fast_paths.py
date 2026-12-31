import unittest
from unittest.mock import patch

from pytexmd.filter import core, equations
from pytexmd.filter.file_maker import string_to_tree


class ConversionFastPathTests(unittest.TestCase):
    def test_math_matches_delimiter_expansion(self):
        source = r"""\begin{document}
\section{A}
Inline $\frac{x_{1}}{y^2}$ and \(\text{a} + \text{b}\).
\begin{align}
  a &= \frac{b}{c}\label{eq:a}\\[2pt]
  d &= \begin{matrix}e&f\\g&h\end{matrix}\label{eq:d}
\end{align}
See \eqref{eq:a} and \eqref{eq:d}.
\end{document}"""
        for numbered in (False, True):
            with self.subTest(numbered=numbered):
                actual = string_to_tree(source, latex_numbering=numbered).to_string()
                # A nonmatching rule exercises the original delimiter-based path.
                with patch.object(equations, "LATEX_REPLACEMENTS", [("unused", "other")]):
                    expected = string_to_tree(source, latex_numbering=numbered).to_string()
                self.assertEqual(actual, expected)

    def test_math_node_count_does_not_scale_with_delimiters(self):
        fragment = r"\frac{a}{b}" * 100
        node = equations.apply_latex_protection(equations.InlineLatex(fragment, None))
        self.assertEqual(len(node.children), 1)
        self.assertEqual(node.children[0].to_string(), fragment)

    def test_repeated_misses_are_local_to_one_pass(self):
        root = core.Undefined("", None)
        root.children = [core.Undefined("same", root) for _ in range(5)]
        rule = core.GuardianSearcher("other")
        with patch.object(rule, "position", wraps=rule.position) as search:
            root.expand([rule], cache_misses=True)
            search.assert_called_once_with("same")
            root.expand([rule], cache_misses=True)
            self.assertEqual(search.call_count, 2)
        root.expand([core.GuardianSearcher("same")], cache_misses=True)
        root._finish_up()
        self.assertEqual(root.to_string(), "same" * 5)
