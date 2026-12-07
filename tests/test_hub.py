import contextlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pytexmd.hub import discover_projects, generate_hub
from pytexmd.hub_cli import main as hub_main


PAGE = """<!doctype html>
<html><head><title>Book</title></head><body>
<header class="mobile-header">
  <div class="theme-toggle-container theme-toggle-header">
    <button class="theme-toggle" aria-label="Toggle theme"><svg><use href="#svg-sun"></use></svg></button>
  </div>
  <label class="toc-overlay-icon toc-header-icon no-toc" for="__toc">Contents</label>
</header>
<div class="announcement"><aside class="announcement-content"><a href="old">Old</a></aside></div>
<div class="page"><article>Book content</article></div>
</body></html>
"""


def make_project(parent, name, title, author="An Author"):
    root = parent / name
    source = root / "source"
    html = root / "build" / "html"
    source.mkdir(parents=True)
    (html / "guide").mkdir(parents=True)
    (html / "_static").mkdir()
    (source / "conf.py").write_text(
        f"project = {title!r}\nauthor = {author!r}\n"
        "from pathlib import Path\n"
        "Path('conf-must-not-execute').touch()\n",
        encoding="utf-8",
    )
    (html / "index.html").write_text(PAGE, encoding="utf-8")
    (html / "guide" / "page.html").write_text(PAGE, encoding="utf-8")
    (html / "_static" / "theme.css").write_text("article { color: black; }", encoding="utf-8")
    return root


class HubTests(unittest.TestCase):
    def test_generates_self_contained_site_without_executing_conf(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            projects = root / "projects"
            make_project(projects, "AlphaProject", "Alpha & <Geometry>")
            (root / "alpha.pdf").write_bytes(b"%PDF-1.4 test")
            output = root / "website"
            config = {
                "title": "Test Library",
                "tagline": "Carefully explained mathematics.",
                "source_url": "https://example.test/source",
                "source_label": "GitLab sources",
                "projects": {
                    "AlphaProject": {
                        "subject": "Geometry",
                        "description": "A <safe> description.",
                        "pdf": "../alpha.pdf",
                    }
                },
            }
            index = generate_hub([projects], output, config=config, config_dir=root / "projects")

            landing = index.read_text(encoding="utf-8")
            self.assertIn("Test Library", landing)
            self.assertIn("Alpha &amp; &lt;Geometry&gt;", landing)
            self.assertIn("A &lt;safe&gt; description.", landing)
            self.assertNotIn("Alpha & <Geometry>", landing)
            self.assertIn('href="books/alphaproject/index.html"', landing)
            self.assertIn('href="pdfs/alphaproject.pdf"', landing)
            self.assertIn('data-theme-toggle', landing)
            header = landing.split('</header>', 1)[0]
            self.assertNotIn('>Books</a>', header)
            self.assertIn('<a class="wordmark" href="index.html">Test Library</a>', header)
            self.assertIn('href="https://example.test/source"', header)
            self.assertIn('href="#books">Browse the collection</a>', landing)
            self.assertTrue((output / "_static" / "hub.js").is_file())
            self.assertFalse((root / "conf-must-not-execute").exists())
            self.assertFalse((projects / "conf-must-not-execute").exists())

            book = output / "books" / "alphaproject"
            page = (book / "index.html").read_text(encoding="utf-8")
            self.assertEqual(page.count('class="pytexmd-hub-nav"'), 1)
            self.assertNotIn('class="mobile-header"', page)
            self.assertIn('class="pytexmd-hub-menu"', page)
            self.assertNotIn('class="pytexmd-hub-toc"', page)
            self.assertEqual(page.count('class="pytexmd-hub-theme-toggle"'), 1)
            self.assertNotIn('class="theme-toggle"', page)
            self.assertNotIn('class="pytexmd-hub-index"', page)
            self.assertIn('<a class="pytexmd-hub-home" href="../../index.html">Test Library</a>', page)
            self.assertIn('GitLab sources', page)
            self.assertNotIn('class="announcement"', page)
            self.assertIn('href="../../index.html"', page)
            self.assertIn('href="../../_static/hub-book.css"', page)
            self.assertIn('src="../../_static/hub-book.js"', page)
            self.assertTrue((output / "_static" / "hub-book.js").is_file())
            nested = (book / "guide" / "page.html").read_text(encoding="utf-8")
            self.assertIn('href="../../../index.html"', nested)
            self.assertIn('href="../../../_static/hub-book.css"', nested)
            self.assertIn('src="../../../_static/hub-book.js"', nested)
            self.assertTrue((book / "_static" / "theme.css").is_file())
            original = (projects / "AlphaProject" / "build" / "html" / "index.html").read_text(encoding="utf-8")
            self.assertIn('class="announcement"', original)
            self.assertNotIn('class="pytexmd-hub-nav"', original)

    def test_discovers_multiple_projects_and_built_html_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = make_project(root, "First", "First Book")
            second = make_project(root, "Second", "Second Book")
            projects = discover_projects([root])
            self.assertEqual([project.title for project in projects], ["First Book", "Second Book"])
            direct = discover_projects([first / "build" / "html"])
            self.assertEqual(direct[0].title, "First Book")
            self.assertEqual(direct[0].root, first)
            self.assertNotEqual(direct[0].html_dir, second / "build" / "html")

    def test_rebuild_removes_projects_no_longer_imported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = make_project(root, "First", "First Book")
            make_project(root, "Second", "Second Book")
            output = root / "website"
            generate_hub([root], output)
            self.assertTrue((output / "books" / "second").exists())
            generate_hub([first], output)
            self.assertTrue((output / "books" / "first").exists())
            self.assertFalse((output / "books" / "second").exists())

    def test_refuses_to_overwrite_unmanaged_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_project(root, "First", "First Book")
            output = root / "website"
            output.mkdir()
            (output / "keep.txt").write_text("keep", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not empty"):
                generate_hub([root], output)
            self.assertEqual((output / "keep.txt").read_text(encoding="utf-8"), "keep")

    def test_missing_pdf_warns_but_builds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_project(root, "First", "First Book")
            warnings = io.StringIO()
            with contextlib.redirect_stderr(warnings):
                output = generate_hub(
                    [root], root / "website",
                    config={"projects": {"First": {"pdf": "missing.pdf"}}},
                    config_dir=root,
                )
            self.assertIn("PDF not found", warnings.getvalue())
            self.assertTrue(output.is_file())
            self.assertNotIn("PDF</a>", output.read_text(encoding="utf-8"))

    def test_dark_mode_diagrams_have_light_backing(self):
        templates = Path(__file__).parents[1] / "pytexmd" / "templates"
        css = (templates / "hub-book.css").read_text(encoding="utf-8")
        self.assertIn('body[data-theme="dark"] .content img[alt="Figure made with TikZ"]', css)
        self.assertIn('body[data-theme="dark"] .content img[src*=".svg"]:not(.only-dark)', css)
        self.assertIn('body:not([data-theme="light"]) .content img[alt="Figure made with TikZ"]', css)
        self.assertEqual(css.count("background: #f4f7fa;"), 2)
        self.assertNotIn("filter: invert", css)

    def test_pager_is_previous_then_next(self):
        templates = Path(__file__).parents[1] / "pytexmd" / "templates"
        css = (templates / "hub-book.css").read_text(encoding="utf-8")
        self.assertIn(".related-pages a.prev-page { order: 0;", css)
        self.assertIn(".related-pages a.next-page { order: 1;", css)

    def test_sidebar_hides_brand_and_insets_search(self):
        css = (Path(__file__).parents[1] / "pytexmd/templates/hub-book.css").read_text(encoding="utf-8")
        self.assertNotIn('content: "Book home"', css)
        self.assertIn('.sidebar-brand { display: none; }', css)
        self.assertNotIn('.pytexmd-hub-book { display: none;', css)
        self.assertIn('margin-right: 1rem;', css)
        self.assertIn('margin-left: 1rem;', css)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for JavaScript behavior tests")
    def test_book_scroll_behavior(self):
        root = Path(__file__).parents[1]
        subprocess.run(
            [shutil.which("node"), str(root / "tests/hub_book_scroll.js"),
             str(root / "pytexmd/templates/hub-book.js")],
            check=True,
        )

    def test_book_header_typography_matches_hub(self):
        templates = Path(__file__).parents[1] / "pytexmd" / "templates"
        hub = (templates / "hub.css").read_text(encoding="utf-8")
        book = (templates / "hub-book.css").read_text(encoding="utf-8")
        for name in (
            "--pytexmd-nav-font-size",
            "--pytexmd-nav-title-size",
            "--pytexmd-nav-theme-size",
            "--pytexmd-nav-line-height",
        ):
            pattern = re.escape(name) + r"\s*:\s*([^;]+);"
            hub_value = re.search(pattern, hub)
            book_value = re.search(pattern, book)
            self.assertIsNotNone(hub_value, name)
            self.assertIsNotNone(book_value, name)
            self.assertEqual(hub_value.group(1), book_value.group(1), name)

    def test_cli_generates_site_and_reads_json(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_project(root, "First", "First Book")
            config_path = root / "hub.json"
            config_path.write_text(json.dumps({"title": "Configured Library"}), encoding="utf-8")
            output = root / "website"
            hub_main([str(root), "--output", str(output), "--config", str(config_path)])
            self.assertIn("Configured Library", (output / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
