import re
import shutil
import subprocess

import tempfile
import unittest
from pathlib import Path

from pytexmd.filter import core, text
from pytexmd.filter.file_maker import string_to_tree


DECLARATIONS = [
    r"""\declaretheorem[name={Result, Main}, numberwithin=section]{result}
\declaretheorem[name=Lemma, numberlike=result]{lemma}
\declaretheorem[title=Corollary, sibling=lemma]{cor}
\declaretheorem[heading=Other, within=section]{other}
\declaretheorem[numbered=no]{remark}""",
    r"""\newtheorem{result}{Result}[section]
\declaretheorem{lemma}[name=Lemma, sharenumber=result]
\newtheorem{cor}[lemma]{Corollary}
\declaretheorem[parent=section]{other}
\declaretheorem[unnumbered]{remark}""",
]
def check_declaretheorem_matches_fresh_aux(tmp_path, declarations):
    latex = shutil.which("pdflatex")
    if not latex:
        raise unittest.SkipTest("pdflatex is not installed")
    source = r"""\documentclass{article}
\usepackage{amsthm}
\usepackage{thmtools}
""" + declarations + r"""
\begin{document}
\section{First}
\begin{result}\label{a}A\end{result}
\begin{lemma}\label{b}B\end{lemma}
\begin{cor}\label{c}C\end{cor}
\begin{other}\label{d}D\end{other}
\begin{remark}Unnumbered\end{remark}
\section{Second}
\begin{cor}\label{e}E\end{cor}
\begin{result}\label{f}F\end{result}
\begin{other}\label{g}G\end{other}
\end{document}"""
    (tmp_path / "fixture.tex").write_text(source, encoding="utf-8")
    subprocess.run([latex, "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=60)
    aux = (tmp_path / "fixture.aux").read_text(encoding="utf-8")
    expected = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}", aux))
    assert set(expected) == set("abcdefg")
    document = string_to_tree(source, latex_numbering=True)
    labels = core.labels_for(document)
    actual = {name: labels.names[core.lookup_label(name, document)] for name in expected}
    assert actual == expected
    assert next(s for s in text.get_theoremSearchers(source) if s.theorem_env_name == "remark").counter is None


def check_declaretheorem_multiple_names_and_options():
    searchers = text.get_theoremSearchers(
        r"\declaretheoremstyle[name=Ignored]{style}"
        r"\declaretheorem[name={Title, with comma}, numberwithin={section}]{one,two}"
        r"\declaretheorem[starred]{plain}"
    )
    assert [(s.theorem_env_name, s.display_name, s.counter, s.enum_parent_class) for s in searchers] == [
        ("one", "Title, with comma", "one", "section"),
        ("two", "Title, with comma", "two", "section"),
        ("plain", "Plain", None, None),
    ]


class DeclareTheoremAuxParityTests(unittest.TestCase):
    def test_declaretheorem_matches_fresh_aux(self):
        for index, declarations in enumerate(DECLARATIONS):
            with self.subTest(case=index), tempfile.TemporaryDirectory() as directory:
                check_declaretheorem_matches_fresh_aux(Path(directory), declarations)

    def test_declaretheorem_multiple_names_and_options(self):
        check_declaretheorem_multiple_names_and_options()
