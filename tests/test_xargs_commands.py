import re
import unittest

from pytexmd.filter import string_to_tree
from pytexmd.filter.extended import ConversionWarning
from pytexmd.filter.preprocessor import do_commands


UNIFORM_DEFINITIONS = r"""
\newcommandx{\unif}[1][1={a,b}]{\textrm{Unif}\left({#1}\right)}
\newcommandx{\unifd}[1][1={a,\ldots,b}]{\textrm{Unif}\left\{{#1}\right\}}
\newcommandx{\dunif}[3][1=x,2=a,3=b]{\frac{I(#2<#1<#3)}{#3-#2}}
\newcommandx{\dunifd}[3][1=x,2=a,3=b]{\frac{I(#2\le#1\le#3)}{#3-#2+1}}
\newcommandx{\punif}[3][1=x,2=a,3=b]{\begin{cases} 0 & #1 < #2 \\ \frac{#1-#2}{#3-#2} & #2 < #1 < #3 \\ 1 & #1 > #3 \end{cases}}
\newcommandx{\punifd}[3][1=x,2=a,3=b]{\begin{cases} 0 & #1 < #2 \\ \frac{\lfloor#1\rfloor-#2+1}{#3-#2} & #2 \le #1 \le #3 \\ 1 & #1 > #3 \end{cases}}
"""


class XargsCommandTests(unittest.TestCase):
    def test_cookbook_uniform_macros_use_defaults_and_explicit_arguments(self):
        source = UNIFORM_DEFINITIONS + r"""
$\unif$ $\unif[0,1]$ $\unifd$
$\dunif$ $\dunif[y][0][1]$ $\dunifd$
$\punif$ $\punif[y][0][1]$ $\punifd$
"""
        output = do_commands(source)

        self.assertIn(r"\textrm{Unif}\left({a,b}\right)", output)
        self.assertIn(r"\textrm{Unif}\left({0,1}\right)", output)
        self.assertIn(r"\textrm{Unif}\left\{{a,\ldots,b}\right\}", output)
        self.assertIn(r"\frac{I(a<x<b)}{b-a}", output)
        self.assertIn(r"\frac{I(0<y<1)}{1-0}", output)
        self.assertIn(r"\frac{I(a\le x\le b)}{b-a+1}", output)
        self.assertIn(r"\frac{x-a}{b-a}", output)
        self.assertIn(r"\frac{y-0}{1-0}", output)
        self.assertIn(r"\lfloor x\rfloor-a+1", output)
        self.assertNotIn(r"\lfloorx", output)
        self.assertNotIn(r"\newcommandx", output)
        self.assertIsNone(re.search(
            r"\\(?:unif|unifd|dunif|dunifd|punif|punifd)(?![A-Za-z])", output
        ))

    def test_optional_arguments_can_surround_required_arguments(self):
        source = (r"\newcommandx*\coord[3][1=1,3=n]{(#2_{#1},\ldots,#2_{#3})}"
                  r"\coord{x} \coord[0]{y} \coord{z}[m] \coord[0]{t}[m]")
        self.assertEqual(
            do_commands(source),
            r"(x_{1},\ldots,x_{n}) (y_{0},\ldots,y_{n}) "
            r"(z_{1},\ldots,z_{m}) (t_{0},\ldots,t_{m})",
        )

    def test_usedefault_skips_an_optional_argument(self):
        source = (r"\newcommandx\test[2][1=A,2=B,usedefault]{(#1,#2)}"
                  r"\test[b] \test[][b] \test[X][Y]")
        self.assertEqual(do_commands(source), "(b,B) (A,b) (X,Y)")

    def test_malformed_or_unsupported_default_lists_are_preserved(self):
        declarations = (
            r"\newcommandx{\bad}[1][2=x]{#1}\bad",
            r"\newcommandx{\bad}[1][key=x]{#1}\bad",
            r"\newcommandx{\bad}[1][addprefix=\global]{#1}\bad",
            r"\newcommandx{\bad}[1][1={x]{#1}\bad",
        )
        for source in declarations:
            with self.subTest(source=source):
                self.assertEqual(do_commands(source), source)

    def test_xargs_expansion_retains_the_recursion_limit(self):
        source = r"\newcommandx{\grow}[1][1=x]{\grow[#1#1]#1}\grow"
        with self.assertWarns(ConversionWarning):
            output = do_commands(source)
        self.assertLessEqual(len(output), 262144)
        self.assertIn(r"\grow", output)

    def test_xargs_macros_are_expanded_before_myst_mathjax_output(self):
        source = (UNIFORM_DEFINITIONS + r"\begin{document}"
                  r"$\unif[0,1]$ and $\dunif[y][0][1]$ and $\punifd$"
                  r"\end{document}")
        output = string_to_tree(source).to_string()

        self.assertIn(r"\textrm{Unif}\left({0,1}\right)", output)
        self.assertRegex(output, r"\\frac\{I\(0\s*<\s*y\s*<\s*1\)\}\{1-0\}")
        self.assertIn(r"\lfloor x\rfloor-a+1", output)
        self.assertIsNone(re.search(
            r"\\(?:unif|unifd|dunif|dunifd|punif|punifd)(?![A-Za-z])", output
        ))


if __name__ == "__main__":
    unittest.main()
