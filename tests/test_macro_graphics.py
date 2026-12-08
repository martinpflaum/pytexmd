import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pytexmd.core import process_file
from pytexmd.filter.assets import copy_graphics
from pytexmd.filter.file_maker import string_to_tree


def test_macro_expanded_linked_image_resolves_and_copies(tmp_path):
    figures = tmp_path / "figs"
    figures.mkdir()
    (figures / "RRT.png").write_bytes(b"image")
    main = tmp_path / "main.tex"
    main.write_text(r"""\newcommand{\video}[2]{\marginnote{\href{#1}{\includegraphics[width=1.8cm]{figs/#2}}}}
\begin{document}\section{Video}\video{https://example.com/watch?v=42}{rrt}\end{document}""", encoding="utf-8")
    output = tmp_path / "site"
    process_file(str(main), str(output))
    page = (output / "source/video.md").read_text(encoding="utf-8")
    assert "/_pytexmd_assets/figs/RRT.png" in page
    assert ":target: https://example.com/watch?v=42" in page
    assert r"\marginnote" not in page
    assert (output / "source/_pytexmd_assets/figs/RRT.png").read_bytes() == b"image"


def test_slanted_text_and_margin_notes_keep_content():
    output = string_to_tree(r"\begin{document}A \textsl{slanted} word.\marginnote[short]{Note}[1cm]\end{document}").to_string()
    assert "<em>slanted</em>" in output
    assert "Note" in output
    assert r"\marginnote" not in output


def test_framed_content_is_preserved():
    output = string_to_tree(r"\begin{document}\begin{mdframed}[linecolor=blue]Think \textsl{carefully}.\end{mdframed}\end{document}").to_string()
    assert "{container} pytexmd-mdframed" in output
    assert "Think <em>carefully</em>." in output
    assert "mdframed[" not in output


def test_fancy_verbatim_is_a_multiline_code_block():
    source = (r"\begin{document}\begin{Verbatim}[commandchars=\\\{\}, codes={\catcode`$=3}]" "\n"
              "  for all $x \\in X$:\n    update(x)\n" r"\end{Verbatim}\end{document}")
    output = string_to_tree(source).to_string()
    assert "```\n  for all $x \\in X$:\n    update(x)\n```" in output


def test_citation_wrapped_reference_and_minipage():
    source = (r"\begin{document}\section{Title}\label{key}"
              r"\begin{minipage}{0.8\linewidth}\protect\citeasnoun{author} "
              r"\cref{{key}}\end{minipage}\end{document}")
    output = string_to_tree(source).to_string()
    assert "{cite:t}`author`" in output
    assert "{ref}`key_0`" in output
    assert r"\minipage" not in output


@unittest.skipUnless(shutil.which("pdflatex") and shutil.which("pdftocairo"), "TeX tools unavailable")
def test_pdf_graphics_become_browser_readable_svg_with_page_option(tmp_path):
    (tmp_path / "background.tex").write_text(
        r"\documentclass{article}\begin{document}First\newpage Second\end{document}", encoding="utf-8")
    subprocess.run([shutil.which("pdflatex"), "-interaction=nonstopmode", "-halt-on-error", "background.tex"],
                   cwd=tmp_path, check=True, capture_output=True)
    source = r"\includegraphics[width=2cm,page=2]{background.pdf}"
    result = copy_graphics(source, tmp_path / "main.tex", tmp_path / "out", {})
    assert "background.pdf-page2.svg" in result
    assert "page=2" not in result
    assert "<svg" in (tmp_path / "out/_pytexmd_assets/background.pdf-page2.svg").read_text(encoding="utf-8")


def test_missing_pdf_converter_warns_and_preserves_pdf(tmp_path):
    (tmp_path / "figure.pdf").write_bytes(b"pdf")
    with patch("pytexmd.filter.assets.shutil.which", return_value=None):
        with unittest.TestCase().assertWarnsRegex(UserWarning, "Could not convert PDF graphic"):
            result = copy_graphics(r"\includegraphics{figure.pdf}", tmp_path / "main.tex", tmp_path / "out", {})
    assert "figure.pdf}" in result


class MacroGraphicsTests(unittest.TestCase):
    test_slanted_text_and_margin_notes_keep_content = staticmethod(test_slanted_text_and_margin_notes_keep_content)
    test_framed_content_is_preserved = staticmethod(test_framed_content_is_preserved)
    test_fancy_verbatim_is_a_multiline_code_block = staticmethod(test_fancy_verbatim_is_a_multiline_code_block)
    test_citation_wrapped_reference_and_minipage = staticmethod(test_citation_wrapped_reference_and_minipage)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp_path = Path(directory.name)

    def test_macro_expanded_linked_image_resolves_and_copies(self):
        test_macro_expanded_linked_image_resolves_and_copies(self.tmp_path)

    @unittest.skipUnless(shutil.which("pdflatex") and shutil.which("pdftocairo"), "TeX tools unavailable")
    def test_pdf_graphics_become_browser_readable_svg_with_page_option(self):
        test_pdf_graphics_become_browser_readable_svg_with_page_option(self.tmp_path)

    def test_missing_pdf_converter_warns_and_preserves_pdf(self):
        test_missing_pdf_converter_warns_and_preserves_pdf(self.tmp_path)
