import re
import shutil
import subprocess

import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import core
from pytexmd.filter.file_maker import string_to_tree


def check_current_label_and_float_scope_match_fresh_aux(tmp_path, document_class):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    source = r"""\documentclass{CLASS}
\newcounter{custom}
\newtheorem{theorem}{Theorem}
\begin{document}
HEADING{First}\label{heading}
Text.\label{prose}
\begin{figure}
\label{before-caption}
\caption{First}\label{figure}
\refstepcounter{custom}\label{float-custom}
\caption{Second}\label{figure-second}
\end{figure}
Text.\label{after-figure}
\setcounter{custom}{8}\stepcounter{custom}\label{after-step}
\refstepcounter{custom}\label{after-refstep}
\begin{theorem}\label{theorem}
\refstepcounter{custom}Text.\label{theorem-custom}
\end{theorem}
Text.\label{after-theorem}
\section*{Unnumbered}\label{starred}
\end{document}""".replace("CLASS", document_class).replace(
        "HEADING", r"\chapter" if document_class == "book" else r"\section"
    )
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run(
        [latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
        cwd=tmp_path, check=True, capture_output=True, timeout=60,
    )
    aux = (tmp_path / "fixture.aux").read_text(encoding="utf-8")
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}", aux))
    assert len(expected) == 13
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert {key: labels.names[core.lookup_label(key, document)] for key in expected} == expected
    assert core.ref_call("after-figure", owner=document) == f"[{expected['after-figure']}](#after-figure_0)"


def check_scoped_equations_and_subequations_restore_current_label(tmp_path):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    source = r"""\documentclass{article}
\usepackage{amsmath}
\newcounter{custom}
\begin{document}
\section{One}\label{section}
\setcounter{custom}{6}\refstepcounter{custom}
\begin{equation}x=1\label{equation}\end{equation}
Text.\label{after-equation}
\begin{subequations}\label{parent}
\refstepcounter{custom}\label{inside}
\begin{equation}x=2\label{child}\end{equation}
Text.\label{after-child}
\end{subequations}
Text.\label{after-parent}
\end{document}"""
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run(
        [latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
        cwd=tmp_path, check=True, capture_output=True, timeout=60,
    )
    aux = (tmp_path / "fixture.aux").read_text(encoding="utf-8")
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}", aux))
    assert len(expected) == 8
    assert expected["after-equation"] == "7"
    assert expected["after-child"] == "8"
    assert expected["after-parent"] == "7"
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    assert {key: labels.names[core.lookup_label(key, document)] for key in expected} == expected


class CurrentLabelAuxTests(unittest.TestCase):
    def test_current_label_and_float_scope_match_fresh_aux(self):
        for document_class in ("article", "book"):
            with self.subTest(document_class=document_class), tempfile.TemporaryDirectory() as directory:
                check_current_label_and_float_scope_match_fresh_aux(Path(directory), document_class)

    def test_scoped_equations_and_subequations_restore_current_label(self):
        with tempfile.TemporaryDirectory() as directory:
            check_scoped_equations_and_subequations_restore_current_label(Path(directory))
