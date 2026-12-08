import re
import shutil
import subprocess

import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import core
from pytexmd.filter.file_maker import string_to_tree


SOURCES = [
    r"""\documentclass{article}
\begin{document}
\part{Part}\label{part}
\section{Section}\label{section}
\subsection{Subsection}\label{sub}
\appendix
\subsection{Before appendix section}\label{before}
\section{Appendix}\label{app}
\subsection{Appendix subsection}\label{appsub}
\end{document}""",
    r"""\documentclass{book}
\begin{document}
\chapter{Chapter}\label{chapter}
\section{Section}\label{section}
\appendix
\section{Before appendix chapter}\label{before}
\chapter{Appendix}\label{app}
\section{Appendix section}\label{appsection}
\end{document}""",
    r"""\documentclass{article}
\usepackage{amsmath}
\newtheorem{thm}{Theorem}[section]
\newtheorem{lemma}[thm]{Lemma}
\numberwithin{thm}{part}
\begin{document}
\part{Part}\section{One}\subsection{First}
\begin{thm}\label{a}A\end{thm}
\begin{lemma}\label{b}B\end{lemma}
\section{Two}
\begin{lemma}\label{c}C\end{lemma}
\subsection{Next}
\begin{thm}\label{d}D\end{thm}
\end{document}""",
]
def check_section_and_theorem_labels(tmp_path, source):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run(
        [latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
        cwd=tmp_path, check=True, capture_output=True, timeout=60,
    )
    aux = (tmp_path / "fixture.aux").read_text(encoding="utf-8")
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}", aux))
    assert expected
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    actual = {name: labels.names[core.lookup_label(name, document)] for name in expected}
    assert actual == expected


class SectionTheoremAuxParityTests(unittest.TestCase):
    def test_section_and_theorem_labels_match_fresh_aux(self):
        for index, source in enumerate(SOURCES):
            with self.subTest(case=index), tempfile.TemporaryDirectory() as directory:
                check_section_and_theorem_labels(Path(directory), source)
