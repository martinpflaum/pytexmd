import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import string_to_tree
from pytexmd.filter.extended import protect_literals


class PgfMathDrawingTests(unittest.TestCase):
    def test_function_is_in_each_drawing_not_document_text(self):
        declaration = ("\\pgfmathdeclarefunction{gauss}{2}{\\pgfmathparse{#1+(#2)}%\n}"
                       "\n")
        source = (r"\begin{document}" + declaration
                  + r"\begin{tikzpicture}\draw (0,0) -- (1,1);\end{tikzpicture}"
                  + r"\begin{tikzpicture}\draw (0,0) -- (2,2);\end{tikzpicture}"
                  + r"\end{document}")
        output = string_to_tree(source).to_string()
        self.assertEqual(output.count(declaration.strip()), 2)
        self.assertNotIn(r"\pgfmathdeclarefunction", output.split("```{tikz}", 1)[0])
        for drawing in output.split("```{tikz}")[1:]:
            self.assertLess(drawing.index(declaration.strip()), drawing.index(r"\begin{tikzpicture}"))

    def test_code_and_comments_are_not_treated_as_declarations(self):
        source = ("% \\pgfmathdeclarefunction{fake}{1}{bad}\n"
                  r"\begin{verbatim}\pgfmathdeclarefunction{fake}{1}{bad}\end{verbatim}"
                  r"\begin{tikzpicture}\draw (0,0);\end{tikzpicture}")
        _, literals = protect_literals(source)
        drawing = next(value for value in literals.values() if "```{tikz}" in value)
        self.assertNotIn("pgfmathdeclarefunction", drawing)

    def test_declaration_without_drawing_is_not_discarded(self):
        declaration = r"\pgfmathdeclarefunction{f}{1}{\pgfmathparse{#1}}"
        tokenized, literals = protect_literals(declaration)
        for token, value in literals.items():
            tokenized = tokenized.replace(token, value)
        self.assertEqual(tokenized, declaration)

    @unittest.skipUnless(shutil.which("pdflatex"), "pdflatex not installed")
    def test_converted_function_compiles_with_pgfplots(self):
        source = (r"\begin{document}"
                  r"\pgfmathdeclarefunction{mycurve}{1}{\pgfmathparse{#1*#1}}"
                  r"\begin{tikzpicture}\begin{axis}"
                  r"\addplot[domain=0:1,samples=3] {mycurve(x)};"
                  r"\end{axis}\end{tikzpicture}\end{document}")
        output = string_to_tree(source).to_string()
        drawing = re.search(r"```\{tikz\}[^\n]*\n(?:[^\n]*\n)*?\n(.*?)\n```", output, re.S)
        self.assertIsNotNone(drawing)
        tex = ("\\documentclass{standalone}\n\\usepackage{pgfplots}\n"
               "\\begin{document}\n" + drawing.group(1) + "\n\\end{document}\n")
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "drawing.tex").write_text(tex, encoding="utf-8")
            result = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "drawing.tex"],
                cwd=directory, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(Path(directory, "drawing.pdf").is_file())


if __name__ == "__main__":
    unittest.main()
