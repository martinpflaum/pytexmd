import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pytexmd.file_loader import load_tex_file
from pytexmd.core import process_file
from pytexmd.filter.assets import copy_graphics, render_pdf_tex
from pytexmd.filter.file_maker import string_to_tree


def test_missing_overlay_has_visible_placeholder_and_comments_are_ignored(tmp_path):
    source = "% \\import{figs}{ignored.pdf_tex}\n\\import{figs}{missing.pdf_tex}"
    with unittest.TestCase().assertWarnsRegex(UserWarning, "overlay file not found") as warnings:
        result = render_pdf_tex(source, tmp_path / "main.tex", tmp_path / "out", allow_pdf_tex_compile=True)
    assert "% \\import{figs}{ignored.pdf_tex}" in result
    assert r"\texttt{PDF+LaTeX overlay unavailable: missing.pdf_tex}" in result
    assert len(warnings.warnings) == 1


def test_input_overlay_is_not_expanded_by_loader(tmp_path):
    (tmp_path / "main.tex").write_text(r"\input{figure.pdf_tex}", encoding="utf-8")
    (tmp_path / "figure.pdf_tex").write_text("overlay", encoding="utf-8")
    assert load_tex_file(str(tmp_path / "main.tex")).content == r"\input{figure.pdf_tex}"


def test_top_level_subimport_overlay_reaches_asset_renderer(tmp_path):
    (tmp_path / "main.tex").write_text(r"\subimport{figs/}{figure.pdf_tex}", encoding="utf-8")
    source = load_tex_file(str(tmp_path / "main.tex")).content
    with unittest.TestCase().assertWarnsRegex(UserWarning, "overlay file not found"):
        result = render_pdf_tex(source, tmp_path / "main.tex", tmp_path, allow_pdf_tex_compile=True)
    assert result == r"\texttt{PDF+LaTeX overlay unavailable: figure.pdf_tex}"


def test_missing_tools_produces_visible_placeholder(tmp_path):
    (tmp_path / "figure.pdf_tex").write_text("overlay", encoding="utf-8")
    with patch("pytexmd.filter.assets.shutil.which", return_value=None):
        with unittest.TestCase().assertWarnsRegex(UserWarning, "pdflatex and pdftocairo"):
            result = render_pdf_tex(r"\input{figure.pdf_tex}", tmp_path / "main.tex", tmp_path, allow_pdf_tex_compile=True)
    assert "PDF+LaTeX overlay unavailable: figure.pdf_tex" in result


def test_nested_overlays_keep_origin_and_entry_root_fallback(tmp_path):
    chapters = tmp_path / "chapters"
    figures = chapters / "figs"
    figures.mkdir(parents=True)
    (tmp_path / "figs").mkdir()
    (figures / "local.pdf_tex").write_text("local", encoding="utf-8")
    (tmp_path / "figs/local.pdf_tex").write_text("wrong", encoding="utf-8")
    (tmp_path / "figs/root.pdf_tex").write_text("root", encoding="utf-8")
    (chapters / "empty.pdf_tex").write_text("empty", encoding="utf-8")
    (chapters / "chapter.tex").write_text(
        r"\import{figs}{local.pdf_tex} \import{figs}{root.pdf_tex} "
        r"\import{}{empty.pdf_tex} \input{empty.pdf_tex}", encoding="utf-8")
    (tmp_path / "main.tex").write_text(r"\input{chapters/chapter}", encoding="utf-8")
    result = load_tex_file(str(tmp_path / "main.tex")).content
    assert figures.resolve().as_posix() + "/}{local.pdf_tex}" in result
    assert (tmp_path / "figs").resolve().as_posix() + "/}{root.pdf_tex}" in result
    assert chapters.resolve().as_posix() + "/}{empty.pdf_tex}" in result
    assert (chapters / "empty.pdf_tex").resolve().as_posix() in result


def test_empty_import_and_failed_render_uses_labeled_companion(tmp_path):
    (tmp_path / "figure.pdf_tex").write_text("overlay", encoding="utf-8")
    (tmp_path / "figure.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    with patch("pytexmd.filter.assets.shutil.which", return_value=None):
        with unittest.TestCase().assertWarnsRegex(UserWarning, "pdflatex and pdftocairo"):
            result = render_pdf_tex(r"\import{}{figure.pdf_tex}", tmp_path / "main.tex", tmp_path / "out", allow_pdf_tex_compile=True)
    assert "companion image only" in result
    assert (tmp_path / "figure.svg").resolve().as_posix() in result
    result = copy_graphics(result, tmp_path / "main.tex", tmp_path / "out", {})
    output = string_to_tree(r"\begin{document}" + result + r"\end{document}").to_string()
    assert "PDF+LaTeX overlay unavailable" in output
    assert "{image} /_pytexmd_assets/figure.svg" in output
    assert (tmp_path / "out/_pytexmd_assets/figure.svg").is_file()


def test_process_file_surfaces_missing_overlay_in_generated_page(tmp_path):
    (tmp_path / "main.tex").write_text(
        r"\begin{document}\section{Example}\begin{figure}\import{}{missing.pdf_tex}"
        r"\caption{Caption}\end{figure}\end{document}", encoding="utf-8")
    with unittest.TestCase().assertWarnsRegex(UserWarning, "overlay file not found"):
        process_file(str(tmp_path / "main.tex"), str(tmp_path / "site"), allow_pdf_tex_compile=True)
    page = (tmp_path / "site/source/example.md").read_text(encoding="utf-8")
    assert "PDF+LaTeX overlay unavailable: missing.pdf_tex" in page
    assert "Caption" in page


@unittest.skipUnless(shutil.which("pdflatex") and shutil.which("pdftocairo"), "TeX tools unavailable")
def test_nested_overlays_with_identical_names_render_separately(tmp_path):
    for folder, label in (("one", "First"), ("two", "Second")):
        directory = tmp_path / folder
        directory.mkdir()
        (directory / "chapter.tex").write_text(
            r"\import{}{figure.pdf_tex}", encoding="utf-8")
        (directory / "figure.pdf_tex").write_text(
            r"\setlength{\unitlength}{100pt}\begin{picture}(1,0.5)"
            r"\put(0,0){\makebox(0,0)[lb]{" + label + r"}}\end{picture}", encoding="utf-8")
    (tmp_path / "main.tex").write_text(
        r"\begin{document}\section{Figures}\input{one/chapter}\input{two/chapter}\end{document}",
        encoding="utf-8")
    process_file(str(tmp_path / "main.tex"), str(tmp_path / "site"), allow_pdf_tex_compile=True)
    page = (tmp_path / "site/source/figures.md").read_text(encoding="utf-8")
    svgs = list((tmp_path / "site/source/_pytexmd_assets/pdf_tex").glob("*.svg"))
    assert len(svgs) == 2
    assert all(svg.name in page for svg in svgs)
    assert svgs[0].read_bytes() != svgs[1].read_bytes()


@unittest.skipUnless(shutil.which("pdflatex") and shutil.which("pdftocairo"), "TeX tools unavailable")
def test_renders_overlay_labels_and_width(tmp_path):
    figures = tmp_path / "figs"
    figures.mkdir()
    (figures / "background.tex").write_text(
        r"\documentclass{standalone}\begin{document}Background\end{document}", encoding="utf-8")
    subprocess.run([shutil.which("pdflatex"), "-interaction=nonstopmode", "-halt-on-error", "background.tex"],
                   cwd=figures, check=True, capture_output=True)
    (figures / "figure.pdf_tex").write_text(
        r"\setlength{\unitlength}{100pt}\begin{picture}(1,0.5)"
        r"\put(0,0){\includegraphics[width=\unitlength,page=1]{background.pdf}}"
        r"\put(0,0){\color{gray}\makebox(0,0)[lb]{Overlay label}}\end{picture}", encoding="utf-8")
    source = r"\def\svgwidth{\textwidth}" + "\n" + r"\import{figs/}{figure.pdf_tex}"
    result = render_pdf_tex(source, tmp_path / "main.tex", tmp_path / "out", allow_pdf_tex_compile=True)
    assert r"\includegraphics[width=\textwidth]" in result
    svg = list((tmp_path / "out/_pytexmd_assets/pdf_tex").glob("*.svg"))
    assert len(svg) == 1 and "<svg" in svg[0].read_text(encoding="utf-8")
    output = string_to_tree(r"\begin{document}" + result + r"\end{document}").to_string()
    assert ":width: 100%" in output


class PdfTexTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp_path = Path(directory.name)

    def test_missing_overlay_has_visible_placeholder_and_comments_are_ignored(self):
        test_missing_overlay_has_visible_placeholder_and_comments_are_ignored(self.tmp_path)

    def test_input_overlay_is_not_expanded_by_loader(self):
        test_input_overlay_is_not_expanded_by_loader(self.tmp_path)

    def test_missing_tools_produces_visible_placeholder(self):
        test_missing_tools_produces_visible_placeholder(self.tmp_path)

    def test_nested_overlays_keep_origin_and_entry_root_fallback(self):
        test_nested_overlays_keep_origin_and_entry_root_fallback(self.tmp_path)

    def test_empty_import_and_failed_render_uses_labeled_companion(self):
        test_empty_import_and_failed_render_uses_labeled_companion(self.tmp_path)

    def test_process_file_surfaces_missing_overlay_in_generated_page(self):
        test_process_file_surfaces_missing_overlay_in_generated_page(self.tmp_path)

    @unittest.skipUnless(shutil.which("pdflatex") and shutil.which("pdftocairo"), "TeX tools unavailable")
    def test_nested_overlays_with_identical_names_render_separately(self):
        test_nested_overlays_with_identical_names_render_separately(self.tmp_path)

    @unittest.skipUnless(shutil.which("pdflatex") and shutil.which("pdftocairo"), "TeX tools unavailable")
    def test_renders_overlay_labels_and_width(self):
        test_renders_overlay_labels_and_width(self.tmp_path)
