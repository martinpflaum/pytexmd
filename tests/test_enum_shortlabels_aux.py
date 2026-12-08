import re
import shutil
import subprocess

import tempfile
import unittest
from pathlib import Path

from pytexmd.filter.file_maker import string_to_tree


def check_shortlabels_match_latex_aux(tmp_path):
    latex = shutil.which('pdflatex')
    if not latex:
        raise unittest.SkipTest('pdflatex is not installed')
    source = r'''\documentclass{article}
\usepackage[shortlabels]{enumitem}
\usepackage{hyperref}
\begin{document}
\begin{enumerate}[(i)]
\item\label{first} First
\item\label{second} Second
\end{enumerate}
\begin{enumerate}[(A)]
\item\label{upper} Upper
\end{enumerate}
\end{document}'''
    (tmp_path / 'fixture.tex').write_text(source, encoding='utf-8')
    subprocess.run([latex, '-interaction=nonstopmode', '-halt-on-error', 'fixture.tex'],
                   cwd=tmp_path, check=True, capture_output=True, timeout=60)
    aux = (tmp_path / 'fixture.aux').read_text(encoding='utf-8')
    expected = dict(re.findall(r'\\newlabel\{([^{}]+)\}\{\{\{\{([^{}]+)\}\}', aux))
    assert expected == {'first': '(i)', 'second': '(ii)', 'upper': '(A)'}
    registry = string_to_tree(source, latex_numbering=True).label_registry
    assert {key: registry.names[registry.targets[key][-1]] for key in expected} == expected


class EnumShortlabelsAuxTests(unittest.TestCase):
    def test_shortlabels_match_latex_aux(self):
        with tempfile.TemporaryDirectory() as directory:
            check_shortlabels_match_latex_aux(Path(directory))
