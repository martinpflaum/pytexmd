import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from sphinx.cmd.build import build_main

from pytexmd.core import process_file
from pytexmd.filter import string_to_tree
from pytexmd.sphinx_doc import standalone_tikz_preamble


class StandaloneTikzTests(unittest.TestCase):
    def test_font_settings_are_allowlisted_and_standalone_only(self):
        source = ("% \\usepackage{evil}\n"
                  r"\documentclass[border=2mm,11pt]{standalone}"
                  r"\usepackage[scaled]{helvet}\usepackage[T1]{fontenc}"
                  r"\usepackage[eulergreek]{sansmath}\usepackage{evil}"
                  r"\renewcommand\familydefault{\sfdefault}\begin{document}")
        size, preamble = standalone_tikz_preamble(source)
        self.assertEqual(size, "11pt")
        for expected in (r"\usepackage[scaled]{helvet}", r"\usepackage[T1]{fontenc}",
                         r"\usepackage[eulergreek]{sansmath}", r"\renewcommand\familydefault{\sfdefault}"):
            self.assertIn(expected, preamble)
        self.assertNotIn("evil", preamble)
        self.assertEqual(standalone_tikz_preamble(source.replace("{standalone}", "{article}")), ("", ""))
        self.assertEqual(standalone_tikz_preamble(r"\documentclass{standalone}\begin{document}")[0], "10pt")
        self.assertEqual(standalone_tikz_preamble(r"\documentclass[12pt]{standalone}\begin{document}")[0], "12pt")
        self.assertNotIn("helvet", standalone_tikz_preamble(
            r"\documentclass{standalone}\usepackage[unknown]{helvet}\begin{document}")[1])

    def test_number_format_is_preserved_but_unrelated_pgfkeys_are_not(self):
        settings = r"\pgfkeys{/pgf/number format/fixed,/pgf/number format/.cd,1000 sep={}}"
        source = (settings + r"\pgfkeys{/some/other/key=value}"
                  r"\begin{document}\begin{tikzpicture}\draw (0,0)--(1,1);"
                  r"\end{tikzpicture}\end{document}")
        output = string_to_tree(source).to_string()
        self.assertIn(settings, output)
        self.assertNotIn("/some/other/key", output)

    @unittest.skipUnless(shutil.which("pdflatex") and shutil.which("pdftoppm") and not shutil.which("pdf2svg") and
                         (shutil.which("mgs") or shutil.which("gs") or shutil.which("gswin64c") or
                          (shutil.which("pnmtopng") and not shutil.which("pdf2svg"))),
                         "TeX and a raster TikZ converter are required")
    def test_end_to_end_size_and_cached_rebuild_match_direct_tex(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tex = root / "drawing.tex"
            output = root / "docs"
            images = []
            for size in ("10pt", "12pt"):
                tex.write_text(r"\documentclass[" + size + r"]{standalone}"
                               r"\usepackage{tikz}\begin{document}"
                               r"\begin{tikzpicture}\node[text width=3cm] {A long label to wrap};"
                               r"\draw (0,0)--(3,1);\end{tikzpicture}\end{document}", encoding="utf-8")
                subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", tex.name],
                               cwd=root, check=True, capture_output=True, timeout=60)
                subprocess.run(["pdftoppm", "-r", "400", "-png", "-singlefile", "drawing.pdf", "reference"],
                               cwd=root, check=True, capture_output=True, timeout=60)
                process_file(str(tex), str(output))
                self.assertEqual(build_main(["-q", "-E", "-b", "html", str(output / "source"),
                                             str(output / "html")]), 0)
                html = (output / "html" / "index.html").read_text(encoding="utf-8")
                image = re.search(r'src="(_images/tikz-[^"]+\.png)"', html)
                self.assertIsNotNone(image, html)
                images.append(image.group(1))
                generated = (output / "html" / image.group(1)).read_bytes()
                reference = (root / "reference.png").read_bytes()
                dimensions = lambda data: struct.unpack(">II", data[16:24])
                for actual, expected in zip(dimensions(generated), dimensions(reference)):
                    self.assertLessEqual(abs(actual - expected), 3)
            self.assertNotEqual(*images)


if __name__ == "__main__":
    unittest.main()
