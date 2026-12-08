import io
import tempfile
import unittest
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace

from pytexmd.filter import string_to_tree


class ListOptionsTests(unittest.TestCase):
    def test_preprocessor_preserves_list_label_definitions(self):
        from pytexmd.filter.preprocessor import do_commands

        for counter in ("enumi", "enumii", "enumiii", "enumiv"):
            with self.subTest(counter=counter):
                definition = rf"\def\label{counter}{{\alph{{{counter}}}.}}"
                self.assertEqual(do_commands(definition), definition)
        self.assertEqual(do_commands(r"\def\example{value}\example"), "value")

    def test_list_options_are_not_content(self):
        source = r"""\begin{document}
\begin{itemize} [leftmargin=*,label={[$\bullet$]}]
\item First.
\begin{enumerate}[leftmargin=*,label=(\alph*),start=2]
\item Nested.\end{enumerate}
\item[Custom] Second.\end{itemize}
\begin{enumerate}[leftmargin=*,label=(\Alph*),start=3]
\item Third.\end{enumerate}
\begin{itemize}\item [Item label] Fourth.\end{itemize}
\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertNotIn("leftmargin", output)
        self.assertIn("* First.", output)
        self.assertIn(r"(b\)", output)
        self.assertIn("Nested.", output)
        self.assertIn("Custom Second.", output)
        self.assertIn(r"(C\)" + "\n: Third.", output)
        self.assertIn("Item label Fourth.", output)

    def test_sphinx_does_not_render_list_options(self):
        source = r"""\begin{document}
\begin{itemize}[leftmargin=*]\item Bullet text.\end{itemize}
\begin{enumerate}[leftmargin=*,label=(\alph*)]\item Numbered text.\end{enumerate}
\end{document}"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "conf.py").write_text(
                "extensions=['myst_parser']\nmyst_enable_extensions=['deflist']\n", encoding="utf-8"
            )
            (root / "index.md").write_text(string_to_tree(source).to_string(), encoding="utf-8")
            warnings = io.StringIO()
            with docutils_namespace():
                app = Sphinx(str(root), str(root), str(root / "html"), str(root / "doctrees"),
                             "html", status=io.StringIO(), warning=warnings, freshenv=True)
                app.build(force_all=True)
            output = (root / "html/index.html").read_text(encoding="utf-8")
        self.assertEqual(warnings.getvalue(), "")
        self.assertNotIn("leftmargin", output)
        self.assertIn("Bullet text.", output)
        self.assertIn("Numbered text.", output)
        self.assertIn("(a)", output)

    def test_sphinx_preserves_replacement_like_enumeration_labels(self):
        source = r"""\begin{document}
\begin{enumerate}[label=(\alph*),start=3]
\item Third.
\item[(r)] Registered.
\item[(tm)] Trademark.
\end{enumerate}
\end{document}"""
        myst = string_to_tree(source).to_string()
        self.assertIn(r"(c\)", myst)
        self.assertIn(r"(r\)", myst)
        self.assertIn(r"(tm\)", myst)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "conf.py").write_text(
                "extensions=['myst_parser']\nmyst_enable_extensions=['deflist','replacements']\n",
                encoding="utf-8",
            )
            (root / "index.md").write_text(myst, encoding="utf-8")
            warnings = io.StringIO()
            with docutils_namespace():
                app = Sphinx(str(root), str(root), str(root / "html"), str(root / "doctrees"),
                             "html", status=io.StringIO(), warning=warnings, freshenv=True)
                app.build(force_all=True)
            output = (root / "html/index.html").read_text(encoding="utf-8")
        self.assertEqual(warnings.getvalue(), "")
        self.assertIn("<dt>(c)</dt>", output)
        self.assertIn("<dt>(r)</dt>", output)
        self.assertIn("<dt>(tm)</dt>", output)
        self.assertNotIn("©", output)
        self.assertNotIn("®", output)
        self.assertNotIn("™", output)
