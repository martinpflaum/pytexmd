import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pytexmd.filter.file_maker import string_to_tree
from pytexmd.external_refs import load_pdf_labels


@unittest.skipUnless(shutil.which("pdflatex"), "pdflatex is required for LaTeX parity")
class EquationLatexParityTests(unittest.TestCase):
    def test_single_article_html_matches_labels_from_actual_pdf_build(self):
        source = r"""\documentclass{article}
\usepackage{amsmath,amsthm}
\title{A Numbered Article}
\author{A. Author}
\newtheorem{lemma}{Lemma}[section]
\numberwithin{equation}{section}
\begin{document}
\maketitle
\begin{abstract}A short summary.\end{abstract}
\section{Main Result}\label{main}
\begin{lemma}\label{lem}An assertion.\end{lemma}
\begin{equation}x=1\label{eq}\end{equation}
\begin{figure}\caption{A figure}\label{fig}\end{figure}
\begin{table}\caption{A table}\label{tab}\end{table}
\begin{enumerate}\item\label{item}An item.\end{enumerate}
\appendix
\section{Supplement}\label{app}
See \ref{main}, \ref{lem}, \ref{eq}, \ref{fig}, \ref{tab}, \ref{item}, and \ref{app}.
\end{document}"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tex = root / "article.tex"
            tex.write_text(source, encoding="utf-8")
            subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", tex.name],
                cwd=root, capture_output=True, check=True, timeout=60,
            )
            self.assertTrue(tex.with_suffix(".pdf").is_file())
            expected = load_pdf_labels(tex.with_suffix(".aux"))
            self.assertEqual(set(expected), {"main", "lem", "eq", "fig", "tab", "item", "app"})
            site = root / "site"
            subprocess.run(
                [sys.executable, "-m", "pytexmd.cli", str(tex), str(site), "--article"],
                check=True, capture_output=True, timeout=60,
            )
            self.assertEqual(list((site / "source").glob("*.md")), [site / "source" / "index.md"])
            page = (site / "build" / "html" / "index.html").read_text(encoding="utf-8")
            self.assertIn("A Numbered Article", page)
            self.assertIn("A short summary.", page)
            for label, number in expected.items():
                self.assertIn(f'href="#{label}-0">{number}</a>', page)
            self.assertIn(r"\tag{" + expected["eq"] + "}", page)
            self.assertIn("Figure " + expected["fig"], page)
            self.assertIn("Table " + expected["tab"], page)

    def assert_latex_parity(self, body, keys, preamble=""):
        source = (r"\documentclass{article}" "\n" r"\usepackage{amsmath}" "\n"
                  + preamble + "\n" + r"\begin{document}" "\n" + body + "\n" + r"\end{document}")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.tex"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", path.name],
                cwd=directory, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            aux = path.with_suffix(".aux").read_text(encoding="utf-8")
        latex = {key: value.strip("{}") for key, value in
                 re.findall(r"\\newlabel\{([^{}]+)\}\{\{(.*?)\}\{", aux)}
        document = string_to_tree(source, latex_numbering=True)
        registry = document.label_registry
        actual = {key: registry.names[registry.targets[key][-1]] for key in keys}
        self.assertEqual(actual, {key: latex[key] for key in keys})
        return document

    def test_numbered_rows_tags_multline_and_empty_display(self):
        self.assert_latex_parity(r"""
\begin{equation}\label{first}a=1\end{equation}
\begin{align}a&=1\label{row1}\\ b&=2\notag\\
c&=3\tag{X}\label{manual}\\ d&=4\label{row2}\end{align}
\begin{multline}a+b\\=c\label{multi}\end{multline}
\begin{equation}\end{equation}
\begin{equation}x\label{after}\end{equation}
""", ["first", "row1", "manual", "row2", "multi", "after"])

    def test_starred_tags_do_not_advance_counter(self):
        self.assert_latex_parity(r"""
\begin{equation*}a\tag{A}\label{star}\end{equation*}
\begin{align*}a&=1\tag{B}\label{starrow}\\ b&=2\tag{C}\label{starrow2}\end{align*}
\begin{equation}x\label{after}\end{equation}
""", ["star", "starrow", "starrow2", "after"])

    def test_subequations(self):
        self.assert_latex_parity(r"""
\begin{subequations}\label{parent}
\begin{equation}a\label{child1}\end{equation}
\begin{align}b&=1\label{child2}\\c&=2\label{child3}\end{align}
\end{subequations}
\begin{equation}x\label{after}\end{equation}
""", ["parent", "child1", "child2", "child3", "after"])

    def test_subequations_section_tags_and_counter_restoration(self):
        document = self.assert_latex_parity(r"""
\section{First}
\begin{equation}x\label{before}\end{equation}
\begin{subequations}\label{parent}
\begin{align}a&=1\label{child1}\\ b&=2\notag\\
c&=3\tag{M}\label{manual}\\d&=4\label{child2}\end{align}
\setcounter{equation}{4}
\begin{equation}e\label{child5}\end{equation}
\end{subequations}
\begin{equation}x\label{after}\end{equation}
\section{Second}\begin{subequations}\label{parent2}\end{subequations}
\begin{equation}x\label{after2}\end{equation}
See \ref{parent}, \eqref{child2}, and \ref{after}.
""", ["before", "parent", "child1", "manual", "child2", "child5", "after", "parent2", "after2"],
            preamble=r"\numberwithin{equation}{section}")
        output = document.to_string()
        self.assertIn("[1.2](#parent_0)", output)
        self.assertIn("[(1.2b)](#child2_0)", output)
        self.assertIn("[1.3](#after_0)", output)
        self.assertIn(r"d&=4\tag{1.2b}", output)
        self.assertNotIn("subequations", output)

    def test_subequations_html_anchors_and_references(self):
        document = self.assert_latex_parity(r"""
\begin{subequations}\label{parent}
\begin{equation}x\label{child}\end{equation}
\end{subequations}
See \ref{parent} and \eqref{child}.
""", ["parent", "child"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "conf.py").write_text(
                "extensions=['myst_parser']\nmyst_enable_extensions=['colon_fence']\n", encoding="utf-8")
            (root / "index.md").write_text("# Example\n\n" + document.to_string(), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "sphinx", "-W", "-b", "html", str(root), str(root / "html")],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            html = (root / "html/index.html").read_text(encoding="utf-8")
        self.assertIn('id="parent-0"', html)
        self.assertIn('id="child-0"', html)
        self.assertIn('href="#parent-0"', html)
        self.assertIn('href="#child-0"', html)
        self.assertIn(r"\tag{1a}", html)

    def test_subequations_preserves_custom_equation_format(self):
        self.assert_latex_parity(r"""
\begin{equation}x\label{before}\end{equation}
\begin{subequations}\label{parent}
\begin{equation}x\label{child}\end{equation}
\end{subequations}
\begin{equation}x\label{after}\end{equation}
""", ["before", "parent", "child", "after"],
            preamble=r"\renewcommand{\theequation}{E-\arabic{equation}}")

    def test_subequations_local_format_and_parent_counter(self):
        self.assert_latex_parity(r"""
\begin{subequations}\label{parent}
\renewcommand{\theequation}{\theparentequation-\arabic{equation}}
\begin{equation}x\label{child}\end{equation}
\setcounter{parentequation}{7}
\end{subequations}
\begin{equation}x\label{after}\end{equation}
""", ["parent", "child", "after"])
