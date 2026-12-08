import unittest
import warnings
import tempfile
from pathlib import Path

from pytexmd import process_file
from pytexmd.sphinx_doc import make_html
from pytexmd.filter.file_maker import string_to_tree
from pytexmd.filter.extended import ConversionWarning


class ThreePartTableTests(unittest.TestCase):
    def convert(self, body):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConversionWarning)
            output = string_to_tree(r"\begin{document}" + body + r"\end{document}").to_string()
        return output, [str(w.message) for w in caught if issubclass(w.category, ConversionWarning)]

    def test_table_markers_and_formatted_note_are_preserved(self):
        output, diagnostics = self.convert(r"""
\begin{threeparttable}[b]
\caption{Distributions}
\begin{tabular}{ll}
Exponential\tnote{$\ast$} & 1 \\
Gamma\tnote{$\ast$} & 2
\end{tabular}
\begin{tablenotes}
\item[$\ast$] Use the \emph{rate} parameter $\beta$.
\end{tablenotes}
\end{threeparttable}""")
        self.assertEqual(output.count(r"<sup>$\ast$</sup>"), 3)
        self.assertIn("Use the *rate* parameter", output)
        self.assertIn("Distributions", output)
        self.assertLess(output.index("Exponential"), output.index("Use the"))
        self.assertNotIn(r"\begin{threeparttable}", output)
        self.assertNotIn(r"\item", output)
        self.assertEqual(diagnostics, [])

    def test_nested_lists_and_multiple_notes(self):
        output, diagnostics = self.convert(r"""
\begin{threeparttable}\begin{tabular}{l}A\tnote{a}\end{tabular}
\begin{tablenotes}[flushleft]
\item[a] First \textbf{note}.
\begin{itemize}\item Nested one\item Nested two\end{itemize}
\item[{b[1]}] Second note.
\item Unlabelled note.
\end{tablenotes}\end{threeparttable}""")
        self.assertEqual(output.count("<sup>a</sup>"), 2)
        for expected in ("First **note**", "Nested one", "Nested two", "<sup>b[1]</sup>",
                         "Second note", "Unlabelled note"):
            self.assertIn(expected, output)
        self.assertEqual(len(diagnostics), 1)
        self.assertIn("layout options", diagnostics[0])

    def test_marker_command_does_not_match_longer_name_or_math(self):
        output, _ = self.convert(r"\tnote{a} \tnoteworthy $\tnote{x}$")
        self.assertIn("<sup>a</sup>", output)
        self.assertIn(r"\tnoteworthy", output)
        self.assertIn(r"$\tnote{x}$", output)

    def test_sphinx_renders_math_markers_and_note(self):
        source = (r"\begin{document}\section{Notes}\begin{threeparttable}"
                  r"\begin{tabular}{ll}Value\tnote{$\ast$} & 1\end{tabular}"
                  r"\begin{tablenotes}\item[$\ast$] A \emph{note}."
                  r"\end{tablenotes}\end{threeparttable}\end{document}")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / "main.tex"
            entry.write_text(source, encoding="utf-8")
            output = root / "site"
            process_file(str(entry), str(output))
            built = make_html(str(output), raise_on_error=True)
            html = (built / "notes.html").read_text(encoding="utf-8")
        self.assertEqual(html.count(r'<sup><span class="math notranslate nohighlight">\(\ast\)</span></sup>'), 2)
        self.assertIn("A <em>note</em>", html)


if __name__ == "__main__":
    unittest.main()
