"""Reduced examples from the article conversion audit."""

import unittest

from pytexmd.filter.file_maker import string_to_tree
from pytexmd.filter.preprocessor import do_commands


def convert(source, preamble=""):
    return string_to_tree(
        preamble + r"\begin{document}" + source + r"\end{document}",
        latex_numbering=True,
    ).to_string()


class ArticleConversionTests(unittest.TestCase):
    def test_inactive_figures_do_not_change_numbering(self):
        output = convert(r"""
\iffalse
\begin{figure}\caption{Hidden}\end{figure}
\iftrue ignored\else ignored\fi
\else
\begin{figure}\caption{Visible}\label{fig:visible}\end{figure}
\fi
\begin{table}\caption{Data}\label{tab:data}\end{table}
See \ref{fig:visible} and \ref{tab:data}.
""")
        self.assertNotIn("Hidden", output)
        self.assertIn("Figure 1: Visible", output)
        for label, kind in (("fig:visible", "figure"), ("tab:data", "table")):
            self.assertRegex(output, r"\(" + label + r"_0\)=\n:+\{container\} pytexmd-" + kind)
            self.assertIn(f"[1](#{label}_0)", output)

    def test_literal_conditionals_preserve_math_and_verbatim(self):
        output = convert(r"""
\iftrue $a\iff b$ \else hidden\fi
\verb|\iffalse literal\fi|
\iffalse \ifx\a\b ignored\else ignored\fi \else visible\fi
""")
        self.assertIn(r"$a\iff b$", output)
        self.assertIn(r"\iffalse literal\fi", output)
        self.assertIn("visible", output)
        self.assertNotIn("hidden", output)
        self.assertNotIn("ignored", output)

    def test_delimited_math_macro_counts_rows_and_respects_groups(self):
        output = convert(r"\startalign a&=b\\c&=d\stopalign \begin{equation}x=y\end{equation}",
                         r"\def\startalign#1\stopalign{\begin{align}#1\end{align}}")
        for number in range(1, 4):
            self.assertIn(r"\tag{" + str(number) + "}", output)
        self.assertEqual(do_commands(r"\def\foo#1\stop{[#1]}\foo{\stop} x\stop"), r"[{\stop} x]")

    def test_float_algorithm_has_an_independent_counter(self):
        output = convert(r"""
\section{Method}
\begin{algorithm}[ht]\caption{Update}
\begin{algorithmic}\label{alg:update}
\FOR{$k$ steps}\STATE{Adjust $x$.}\ENDFOR
\end{algorithmic}\end{algorithm}
See \ref{alg:update}.
""", r"\usepackage{algorithm}")
        self.assertIn("Algorithm 1: Update", output)
        self.assertIn("[1](#alg:update_0)", output)
        self.assertIn("**for**", output)
        self.assertIn("Adjust $x$.", output)
        self.assertNotIn(r"\STATE", output)

    def test_resized_tabulary_preserves_rows_and_column_alignment(self):
        output = convert(r"""
\resizebox{\linewidth}{!}{\begin{tabulary}{\linewidth}{L|C|R}
Name & Value & Units\tabularnewline
\specialrule{1pt}{-1pt}{0pt}
Length & $x$ & cm\\
\end{tabulary}}
""")
        self.assertEqual(output.count("<tr>"), 2)
        self.assertIn("text-align: center", output)
        self.assertIn("text-align: right", output)
        self.assertNotIn(r"\resizebox", output)

    def test_bare_domain_url_and_relative_href(self):
        output = convert(r"\url{github.com} \href{guide.html}{Guide}")
        self.assertIn("[github.com](<https://github.com>)", output)
        self.assertIn("[Guide](<guide.html>)", output)

    def test_strut_before_multirow_and_in_body_column_definition(self):
        output = convert(r"""
\newcolumntype{Y}[1]{p{#1}}
\begin{tabular}{Y{2cm}c}
\hline\rule{0pt}{2.0ex}\multirow{2}{*}{Group} & One\\
 & Two\\
\end{tabular}
""")
        self.assertIn('rowspan="2"', output)
        self.assertIn('width: 2cm', output)
        self.assertNotIn(r"\newcolumntype", output)
        self.assertNotIn(r"\rule", output)
