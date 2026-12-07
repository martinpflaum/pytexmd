import unittest
import warnings

from pytexmd.filter.core import Element
from pytexmd.filter.equations import DefaultEquation
from pytexmd.filter.file_maker import string_to_tree


class RenderedContent(Element):
    def to_string(self):
        return self._modifiable_content


class EquationRowTests(unittest.TestCase):
    def test_default_subequations_keep_existing_label_and_manual_tag_handling(self):
        source = r"""\begin{document}
\begin{subequations}\label{parent}
\begin{equation}x\tag{A}\label{child}\end{equation}
\begin{align*}y&=1\tag{B}\label{star}\end{align*}
\end{subequations}
See \ref{parent}, \eqref{child}, and \eqref{star}.
\end{document}"""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            implicit = string_to_tree(source).to_string()
            explicit = string_to_tree(source, latex_numbering=False).to_string()
        self.assertEqual(implicit, explicit)
        self.assertIn(r"\beginsubequations", implicit)
        self.assertIn(r"\endsubequations", implicit)
        self.assertIn("(parent_0)=", implicit)
        self.assertIn("[reference](#parent_0)", implicit)
        self.assertIn("[(A)](#child_0)", implicit)
        self.assertIn("[(B)](#star_0)", implicit)
        self.assertIn(r"x\tag{A}", implicit)
        self.assertIn(r"y&=1\tag{B}", implicit)

    def test_transformed_extra_rows_are_not_truncated(self):
        equation = DefaultEquation("original", None, r"\begin{align}", r"\end{align}")
        equation.children = [RenderedContent(r"first\\second\\third", equation)]
        equation.tags = ["1"]

        output = equation.to_string()
        assert r"first\tag{1}" in output
        assert r"second \\ third" in output
        assert output.count(r"\tag{") == 1

    def test_fewer_transformed_rows_do_not_create_empty_rows(self):
        equation = DefaultEquation("original", None, r"\begin{align}", r"\end{align}")
        equation.children = [RenderedContent("remaining", equation)]
        equation.tags = ["1", "2"]

        output = equation.to_string()
        assert r"remaining\tag{1}" in output
        assert r"\tag{2}" not in output
        assert r"\\" not in output

    def test_multilabel_equation_keeps_nested_matrix_intact(self):
        source = r"""\begin{document}
\begin{align} A &= \begin{matrix} a \\ b \end{matrix}\label{first} \\
 B &= c\label{second}\end{align}
After.
\end{document}"""
        output = string_to_tree(source).to_string()
        assert r"\begin{matrix} a \\ b \end{matrix}" in output
        assert "B &= c" in output
        assert "After." in output
        assert "(first_0)=" in output
        assert "(second_0)=" in output


    def test_multilabel_equation_retains_optional_row_spacing(self):
        source = r"""\begin{document}
\begin{align}a\label{first}\\[2mm] b\label{second}\end{align}
\end{document}"""
        output = string_to_tree(source).to_string()
        assert r"a\\[2mm] b" in output
        assert "(first_0)=" in output
        assert "(second_0)=" in output

    def test_matrix_and_row_spacing_stay_with_their_rows(self):
        source = r"""\begin{document}
\begin{align} A &= \begin{matrix} a \\ b \end{matrix}\\[2mm]
 B &= c\label{first}\\[3mm] C &= d\label{second}\end{align}
After.
\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertIn(r"\begin{matrix} a \\ b \end{matrix}\\[2mm]", output)
        self.assertIn(r"B &= c\\[3mm] C &= d", output)
        self.assertIn("C &= d", output)
        self.assertIn("After.", output)
        self.assertIn("(first_0)=", output)
        self.assertIn("(second_0)=", output)

    def test_numbered_rows_keep_spacing_and_nested_matrix(self):
        source = r"""\begin{document}
\begin{align} A &= \begin{matrix} a \\ b \end{matrix}\\[2mm]
 B &= c\label{second}\end{align}
\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        self.assertIn(r"\begin{matrix} a \\ b \end{matrix}\tag{1} \\[2mm]", output)
        self.assertIn(r"B &= c\tag{2}", output)
