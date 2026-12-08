import tempfile
from pathlib import Path

import unittest

from pytexmd.external_refs import load_external_labels
from pytexmd.core import process_file
from pytexmd.filter.file_maker import string_to_tree


def test_aux_numbers_urls_and_local_precedence():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "other.aux").write_text(
            "\\newlabel{sec}{{2.3}{4}{Title}{section.2.3}{}}\n"
            "\\newlabel{eq}{{7}{4}{}{equation.7}{}}\n"
            "\\newlabel{old}{{9}{5}}\n"
            "\\newlabel{unsafe}{{\\evil}{5}{}{x}{}}\n", encoding="utf-8")
        source = (r"\externaldocument[x-]{other}[https://example.org/book.pdf]"
                  r"\begin{document}\section{Local}\label{x-sec}"
                  r"\ref{x-sec}; \ref{x-old}; \ref{x-eq}; \eqref{x-eq}; "
                  r"\hyperref[x-eq]{Equation}; \ref{x-unsafe}\end{document}")
        labels = load_external_labels(source, root / "main.tex")
        output = string_to_tree(source, latex_numbering=True, external_labels=labels).to_string()
        assert "[1](#x-sec_0)" in output
        assert "; 9;" in output
        assert "[7](<https://example.org/book.pdf#equation.7>)" in output
        assert "[(7)](<https://example.org/book.pdf#equation.7>)" in output
        assert "[Equation](<https://example.org/book.pdf#equation.7>)" in output
        assert "[unresolved: x-unsafe]" in output


def test_mapping_duplicates_comments_and_unsafe_urls():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        mapping = root / "tags"
        mapping.write_text("# comment\nABC,x-label\nDEF,duplicate\nGHI,duplicate\n", encoding="utf-8")
        labels = load_external_labels("", root / "main.tex", mapping, "https://example.org/tag/{id}")
        assert labels == {"x-label": ("Tag ABC", "https://example.org/tag/ABC")}
        assert not load_external_labels("", root / "main.tex", mapping, "javascript:{id}")
        with unittest.TestCase().assertRaises(ValueError):
            load_external_labels("", root / "main.tex", mapping, "https://example.org/")


def test_duplicate_aux_labels_do_not_guess():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name in ("a", "b"):
            (root / (name + ".aux")).write_text(r"\newlabel{same}{{1}{1}}", encoding="utf-8")
        source = r"% \externaldocument{missing}" + "\n" + r"\externaldocument{a}\externaldocument{b}"
        assert load_external_labels(source, root / "main.tex") == {}


def test_process_file_loads_external_aux_and_writes_link():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "other.aux").write_text(r"\newlabel{thing}{{3.2}{1}{}{section.3.2}{}}", encoding="utf-8")
        (root / "main.tex").write_text(
            r"\externaldocument[x-]{other}[https://example.org/book]"
            r"\begin{document}\section{First}See \ref{x-thing}.\end{document}", encoding="utf-8")
        process_file(str(root / "main.tex"), str(root / "site"))
        output = (root / "site/source/first.md").read_text(encoding="utf-8")
        assert "[3.2](<https://example.org/book#section.3.2>)" in output


class ExternalRefsTests(unittest.TestCase):
    test_aux_numbers_urls_and_local_precedence = staticmethod(test_aux_numbers_urls_and_local_precedence)
    test_mapping_duplicates_comments_and_unsafe_urls = staticmethod(test_mapping_duplicates_comments_and_unsafe_urls)
    test_duplicate_aux_labels_do_not_guess = staticmethod(test_duplicate_aux_labels_do_not_guess)
    test_process_file_loads_external_aux_and_writes_link = staticmethod(test_process_file_loads_external_aux_and_writes_link)
