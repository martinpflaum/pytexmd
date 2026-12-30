import tempfile
import unittest
import ast
import json
import os
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from sphinx.cmd.build import build_main

from pytexmd.sphinx_doc import _ensure_mathjax_manual_tags, create_config_file
from pytexmd.credits import FOOTER_CREDIT
from pytexmd.filter import string_to_tree


class _DivBalanceParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.open_divs = 0
        self.unmatched_closing_divs = 0

    def handle_starttag(self, tag, attrs):
        if tag == "div":
            self.open_divs += 1

    def handle_endtag(self, tag):
        if tag != "div":
            return
        if self.open_divs:
            self.open_divs -= 1
        else:
            self.unmatched_closing_divs += 1


class SphinxLayoutTests(unittest.TestCase):
    def test_color_reset_before_paragraph_builds_valid_html(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            create_config_file(str(root), "Colors", "Author", "1.0")
            source = root / "source"
            generated_css = (source / "_static/pytexmd.css").read_text(encoding="utf-8")
            template_css = (Path(__file__).parents[1] / "pytexmd/templates/pytexmd.css").read_text(encoding="utf-8")
            self.assertEqual(generated_css, template_css)
            (source / "references.bib").write_text("", encoding="utf-8")
            document = string_to_tree(
                "\\begin{document}\n\\chapter{Colors}\n"
                "\\textbf{to do:} \\color{red} Change signature. \\color{black}\n"
                "\\para Ordinary paragraph. \\textcolor{blue}{Blue text} "
                "\\colorbox{yellow}{\\textcolor{black}{Black text}}\n"
                "\\end{document}"
            )
            (source / "index.md").write_text(document.to_string(), encoding="utf-8")
            output = root / "build"
            self.assertEqual(build_main(["-b", "html", str(source), str(output)]), 0)
            for name in ("christmas-theme.css", "christmas-lantern.png", "christmas-snowdrifts.png"):
                self.assertTrue((output / "_static" / name).is_file())
            page = output / "index.html"
            html = page.read_text(encoding="utf-8")
            self.assertIn(FOOTER_CREDIT, html)
            self.assertIn("_static/pytexmd-theme.js", html)
            self.assertLess(html.index("_static/pytexmd-theme.js"), html.index('<div class="page">'))
            self.assertLess(html.index("pytexmdMountHeader"), html.index('class="sidebar-sticky"'))
            self.assertIn('<span style="color: red"> Change signature. </span></p>', html)
            self.assertIn('<p>Ordinary paragraph.', html)
            self.assertIn('<span style="color: blue">Blue text</span>', html)
            self.assertIn('<span style="color: black">Black text</span>', html)

            browser = os.environ.get("PYTEXMD_TEST_BROWSER")
            if browser:
                script = """<script>
const paragraph = document.querySelector('.pytexmd-admonition.paragraph p:not(.admonition-title)');
const red = [...document.querySelectorAll('span')].find(x => x.textContent.includes('Change signature.'));
const black = [...document.querySelectorAll('span')].find(x => x.style.color === 'black' && x.textContent === 'Black text');
const results = {};
for (const theme of ['light', 'dark']) {
  document.body.dataset.theme = theme;
  results[theme] = [getComputedStyle(paragraph).color, getComputedStyle(paragraph.parentElement).color,
                    getComputedStyle(red).color, getComputedStyle(black).color];
}
document.body.dataset.colorResults = JSON.stringify(results);
document.addEventListener("DOMContentLoaded", () => {
  const control = document.querySelector("select.pytexmd-theme-toggle");
  document.body.dataset.themeOptions = [...control.options].map(option => option.value).join(",");
  const geometry = [];
  const menuColors = [];
  for (const theme of ["light", "dark", "seasonal"]) {
    control.value = theme;
    control.dispatchEvent(new Event("change"));
    const rect = control.getBoundingClientRect();
    const style = getComputedStyle(control);
    geometry.push([rect.width, rect.height, style.backgroundImage !== "none"]);
    menuColors.push(getComputedStyle(document.querySelector(".nav-overlay-icon .icon")).color);
  }
  document.body.dataset.themeControlGeometry = JSON.stringify(geometry);
  document.body.dataset.menuColors = JSON.stringify(menuColors);
  control.value = "dark";
  control.dispatchEvent(new Event("change"));
  const dark = document.body.dataset.theme;
  control.value = "seasonal";
  control.dispatchEvent(new Event("change"));
  document.body.dataset.themeSwitch = [dark, document.body.dataset.theme,
    document.body.dataset.pytexmdSeason].join(",");
});
</script>"""
                html = html.replace(
                    "<body>",
                    '<body><script>localStorage.setItem("pytexmd-reading-theme", "dark");</script>',
                ).replace(
                    'src="_static/pytexmd-theme.js"></script>',
                    'src="_static/pytexmd-theme.js"></script>'
                    '<script>document.body.dataset.earlyTheme = document.body.dataset.theme;</script>',
                ).replace(
                    'window.pytexmdMountHeader?.();</script>',
                    'window.pytexmdMountHeader?.();</script>'
                    '<script>document.body.dataset.earlyHeader = String(!!document.querySelector('
                    '"body > .mobile-header select.pytexmd-theme-toggle"));</script>',
                )
                page.write_text(html.replace("</body>", script + "</body>"), encoding="utf-8")
                result = subprocess.run(
                    [browser, "--headless=new", "--disable-gpu", "--no-sandbox",
                     "--user-data-dir=" + str(root / "browser-profile"), "--dump-dom", page.as_uri()],
                    capture_output=True, text=True, timeout=60, check=True,
                )
                class ResultsParser(HTMLParser):
                    results = None
                    geometry = None
                    menu_colors = None

                    def handle_starttag(self, tag, attrs):
                        if tag == "body":
                            self.results = dict(attrs).get("data-color-results")
                            self.geometry = dict(attrs).get("data-theme-control-geometry")
                            self.menu_colors = dict(attrs).get("data-menu-colors")

                parser = ResultsParser()
                parser.feed(result.stdout)
                self.assertIn('data-early-theme="dark"', result.stdout)
                self.assertIn('data-early-header="true"', result.stdout)
                self.assertIn('data-theme-options="seasonal,light,dark"', result.stdout)
                self.assertRegex(result.stdout, r'data-theme-switch="dark,light,(winter|christmas|spring|summer|fall)"')
                geometry = json.loads(parser.geometry)
                self.assertEqual(geometry[0], geometry[1])
                self.assertEqual(geometry[0], geometry[2])
                self.assertTrue(geometry[0][2])
                self.assertEqual(json.loads(parser.menu_colors),
                                 ["rgb(41, 51, 62)", "rgb(231, 237, 243)", "rgb(255, 248, 235)"])
                colors = json.loads(parser.results)
                for theme in ("light", "dark"):
                    paragraph, parent, red, black = colors[theme]
                    self.assertEqual(paragraph, parent)
                    self.assertEqual(red, "rgb(255, 0, 0)")
                    self.assertEqual(black, "rgb(0, 0, 0)")
                self.assertNotEqual(colors["light"][0], colors["dark"][0])

    def test_raster_tikz_uses_resolution_as_pixel_density(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            create_config_file(str(root), "TikZ", "Author", "1.0")
            source = root / "source"
            (source / "references.bib").write_text("", encoding="utf-8")
            (source / "index.md").write_text(
                "# Page\n\n```{tikz}\n:xscale: 50\n\n\\draw (0,0)--(1,1);\n```\n",
                encoding="utf-8",
            )
            with (source / "conf.py").open("a", encoding="utf-8") as config:
                config.write("\ntikz_proc_suite = 'GhostScript'\n")
            with patch("sphinxcontrib.tikz.render_tikz", return_value="_images/tikz-test.png"), \
                 patch("shutil.which", return_value="executable"):
                self.assertEqual(build_main(["-b", "html", str(source), str(root / "build")]), 0)
            html = (root / "build" / "index.html").read_text(encoding="utf-8")
            self.assertIn('width="50%"', html)
            self.assertIn('srcset="_images/tikz-test.png 3.4722222222222223x"', html)

    def test_mathjax_loads_early_and_only_uses_lazy_rendering_when_safe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            create_config_file(str(root), "Math preview", "Author", "1.0")
            source = root / "source"
            (source / "references.bib").write_text("", encoding="utf-8")
            examples = "\n\n".join(f"Equation ${n} + x = y$." for n in range(45))
            (source / "index.md").write_text(
                "# Preview\n\nA short equation $x=y$.\n\n```{toctree}\nlong\nreferences\n```\n",
                encoding="utf-8",
            )
            (source / "long.md").write_text("# Many equations\n\n" + examples, encoding="utf-8")
            (source / "references.md").write_text(
                "# Native reference\n\n" + examples + "\n\nSee $\\eqref{native}$.\n\n"
                "$$\nx=1\\tag{1}\\label{native}\n$$\n",
                encoding="utf-8",
            )
            output = root / "build"
            self.assertEqual(build_main(["-b", "html", str(source), str(output)]), 0)
            for name in ("index", "long", "references"):
                page = (output / f"{name}.html").read_text(encoding="utf-8")
                self.assertLess(page.index("window.MathJax ="), page.index("<body>"))
                self.assertLess(page.index("tex-mml-chtml.js"), page.index("<body>"))
                self.assertEqual(page.count("tex-mml-chtml.js"), 1)
                self.assertEqual("ui/lazy" in page, name == "long")

    def test_config_uses_supplied_mathjax_macros(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            macros = {"R": [r"\mathbb{#1}", 1]}

            create_config_file(
                str(root),
                "Macro's Test",
                "O'Brien",
                "1.0",
                mathjax_macros=macros,
            )

            module = ast.parse(
                (root / "source" / "conf.py").read_text(encoding="utf-8")
            )
            assignment = next(
                node
                for node in module.body
                if isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == "mathjax3_config"
                    for target in node.targets
                )
            )
            self.assertEqual(
                ast.literal_eval(assignment.value)["tex"]["macros"], macros
            )
            config = ast.literal_eval(assignment.value)
            self.assertEqual(config["tex"]["tags"], "ams")
            self.assertIn("[tex]/mathtools", config["loader"]["load"])
            self.assertIn("mathtools", config["tex"]["packages"]["[+]"])

    def test_older_config_is_migrated_without_overriding_explicit_tag_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            config = source / "conf.py"
            config.write_text(
                'mathjax3_config = {"tex": {"macros": {"R": "mathbb"}}}\n',
                encoding="utf-8",
            )

            _ensure_mathjax_manual_tags(source)
            _ensure_mathjax_manual_tags(source)
            migrated = config.read_text(encoding="utf-8")

            self.assertEqual(migrated.count("PyTeXmd manual equation tags"), 1)
            self.assertIn('["tags"] = "ams"', migrated)

            config.write_text(
                'mathjax3_config = {"tex": {"tags": "none"}}\n',
                encoding="utf-8",
            )
            _ensure_mathjax_manual_tags(source)
            self.assertNotIn(
                "PyTeXmd manual equation tags",
                config.read_text(encoding="utf-8"),
            )

    def test_repeated_unnumbered_proofs_do_not_break_page_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            create_config_file(
                str(root),
                "Layout Test",
                "Author",
                "1.0",
            )
            source = root / "source"
            (source / "_static").mkdir(exist_ok=True)
            (source / "references.bib").write_text("", encoding="utf-8")
            (source / "index.md").write_text(
                """# Page

:::{admonition} Paragraph
:class: pytexmd-admonition paragraph

First block.
:::

:::{admonition} Proposition
:class: pytexmd-admonition proposition

Second block.
:::

:::{admonition} Theorem and Definition
:class: pytexmd-admonition theorem-and-definition

Custom block.
:::

::::{admonition} Paragraph
:class: pytexmd-admonition paragraph

Block containing display math.

:::{math}
x = 1 \\tag{NESTED}
:::
::::

:::{admonition} Theorem and Definition
:class: pytexmd-admonition theorem-and-definition

Second custom block.
:::

:::{admonition} Proof
:class: pytexmd-admonition proof

Proof content.
:::

```{tikz}
\\draw[->] (0,0) -- (1,1);
```

```{tikz}
\\thiscommanddoesnotexist
```

Content after a failed TikZ render.

```{tikz}
\\draw (0,0) circle (0.25);
```
""",
                encoding="utf-8",
            )
            output = root / "build"

            result = build_main(["-b", "html", str(source), str(output)])
            self.assertEqual(result, 0)

            html = (output / "index.html").read_text(encoding="utf-8")
            parser = _DivBalanceParser()
            parser.feed(html)

        self.assertEqual(parser.unmatched_closing_divs, 0)
        self.assertEqual(parser.open_divs, 0)
        self.assertIn("Theorem and Definition", html)
        self.assertNotIn("Theorem_And_Definition", html)
        self.assertIn("Block containing display math.", html)
        self.assertIn(r"\tag{NESTED}", html)
        self.assertIn("Second custom block.", html)
        self.assertIn("Content after a failed TikZ render.", html)
        self.assertIn("TikZ diagram source", html)
        self.assertIn("thiscommanddoesnotexist", html)
        if r"\draw[-&gt;]" not in html:
            self.assertRegex(html, r'<img [^>]*src="[^"]*tikz-[^"]+\.(?:png|svg)"')
            after = html.split("Content after a failed TikZ render.", 1)[1]
            self.assertRegex(after, r'<img [^>]*src="[^"]*tikz-[^"]+\.(?:png|svg)"')


if __name__ == "__main__":
    unittest.main()
