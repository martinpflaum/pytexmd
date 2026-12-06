import tempfile
import unittest
import ast
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from sphinx.cmd.build import build_main

from pytexmd.sphinx_doc import _ensure_mathjax_manual_tags, create_config_file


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


if __name__ == "__main__":
    unittest.main()
