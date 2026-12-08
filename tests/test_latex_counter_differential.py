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
\newtheorem{thm}{Theorem}[section]
\newtheorem{lemma}[thm]{Lemma}
\newtheorem{shared}[subsection]{Shared}
\begin{document}
\part{One}\label{part}
\section{First}\label{first}
\begin{thm}\label{t1}A\end{thm}
\begin{lemma}\label{l1}B\end{lemma}
\subsection{Sub}\label{sub}
\begin{shared}\label{shared}C\end{shared}
\subsection{Next}\label{next}
\appendix\section{Appendix}\label{app}
\begin{lemma}\label{la}D\end{lemma}
\end{document}""",
    r"""\documentclass{book}
\newtheorem{thm}{Theorem}[chapter]
\renewcommand{\thethm}{\arabic{chapter}-\arabic{thm}}
\begin{document}
\frontmatter\part{Front}\label{frontpart}
\mainmatter\part{Main}\label{mainpart}
\chapter{First}\label{chapter}\section{Section}\label{section}
\begin{thm}\label{t}A\end{thm}
\appendix\chapter{Appendix}\label{appendix}
\section{Appendix section}\label{appsection}
\begin{thm}\label{ta}B\end{thm}
\end{document}""",
    r"""\documentclass{article}
\usepackage{amsmath}
\newtheorem{thm}{Theorem}
\renewcommand{\thethm}{T\arabic{thm}}
\numberwithin{thm}{section}
\begin{document}
\section{First}\label{first}
\begin{thm}\label{t1}A\end{thm}
\section{Second}\label{second}
\begin{thm}\label{t2}B\end{thm}
\end{document}""",
]
def check_counters_match_fresh_latex_aux(tmp_path, source):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    tex = tmp_path / "fixture.tex"
    tex.write_text(source, encoding="utf-8")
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


class LatexCounterDifferentialTests(unittest.TestCase):
    def test_counters_match_fresh_latex_aux(self):
        for index, source in enumerate(SOURCES):
            with self.subTest(case=index), tempfile.TemporaryDirectory() as directory:
                check_counters_match_fresh_latex_aux(Path(directory), source)
