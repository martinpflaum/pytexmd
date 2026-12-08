import re
import shutil
import subprocess

import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import core
from pytexmd.filter.file_maker import string_to_tree


def check_hevea_htmlonly_does_not_change_latex_counters(tmp_path):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    source = r"""\documentclass{book}
\usepackage{hevea}
\begin{document}
\frontmatter\chapter{Preface}
\begin{htmlonly}
HTML-only introduction.
\setcounter{chapter}{-1}\chapter{HTML chapter}
HTML-only chapter content.
\end{htmlonly}
\mainmatter\chapter{First}\label{first}
\section{Section}\label{section}
\chapter{Second}\label{second}
\end{document}"""
    (tmp_path / "hevea.sty").write_text(
        "\\RequirePackage{comment}\n\\excludecomment{htmlonly}\n", encoding="utf-8"
    )
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run(
        [latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
        cwd=tmp_path, check=True, capture_output=True, timeout=60,
    )
    aux = (tmp_path / "fixture.aux").read_text(encoding="utf-8")
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}", aux))
    assert expected == {"first": "1", "section": "1.1", "second": "2"}
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert {name: labels.names[core.lookup_label(name, document)] for name in expected} == expected
    output = document.to_string()
    assert "HTML-only introduction." in output
    assert "HTML chapter" in output
    assert "HTML-only chapter content." in output
    assert any(d.construct == "htmlonly" and "counter effects" in d.message for d in document.diagnostics)


def check_hevea_default_mode_preserves_htmlonly_contents():
    source = r"""\documentclass{book}
\usepackage{hevea}
\begin{document}
\begin{htmlonly}
HTML-only introduction.
\chapter{HTML chapter}
HTML-only chapter content.
\end{htmlonly}
\chapter{Main chapter}
\end{document}"""
    document = string_to_tree(source)
    output = document.to_string()
    assert "HTML-only introduction." in output
    assert "HTML chapter" in output
    assert "HTML-only chapter content." in output
    assert "Main chapter" in output


def check_htmlonly_numbering_skips_float_equation_and_refstep_counters():
    source = r"""\documentclass{article}
\usepackage{hevea}
\begin{document}
\section{First}\label{section}
\begin{htmlonly}
HTML prose.
\refstepcounter{section}
\begin{figure}\caption{HTML figure}\end{figure}
\begin{equation}x=1\end{equation}
\end{htmlonly}
\begin{figure}\caption{Main figure}\label{figure}\end{figure}
\begin{equation}x=2\label{equation}\end{equation}
\section{Second}\label{second}
\end{document}"""
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert {name: labels.names[core.lookup_label(name, document)]
            for name in ("section", "figure", "equation", "second")} == {
                "section": "1", "figure": "1", "equation": "1", "second": "2"
            }
    output = document.to_string()
    assert "HTML prose." in output
    assert "HTML figure" in output
    assert "x=1" in output


def check_similarly_named_package_does_not_exclude_htmlonly():
    source = r"""\documentclass{book}
\usepackage{not-hevea}
\begin{document}
\begin{htmlonly}\setcounter{chapter}{4}\end{htmlonly}
\chapter{First}\label{first}
\end{document}"""
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert labels.names[core.lookup_label("first", document)] == "5"


class HeveaCounterAuxTests(unittest.TestCase):
    def test_hevea_htmlonly_does_not_change_latex_counters(self):
        with tempfile.TemporaryDirectory() as directory:
            check_hevea_htmlonly_does_not_change_latex_counters(Path(directory))

    def test_hevea_default_mode_preserves_htmlonly_contents(self):
        check_hevea_default_mode_preserves_htmlonly_contents()

    def test_htmlonly_numbering_skips_float_equation_and_refstep_counters(self):
        check_htmlonly_numbering_skips_float_equation_and_refstep_counters()

    def test_similarly_named_package_does_not_exclude_htmlonly(self):
        check_similarly_named_package_does_not_exclude_htmlonly()
