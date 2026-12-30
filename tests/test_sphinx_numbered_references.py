import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pytexmd.filter.file_maker import split_document_to_files, string_to_tree


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "a" and "href" in attrs:
            self.current = [attrs["href"], ""]

    def handle_data(self, data):
        if self.current is not None:
            self.current[1] += data

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.links.append(tuple(self.current))
            self.current = None


@unittest.skipUnless(shutil.which("pdflatex"), "pdflatex is required for LaTeX parity")
class SphinxNumberedReferencesTests(unittest.TestCase):
    def test_split_pages_against_fresh_aux(self):
        source = r"""\documentclass{article}
\usepackage{amsmath}
\newtheorem{theorem}{Theorem}[section]
\numberwithin{equation}{section}
\begin{document}
\section{First}
\begin{equation}a=1\label{earlier}\end{equation}
Forward: \ref{parent}, \eqref{child}, \ref{row}, \ref{theorem}, \ref{figure}, \ref{mainalias}, \ref{otheralias}.
\section{Second}\label{mainalias}\label{mainalias}\label{otheralias}
\begin{subequations}\label{parent}
\begin{equation}x=1\label{child}\end{equation}
\begin{align}y&=2\label{row}\\z&=3\notag\end{align}
\end{subequations}
\begin{theorem}\label{theorem}Statement.\end{theorem}
\begin{figure}\caption{A figure}\label{figure}\end{figure}
Back: \ref{parent}, \eqref{child}, \ref{row}, \ref{theorem}, \ref{figure}, \ref{mainalias}, \ref{otheralias}, \eqref{earlier}.
\end{document}"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "fixture.tex").write_text(source, encoding="utf-8")
            result = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "fixture.tex"],
                cwd=root, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            aux = (root / "fixture.aux").read_text(encoding="utf-8")
            numbers = dict(re.findall(r"\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}\{", aux))
            keys = ("parent", "child", "row", "theorem", "figure", "mainalias", "otheralias", "earlier")
            self.assertTrue(all(key in numbers for key in keys), numbers)

            sphinx = root / "source"
            sphinx.mkdir()
            (sphinx / "conf.py").write_text(
                "extensions = ['myst_parser']\nmyst_enable_extensions = ['colon_fence']\n",
                encoding="utf-8",
            )
            document = string_to_tree(source, latex_numbering=True)
            split_document_to_files(document, str(sphinx), depth=2, include_bibliography=False)
            self.assertIn("(otheralias_0)=\n# 2 Second", (sphinx / "second.md").read_text(encoding="utf-8"))
            output = root / "html"
            result = subprocess.run(
                [sys.executable, "-m", "sphinx", "-W", "-b", "html", str(sphinx), str(output)],
                capture_output=True, text=True, timeout=90,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            pages = {}
            for path in output.glob("*.html"):
                parser = Links()
                parser.feed(path.read_text(encoding="utf-8"))
                pages[path.name] = parser
            for name in ("first.html", "second.html"):
                for key in keys if name == "second.html" else keys[:-1]:
                    expected = f"({numbers[key]})" if key in ("child", "earlier") else numbers[key]
                    matches = [(href, text) for href, text in pages[name].links
                               if text == expected and key in href]
                    self.assertEqual(len(matches), 1, (name, key, expected, matches))
                    url = urlsplit(matches[0][0])
                    target = Path(name).parent / unquote(url.path or name)
                    self.assertIn(target.as_posix(), pages, (name, key, url))
                    self.assertEqual(target.as_posix(), "first.html" if key == "earlier" else "second.html")
                    self.assertIn(unquote(url.fragment), pages[target.as_posix()].ids,
                                  (name, key, url))


if __name__ == "__main__":
    unittest.main()
