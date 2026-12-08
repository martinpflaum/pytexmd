import unittest

from pytexmd.filter.file_maker import string_to_tree


class MathTableColumnTests(unittest.TestCase):
    def test_math_column_modifiers_preserve_cell_math(self):
        source = r"""\begin{document}
\begin{tabular}{l*2{>{\begin{math}\displaystyle}c<{\end{math}}}}
Text & \text{Header} & x \\
ordered & n^{\underline k} & \frac{n!}{k!} \\
other & \begin{cases}1 & x\\0 & y\end{cases} & \\
\end{tabular}
\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertIn(r"$\displaystyle n^{\underline k}$", output)
        self.assertIn(r"$\displaystyle \frac{n!}{k!}$", output)
        self.assertIn(r"$\displaystyle \text{Header}$", output)
        self.assertIn(r"\begin{cases}1 & x\\0 & y\end{cases}", output)
        self.assertNotIn("<u>", output)

    def test_multicolumn_layout_overrides_math_column(self):
        source = r"""\begin{document}
\begin{tabular}{>{$}c<{$}l}
\multicolumn{1}{c}{\underline{Heading}} & text \\
x & text
\end{tabular}\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertIn("<u>Heading</u>", output)
        self.assertIn("$x$", output)


if __name__ == "__main__":
    unittest.main()
