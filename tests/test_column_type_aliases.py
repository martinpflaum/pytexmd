import unittest

from pytexmd.filter.extended import ConversionWarning
from pytexmd.filter.file_maker import string_to_tree
from pytexmd.filter.preprocessor import expand_column_types


def test_column_alias_preserves_math_and_braces():
    source = r"""\begin{document}
\newcolumntype{M}{>{\begin{math}\displaystyle}c<{\end{math}}}
\begin{tabular}{l*2{M}} text & \frac{a}{b} & x_{i} \\ \end{tabular}
\end{document}"""
    output = string_to_tree(source).to_string()
    assert r"$\displaystyle \frac{a}{b}$" in output
    assert r"$\displaystyle x_{i}$" in output


def test_aliases_are_sequential_and_do_not_expand_modifier_arguments():
    source = (r"\begin{tabular}{M}x\end{tabular}"
              r"\newcolumntype{M}{>{\text{M}}c}"
              r"\begin{tabular}{*{2}{M}}x\end{tabular}")
    output = expand_column_types(source)
    assert r"\begin{tabular}{M}" in output
    assert r"\begin{tabular}{*{2}{>{\text{M}}c}}" in output


def test_parameterized_alias_is_not_expanded():
    source = r"\newcolumntype{M}[1]{p{#1}}\begin{tabular}{M{2cm}}x\end{tabular}"
    assert expand_column_types(source) == source


def test_parameterized_redefinition_invalidates_previous_alias():
    source = (r"\newcolumntype{M}{c}\newcolumntype{M}[1]{p{#1}}"
              r"\begin{tabular}{M{2cm}}x\end{tabular}")
    assert r"\begin{tabular}{M{2cm}}" in expand_column_types(source)


def test_exponential_alias_expansion_is_bounded(leaf):
    names = "ABCDEFGHIJKLMNOPQRST"
    declarations = r"\newcolumntype{" + names[-1] + "}{" + leaf + "}"
    declarations += "".join(
        r"\newcolumntype{" + name + "}{" + following * 2 + "}"
        for name, following in zip(names, names[1:])
    )
    table = r"\begin{tabular}  {A}x\end{tabular}"
    source = declarations + table + r"\begin{tabular}{c}y\end{tabular}"
    with unittest.TestCase().assertWarnsRegex(ConversionWarning, "column types.*limit"):
        output = expand_column_types(source)
    assert output == table + r"\begin{tabular}{c}y\end{tabular}"


def test_deep_repetition_is_bounded_and_preserved():
    spec = "*{2}{" * 1100 + "c" + "}" * 1100
    table = r"\begin{tabular}  {" + spec + r"}x\end{tabular}"
    with unittest.TestCase().assertWarnsRegex(ConversionWarning, "column types.*limit"):
        assert expand_column_types(table) == table


def test_normal_alias_chain_and_cycle():
    source = (r"\newcolumntype{A}{BB}\newcolumntype{B}{c}"
              r"\newcolumntype{C}{D}\newcolumntype{D}{C}"
              r"\begin{tabular}{*{2}{A}C}x\end{tabular}")
    assert expand_column_types(source) == r"\begin{tabular}{*{2}{cc}C}x\end{tabular}"


class ColumnTypeAliasTests(unittest.TestCase):
    def test_parameterized_aliases_in_tabular_star(self):
        source = r"""\newcolumntype{L}[1]{>{\raggedright\let\newline\\\arraybackslash\hspace{0pt}}m{#1}}
\newcolumntype{C}[1]{>{\centering\let\newline\\\arraybackslash\hspace{0pt}}m{#1}}
\newcolumntype{R}[1]{>{\raggedleft\let\newline\\\arraybackslash\hspace{0pt}}m{#1}}
\begin{document}
\begin{tabular*}{\textwidth}{|L{2.5cm}|L{14.2cm}@{}|C{3cm}|R{4cm}|}
Left & Wide & Center & Right \\
\end{tabular*}
\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertIn('style="text-align: left; width: 2.5cm"', output)
        self.assertIn('style="text-align: left; width: 14.2cm"', output)
        self.assertIn('style="text-align: center; width: 3cm"', output)
        self.assertIn('style="text-align: right; width: 4cm"', output)
        for text in ("Left", "Wide", "Center", "Right"):
            self.assertIn(text, output)

    test_column_alias_preserves_math_and_braces = staticmethod(test_column_alias_preserves_math_and_braces)
    test_aliases_are_sequential_and_do_not_expand_modifier_arguments = staticmethod(test_aliases_are_sequential_and_do_not_expand_modifier_arguments)
    test_parameterized_alias_is_not_expanded = staticmethod(test_parameterized_alias_is_not_expanded)
    test_parameterized_redefinition_invalidates_previous_alias = staticmethod(test_parameterized_redefinition_invalidates_previous_alias)
    test_deep_repetition_is_bounded_and_preserved = staticmethod(test_deep_repetition_is_bounded_and_preserved)
    test_normal_alias_chain_and_cycle = staticmethod(test_normal_alias_chain_and_cycle)

    def test_exponential_alias_expansion_is_bounded(self):
        for leaf in ("c", ""):
            with self.subTest(leaf=leaf):
                test_exponential_alias_expansion_is_bounded(leaf)
