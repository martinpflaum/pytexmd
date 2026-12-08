import re
import shutil
import subprocess

import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import core
from pytexmd.filter.file_maker import string_to_tree


def check_enumeration_current_label_matches_fresh_aux(tmp_path):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    source = r"""\documentclass{article}
\begin{document}
\section{Section}\label{section}
\begin{enumerate}
\item\label{first-immediate} First \label{first-later}
\begin{enumerate}
\item\label{nested-immediate} Nested \label{nested-later}
\item Second nested \label{nested-second}
\end{enumerate}
Back in first \label{after-nested}
\item Second \label{second}
\item[Custom] Custom \label{custom}
\end{enumerate}
After list \label{after-list}
\end{document}"""
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run(
        [latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
        cwd=tmp_path, check=True, capture_output=True, timeout=60,
    )
    aux = (tmp_path / "fixture.aux").read_text(encoding="utf-8")
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}", aux))
    assert expected == {
        "section": "1", "first-immediate": "1", "first-later": "1",
        "nested-immediate": "1a", "nested-later": "1a", "nested-second": "1b",
        "after-nested": "1", "second": "2", "custom": "2", "after-list": "1",
    }
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert {key: labels.names[core.lookup_label(key, document)] for key in expected} == expected


def check_custom_enumeration_and_refstep_match_fresh_aux(tmp_path):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    source = r"""\documentclass{article}
\usepackage[shortlabels]{enumitem}
\newcounter{custom}
\begin{document}
\section{Section}
\begin{enumerate}[(i)]
\item\label{immediate} Text \label{later}
\setcounter{custom}{6}\refstepcounter{custom}\label{changed}
\item[Custom]\label{explicit} Text \label{explicit-later}
\item Next \label{next}
\end{enumerate}
After \label{after}
\end{document}"""
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run(
        [latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
        cwd=tmp_path, check=True, capture_output=True, timeout=60,
    )
    aux = (tmp_path / "fixture.aux").read_text(encoding="utf-8")
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}", aux))
    expected.update(re.findall(r"\\newlabel\{([^{}]+)\}\{\{\{\{([^{}]*)\}\}", aux))
    assert expected == {"immediate": "(i)", "later": "(i)", "changed": "7",
                        "explicit": "7", "explicit-later": "7", "next": "(ii)",
                        "after": "1"}
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert {key: labels.names[core.lookup_label(key, document)] for key in expected} == expected


class EnumerationCurrentLabelAuxTests(unittest.TestCase):
    def test_enumeration_current_label_matches_fresh_aux(self):
        with tempfile.TemporaryDirectory() as directory:
            check_enumeration_current_label_matches_fresh_aux(Path(directory))

    def test_custom_enumeration_and_refstep_match_fresh_aux(self):
        with tempfile.TemporaryDirectory() as directory:
            check_custom_enumeration_and_refstep_match_fresh_aux(Path(directory))
