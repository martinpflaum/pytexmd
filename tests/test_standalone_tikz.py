import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sphinx.cmd.build import build_main

from pytexmd.core import process_file
from pytexmd.filter import string_to_tree
from pytexmd.filter.assets import copy_tikz_graphics
from pytexmd.filter.extended import _picture_wrapper
from pytexmd.sphinx_doc import create_config_file, standalone_tikz_preamble


class StandaloneTikzTests(unittest.TestCase):
    def test_picture_bounds_only_expand_proven_overflow(self):
        plain = _picture_wrapper(r"(150,50)(-60,40)\put(20,50){x}")
        self.assertNotIn(r"\path", plain)
        picture = _picture_wrapper(r"(150,50)(-60,40)\put(133,40){label}")
        self.assertIn(r"(-15\unitlength,-5\unitlength) rectangle (343\unitlength,55\unitlength)", picture)
        repeated = _picture_wrapper(r"(10,10)\multiput(1,2)(-3,0){3}{x}")
        self.assertIn(r"(-15\unitlength,-1\unitlength) rectangle (11\unitlength,11\unitlength)", repeated)
        curve = _picture_wrapper(r"(10,10)\qbezier[50](0,0)(5,30)(10,0)")
        self.assertIn(r"(-1\unitlength,-1\unitlength) rectangle (11\unitlength,25\unitlength)", curve)
        self.assertNotIn(r"\path", _picture_wrapper(r"(10,10)\qbezier(0,0)(5,15)(10,0)"))
        self.assertNotIn(r"\path", _picture_wrapper(r"(\width,10)\put(100,0){x}"))
        self.assertNotIn(r"\path", _picture_wrapper(r"(10,10)\put(\x,0){x}"))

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

    def test_color_definitions_are_preserved(self):
        colors = (r"\definecolor{grid color}{HTML}{BBADA0}"
                  r"\definecolor{pixel 0}{HTML}{CCC0B3}")
        source = (r"\documentclass[tikz]{standalone}\usepackage{tikz}" + colors
                  + r"\begin{document}\begin{tikzpicture}"
                    r"\node[fill=pixel 0] {0};\end{tikzpicture}\end{document}")
        _, preamble = standalone_tikz_preamble(source)
        self.assertIn(r"\definecolor{grid color}{HTML}{BBADA0}", preamble)
        self.assertIn(r"\definecolor{pixel 0}{HTML}{CCC0B3}", preamble)
        self.assertEqual(standalone_tikz_preamble(source.replace("{standalone}", "{article}")), ("", ""))

    def test_tikz_3dplot_is_transferred_from_a_package_list(self):
        source = (r"\documentclass{standalone}\usepackage{tikz, pgfplots, tikz-3dplot}"
                  r"\usepackage{tkz-euclide}\begin{document}")
        _, preamble = standalone_tikz_preamble(source)
        self.assertIn(r"\usepackage{tikz-3dplot}", preamble)
        self.assertNotIn("tkz-euclide", preamble)
        self.assertNotIn(r"\usepackage{tikz}", preamble)
        self.assertNotIn(r"\usepackage{pgfplots}", preamble)

    def test_drawing_pdf_is_available_in_isolated_tikz_compile(self):
        source = (r"\documentclass{standalone}\begin{document}"
                  r"\begin{tikzpicture}\pgfdeclareimage{img}{jay.pdf}"
                  r"\node {\pgfuseimage{img}};\end{tikzpicture}"
                  r"\begin{tikzpicture}\node {\includegraphics{jay.pdf}};\end{tikzpicture}"
                  r"\end{document}")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            drawing = root / "drawing.tex"
            drawing.write_text(source, encoding="utf-8")
            (root / "jay.pdf").write_bytes(b"%PDF-test-image")
            output = root / "docs"
            files = copy_tikz_graphics(source, str(drawing), output / "source", {})
            self.assertEqual(files, ["_pytexmd_assets/tikz/jay.pdf"])
            self.assertEqual((output / "source" / files[0]).read_bytes(), b"%PDF-test-image")
            create_config_file(str(output), "Test", "Author", "1", tikz_additional_files=files)
            sphinx_source = output / "source"
            (sphinx_source / "references.bib").write_text("", encoding="utf-8")
            (sphinx_source / "index.md").write_text(
                "# Test\n\n" + string_to_tree(source).to_string(), encoding="utf-8")
            isolated_contents = []

            def render(translator, node, *args, **kwargs):
                isolated = Path(translator.builder._tikz_tempdir)
                isolated_contents.append((isolated / "jay.pdf").read_bytes())
                return "_images/tikz-test.png"

            with patch("sphinxcontrib.tikz.render_tikz", side_effect=render), \
                 patch("shutil.which", return_value="executable"):
                self.assertEqual(build_main(["-q", "-b", "html", str(sphinx_source),
                                             str(output / "build")]), 0)
            self.assertEqual(isolated_contents, [b"%PDF-test-image"] * 2)

    def test_xy_package_project_defs_and_twocell_setup_reach_renderer(self):
        source = (r"\def\Spec{\mathop{\mathrm{Spec}}}"
                  r"\xyoption{2cell}\UseAllTwocells"
                  r"\begin{document}$\xymatrix{\Spec(A)\rrtwocell^f_g{\alpha}&B}$"
                  r"\end{document}")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "docs"
            create_config_file(str(output), "Test", "Author", "1")
            sphinx_source = output / "source"
            (sphinx_source / "references.bib").write_text("", encoding="utf-8")
            (sphinx_source / "index.md").write_text(
                "# Test\n\n" + string_to_tree(source).to_string(), encoding="utf-8")
            rendered = []

            def render(translator, node, *args, **kwargs):
                rendered.append((node["tikz"], translator.builder.config.tikz_latex_preamble))
                return "_images/tikz-test.png"

            with patch("sphinxcontrib.tikz.render_tikz", side_effect=render), \
                 patch("shutil.which", return_value="executable"):
                self.assertEqual(build_main(["-q", "-b", "html", str(sphinx_source),
                                             str(output / "build")]), 0)
            self.assertEqual(len(rendered), 1)
            drawing, preamble = rendered[0]
            self.assertIn(r"\usepackage[all]{xy}", preamble)
            for setup in (r"\def\Spec{\mathop{\mathrm{Spec}}}",
                          r"\xyoption{2cell}", r"\UseAllTwocells"):
                self.assertIn(setup, drawing)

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
