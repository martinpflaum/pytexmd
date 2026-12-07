import re
import shutil
import subprocess

import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import core
from pytexmd.filter.file_maker import string_to_tree


def check_float_counters_match_fresh_aux(tmp_path, document_class):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    heading = r"\chapter" if document_class == "book" else r"\section"
    source = r"""\documentclass{CLASS}
\usepackage{amsmath}
\usepackage{caption}
\usepackage{hyperref}
\begin{document}
HEADING{First}
\begin{figure}\caption{First\label{f1}}\end{figure}
See \ref{f1}, \autoref{f1}, and \nameref{f1}.
\begin{figure}\caption*{Unnumbered}\end{figure}
\begin{table}\caption{Table}\label{t1}\end{table}
\setcounter{figure}{4}
\begin{figure}\caption{Next}\label{f2}\end{figure}
\numberwithin{table}{section}
\section{Inner}
\begin{table}\caption{Next table}\label{t2}\end{table}
\appendix
HEADING{Appendix}
\begin{figure}\caption{Appendix figure}\label{fa}\end{figure}
\end{document}""".replace("CLASS", document_class).replace("HEADING", heading)
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run([latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=60)
    aux = (tmp_path / "fixture.aux").read_text(encoding="utf-8")
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}", aux))
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert {key: labels.names[core.lookup_label(key, document)] for key in expected} == expected
    output = document.to_string()
    assert f"Figure {expected['f1']}: First" in output
    assert f"Table {expected['t1']}: Table" in output
    assert f"[Figure {expected['f1']}](#f1_0)" in output
    assert "[First](#f1_0)" in output
    for key, number in expected.items():
        assert core.ref_call(key, owner=document) == f"[{number}](#{core.lookup_label(key, document)})"


def check_default_float_reference_unchanged():
    source = r"\begin{document}\begin{figure}\caption{A}\label{f}\end{figure}\end{document}"
    document = string_to_tree(source)
    assert core.ref_call("f", owner=document) == "[figure](#f_0)"


class FloatLatexParityTests(unittest.TestCase):
    def test_float_counters_match_fresh_aux(self):
        for document_class in ("article", "book"):
            with self.subTest(document_class=document_class), tempfile.TemporaryDirectory() as directory:
                check_float_counters_match_fresh_aux(Path(directory), document_class)

    def test_default_float_reference_unchanged(self):
        check_default_float_reference_unchanged()
