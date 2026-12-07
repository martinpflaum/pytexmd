import ast
import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import string_to_tree
from pytexmd.sphinx_doc import create_config_file


class FishingMathMacroTests(unittest.TestCase):
    def test_source_definitions_expand_without_guessing_other_control_words(self):
        source = (
            r"\newcommand{\R}{\mathbb{R}}"
            r"\newcommand{\Z}{\mathbb{Z}}"
            r"\begin{document}"
            r"$\R/\Z$ $\RR/\ZZ$ $\FB(\Gamma)|_\cT$ "
            r"$ {\scriptstylet}\downarrow\downarrow{\scriptstyles} $"
            r"\end{document}"
        )
        output = string_to_tree(source).to_string()
        self.assertIn(r"\mathbb{R}/\mathbb{Z}", output)
        for name in ("RR", "ZZ", "FB", "cT", "scriptstylet", "scriptstyles"):
            self.assertIn("\\" + name, output)

    def test_explicit_mathjax_macros_reach_generated_config_and_math(self):
        macros = {"FB": r"\mathcal{B}", "cT": r"\mathcal{T}"}
        output = string_to_tree(
            r"\begin{document}$\FB(\Gamma)|_\cT$\end{document}",
            mathjax_macros=macros,
        ).to_string()
        self.assertIn(r"\FB(\Gamma)|_\cT", output)
        with tempfile.TemporaryDirectory() as directory:
            create_config_file(directory, "Test", "Test", "1", mathjax_macros=macros)
            tree = ast.parse(Path(directory, "source", "conf.py").read_text(encoding="utf-8"))
        config = next(
            node.value for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "mathjax3_config"
                    for target in node.targets)
        )
        self.assertEqual(ast.literal_eval(config)["tex"]["macros"], macros)


if __name__ == "__main__":
    unittest.main()
