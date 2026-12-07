import re
import shutil
import subprocess

import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import core
from pytexmd.filter.file_maker import string_to_tree


def check_chapter_zero_counters_match_fresh_aux(tmp_path, document_class):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    source = r"""\documentclass{CLASS}
\usepackage{amsmath}
\begin{document}
\chapter*{Introduction}
\begin{figure}\caption{First}\label{f0}\end{figure}
\begin{table}\caption{First}\label{t0}\end{table}
\begin{equation}\label{e0}1=1\end{equation}
\setcounter{chapter}{-1}
\begin{figure}\caption{Negative}\label{fn}\end{figure}
\chapter{Zero}
\begin{figure}\caption{Zero}\label{fz}\end{figure}
\chapter{One}
\begin{figure}\caption{One}\label{f1}\end{figure}
\begin{table}\caption{One}\label{t1}\end{table}
\begin{equation}\label{e1}1=1\end{equation}
\appendix\chapter{Appendix}
\begin{figure}\caption{Appendix}\label{fa}\end{figure}
\end{document}""".replace("CLASS", document_class)
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run([latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=60)
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}",
                               (tmp_path / "fixture.aux").read_text(encoding="utf-8")))
    assert expected == {"f0": "1", "t0": "1", "e0": "1", "fn": "2", "fz": "1",
                        "f1": "1.1", "t1": "1.1", "e1": "1.1", "fa": "A.1"}
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert {key: labels.names[core.lookup_label(key, document)] for key in expected} == expected


def check_explicit_counter_format_keeps_zero_prefix():
    source = r"""\documentclass{book}
\usepackage{amsmath}
\numberwithin{figure}{chapter}
\renewcommand{\thetable}{\thechapter-\arabic{table}}
\begin{document}
\begin{figure}\caption{Figure}\label{f}\end{figure}
\begin{table}\caption{Table}\label{t}\end{table}
\end{document}"""
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert labels.names[core.lookup_label("f", document)] == "0.1"
    assert labels.names[core.lookup_label("t", document)] == "0-1"


class ChapterZeroFloatAuxTests(unittest.TestCase):
    def test_chapter_zero_counters_match_fresh_aux(self):
        for document_class in ("book", "report"):
            with self.subTest(document_class=document_class), tempfile.TemporaryDirectory() as directory:
                check_chapter_zero_counters_match_fresh_aux(Path(directory), document_class)

    def test_explicit_counter_format_keeps_zero_prefix(self):
        check_explicit_counter_format_keeps_zero_prefix()
