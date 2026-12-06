import unittest

from pytexmd.filter import string_to_tree
from pytexmd.filter.extended import ConversionWarning


def test_sideways_float_keeps_contents_caption_and_reference(kind, css):
    source = (r"\begin{document}Before \begin{" + kind + r"}[p]"
              r"\captionsetup{labelformat=empty,labelsep=none}"
              r"\includegraphics[width=3cm]{plot.png}\caption{A \textbf{caption}}"
              r"\label{fig:side}\end{" + kind + r"} After \autoref{fig:side}"
              r"\end{document}")
    with unittest.TestCase().assertWarns(ConversionWarning) as caught:
        output = string_to_tree(source).to_string()
    assert any("rotation is not reproduced" in str(w.message) for w in caught.warnings)
    assert any("Caption formatting" in str(w.message) for w in caught.warnings)
    for expected in ("Before", "After", "{container} pytexmd-" + css,
                     "{image} plot.png", "A **caption**", "(fig:side_0)=",
                     f"[{css.title()}](#fig:side_0)"):
        assert expected in output
    assert r"\captionsetup" not in output
    assert r"\begin{" + kind + "}" not in output


class SidewaysFloatTests(unittest.TestCase):
    def test_sideways_float_keeps_contents_caption_and_reference(self):
        for kind, css in (("sidewaysfigure", "figure"), ("sidewaysfigure*", "figure"),
                          ("sidewaystable", "table"), ("sidewaystable*", "table")):
            with self.subTest(kind=kind):
                test_sideways_float_keeps_contents_caption_and_reference(kind, css)
