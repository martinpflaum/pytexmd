import tempfile
import unittest
import warnings
from pathlib import Path

from pytexmd.filter import string_to_tree
from pytexmd.filter.assets import copy_graphics
from pytexmd.filter.extended import protect_literals


class ArgumentRecoveryTests(unittest.TestCase):
    def test_graphicspath_comments_commas_and_malformed_declarations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "images").mkdir()
            (root / "images" / "a.png").write_bytes(b"image")
            source = ("% \\graphicspath broken\n"
                      "\\graphicspath{%\n {images/},%\n}\n"
                      "\\includegraphics{a}")
            result = copy_graphics(source, root / "main.tex", root / "out", {})
            self.assertIn("{/_pytexmd_assets/images/a.png}", result)
            self.assertIn("% \\graphicspath broken", result)

    def test_malformed_setup_does_not_prevent_later_valid_setup(self):
        source = (r"\newcommand{\broken}{unclosed "
                  r"\newcommand{\good}{OK}"
                  r"\begin{tikzpicture}\node{\good};\end{tikzpicture}")
        tokenized, literals = protect_literals(source)
        self.assertIn(r"\newcommand{\broken}{unclosed", tokenized)
        self.assertIn(r"\newcommand{\good}{OK}", next(iter(literals.values())))

    def test_description_unclosed_option_preserves_body(self):
        source = r"\begin{document}\begin{description}[unclosed body\end{description} after\end{document}"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            output = string_to_tree(source).to_string()
        self.assertIn("[unclosed body", output)
        self.assertIn("after", output)

    def test_minipage_three_options(self):
        source = r"\begin{document}\begin{minipage}[t][][b]{.4\linewidth}Inside\end{minipage} after\end{document}"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            output = string_to_tree(source).to_string()
        self.assertIn("Inside", output)
        self.assertIn("after", output)
        self.assertNotIn(".4", output)


if __name__ == "__main__":
    unittest.main()
