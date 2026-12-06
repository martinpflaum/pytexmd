import re
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import unittest

from pytexmd.filter import string_to_tree
from pytexmd.filter.extended import protect_literals
from sphinx.cmd.build import build_main
from pytexmd.sphinx_doc import create_config_file
import sphinxcontrib.tikz as tikz_extension


def test_forest_preserves_source_and_setup():
    source = (r"\forestset{my tree/.style={for tree={draw}}}"
              r"\newcommand{\leafname}{Leaf}"
              r"\begin{document}\begin{forest} my tree [Root [\leafname]]\end{forest}"
              r"\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}\end{document}")
    output = string_to_tree(source).to_string()
    forest, tikz = output.split("```{tikz}")[1:]
    assert r"\forestset{my tree/.style={for tree={draw}}}" in forest
    assert r"\newcommand{\leafname}{Leaf}" in forest
    assert r"\begin{forest} my tree [Root [\leafname]]\end{forest}" in forest
    assert r"\forestset" not in tikz


def test_forest_comments_nesting_and_literal_code():
    source = (r"\begin{verbatim}\begin{forest}ignored\end{forest}\end{verbatim}"
              "\\begin{forest}[A % \\end{forest}\n"
              r"[B {\begin{forest}[C]\end{forest}}]]\end{forest} after")
    tokenized, literals = protect_literals(source)
    assert len(literals.drawings) == 1
    assert "after" in tokenized
    drawing = next(iter(literals.drawings.values()))
    assert drawing.count(r"\end{forest}") == 3


def test_sphinx_loads_forest_only_for_forest_diagrams():
    preambles = []

    def render(translator, node, *args, **kwargs):
        preambles.append(translator.builder.config.tikz_latex_preamble)
        return "_images/test.png"

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        create_config_file(str(root), "Test", "Author", "1")
        source = root / "source"
        (source / "references.bib").write_text("", encoding="utf-8")
        (source / "index.md").write_text(
            "# Test\n\n```{tikz}\n\\begin{forest}[A [B]]\\end{forest}\n```\n\n"
            "```{tikz}\n\\draw (0,0)--(1,1);\n```\n", encoding="utf-8")
        with patch("sphinxcontrib.tikz.render_tikz", side_effect=render), patch("shutil.which", return_value="executable"):
            assert build_main(["-b", "html", str(source), str(root / "build")]) == 0
    assert len(preambles) == 2
    assert r"\usepackage{forest}" in preambles[0]
    assert r"\usepackage{forest}" not in preambles[1]


@unittest.skipUnless(shutil.which("pdflatex"), "pdflatex not installed")
def test_forest_compiles():
    source = (r"\begin{document}\begin{forest}{for tree={draw,align=center}}"
              r"[{\scriptsize Insert Square Peg}\\ $\longrightarrow$"
              r"[{\scriptsize Move Peg \\ \scriptsize to Surface}]]\end{forest}\end{document}")
    output = string_to_tree(source).to_string()
    drawing = re.search(r"```\{tikz\}[^\n]*\n(?:[^\n]*\n)*?\n(.*?)\n```", output, re.S)
    assert drawing
    with tempfile.TemporaryDirectory() as directory:
        create_config_file(directory, "Test", "Author", "1")
        with patch.dict(tikz_extension.__dict__):
            runpy.run_path(str(Path(directory, "source", "conf.py")))
            snippet = tikz_extension.cleanup_tikzcode(None, {"tikz": drawing.group(1)})
            embedded = r"\begin{tikzpicture}\node {\begin{forest}[A]\end{forest}};\end{tikzpicture}"
            assert tikz_extension.cleanup_tikzcode(None, {"tikz": embedded}) == embedded
        assert not snippet.startswith(r"\begin{tikzpicture}")
        tex = "\\documentclass[12pt,tikz]{standalone}\n\\usepackage{forest}\n\\begin{document}\n" + snippet + "\n\\end{document}\n"
        Path(directory, "drawing.tex").write_text(tex, encoding="utf-8")
        result = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "drawing.tex"],
                                cwd=directory, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stdout + result.stderr


class ForestDiagramTests(unittest.TestCase):
    test_forest_preserves_source_and_setup = staticmethod(test_forest_preserves_source_and_setup)
    test_forest_comments_nesting_and_literal_code = staticmethod(test_forest_comments_nesting_and_literal_code)
    test_sphinx_loads_forest_only_for_forest_diagrams = staticmethod(test_sphinx_loads_forest_only_for_forest_diagrams)
    test_forest_compiles = staticmethod(test_forest_compiles)
