import warnings

import unittest

from pytexmd.filter import string_to_tree
from pytexmd.filter.extended import ConversionWarning


def convert(body):
    return string_to_tree(r"\begin{document}" + body + r"\end{document}")


def test_wrapfigure_preserves_content_and_reference(args):
    source = (r"Before \begin{wrapfigure}" + args
              + r"\includegraphics[width=3cm]{image.png}\caption{A \textbf{caption}}"
                r"\label{fig:wrapped}\end{wrapfigure} After \autoref{fig:wrapped}")
    with unittest.TestCase().assertWarnsRegex(ConversionWarning, "Text wrapping"):
        document = convert(source)
    output = document.to_string()
    for expected in ("Before", "After", "{container} pytexmd-figure", "{image} image.png",
                     "A **caption**", "[Figure](#fig:wrapped"):
        assert expected in output
    assert r"\begin{wrapfigure}" not in output
    assert r"\textwidth" not in output


def test_preview_is_transparent_and_nested_content_is_converted():
    source = (r"Before \begin{preview}Text \textbf{bold} "
              r"\begin{preview}\begin{tikzpicture}\draw (0,0)--(1,1);"
              r"\end{tikzpicture}\end{preview} end\end{preview} After")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        output = convert(source).to_string()
    assert not [w for w in caught if issubclass(w.category, ConversionWarning)]
    for expected in ("Before", "Text **bold**", "{tikz}", r"\draw (0,0)--(1,1);", "end", "After"):
        assert expected in output
    assert r"\begin{preview}" not in output
    assert r"\end{preview}" not in output


class WrapPreviewTests(unittest.TestCase):
    test_preview_is_transparent_and_nested_content_is_converted = staticmethod(test_preview_is_transparent_and_nested_content_is_converted)

    def test_wrapfigure_preserves_content_and_reference(self):
        for args in (r"{r}{3cm}", r"[12]{L}[1cm]{0.4\textwidth}"):
            with self.subTest(args=args):
                test_wrapfigure_preserves_content_and_reference(args)
