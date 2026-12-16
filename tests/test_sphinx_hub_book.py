import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from pytexmd.hub import generate_hub


class BodyChildren(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.children = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "body":
            self.depth = 1
        elif self.depth:
            if self.depth == 1:
                self.children.append((tag, attrs))
            if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
                self.depth += 1

    def handle_endtag(self, tag):
        if self.depth:
            self.depth -= 1


class SphinxHubBookTests(unittest.TestCase):
    def assert_drawer_layout(self, page, css):
        parser = BodyChildren()
        parser.feed(page)
        children = parser.children
        nav = next(i for i, (_, attrs) in enumerate(children) if "pytexmd-hub-nav" in attrs.get("class", "").split())
        page_index = next(i for i, (_, attrs) in enumerate(children) if "page" in attrs.get("class", "").split())
        toggle_index = next(i for i, (_, attrs) in enumerate(children) if attrs.get("id") == "__navigation")
        self.assertLess(nav, toggle_index)
        self.assertLess(toggle_index, page_index)
        self.assertIn(
            '#__navigation:checked ~ .page .sidebar-drawer {\n'
            '    top: var(--pytexmd-hub-height);\n'
            '    height: calc(100vh - var(--pytexmd-hub-height));', css)
        self.assertIn(
            '.pytexmd-hub-nav[data-nav-hidden="true"] ~ #__navigation:checked ~ .page .sidebar-drawer {\n'
            '    top: 0;\n    height: 100vh;', css)
        self.assertNotIn('class="pytexmd-hub-toc"', page)
        self.assertNotIn('#__toc:checked', css)

    def test_real_furo_builds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            (source / "guide").mkdir(parents=True)
            (source / "conf.py").write_text(
                "extensions = ['pytexmd.sphinx_hub_book']\n"
                "html_theme = 'furo'\n"
                "project = 'Book & <Title>'\n"
                "hub_book_url = '/library/?a=1&b=2'\n"
                "hub_book_title = 'Library <safe>'\n"
                "hub_book_source_url = 'https://example.org/?a=1&b=2'\n"
                "hub_book_source_label = 'Source <safe>'\n",
                encoding="utf-8",
            )
            (source / "index.rst").write_text(
                "Welcome\n=======\n\n.. toctree::\n\n   guide/page\n", encoding="utf-8"
            )
            (source / "guide" / "page.rst").write_text(
                "Guide\n=====\n\nSection\n-------\n\nContent.\n", encoding="utf-8"
            )
            for builder, nested in (("html", "guide/page.html"), ("dirhtml", "guide/page/index.html")):
                output = root / builder
                result = subprocess.run(
                    [sys.executable, "-m", "sphinx", "-W", "-b", builder, str(source), str(output)],
                    capture_output=True, text=True, encoding="utf-8",
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                page = (output / nested).read_text(encoding="utf-8")
                self.assertEqual(page.count('class="pytexmd-hub-nav"'), 1)
                self.assertNotIn('class="pytexmd-hub-index"', page)
                self.assertIn('class="pytexmd-hub-menu"', page)
                self.assertIn('href="/library/?a=1&amp;b=2"', page)
                self.assertIn("Library &lt;safe&gt;", page)
                self.assertIn("Book &amp; &lt;Title&gt;", page)
                expected_home = '../index.html' if builder == 'html' else '../../'
                self.assertIn(f'<a class="pytexmd-hub-book" href="{expected_home}">Book &amp; &lt;Title&gt;</a>', page)
                home = (output / "index.html").read_text(encoding="utf-8")
                self.assertIn('<a class="pytexmd-hub-book" href="#">Book &amp; &lt;Title&gt;</a>', home)
                self.assertIn("Source &lt;safe&gt;", page)
                self.assertNotIn('class="toc-tree"', page)
                self.assertIn('data-book-theme-toggle', page)
                for asset in ("hub-book.css", "hub-book.js"):
                    self.assertIn("_static/" + asset, page)
                    self.assertEqual(
                        (output / "_static" / asset).read_bytes(),
                        (Path(__file__).resolve().parents[1] / "pytexmd" / "templates" / asset).read_bytes(),
                    )
                self.assert_drawer_layout(page, (output / "_static" / "hub-book.css").read_text(encoding="utf-8"))
                self.assertTrue((output / "_static" / "pytexmd-reading.css").is_file())

    def test_imported_real_furo_build_links_to_book_home(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "project" / "source"
            (source / "guide").mkdir(parents=True)
            (source / "conf.py").write_text(
                "project = 'Book & <Title>'\nhtml_theme = 'furo'\n", encoding="utf-8"
            )
            (source / "index.rst").write_text(
                "Welcome\n=======\n\n.. toctree::\n\n   guide/page\n", encoding="utf-8"
            )
            (source / "guide" / "page.rst").write_text("Guide\n=====\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "sphinx", "-W", "-b", "html", str(source), str(root / "project" / "build" / "html")],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            output = root / "website"
            generate_hub([root / "project"], output)
            book = output / "books" / "project"
            for path, href in ((book / "index.html", "index.html"), (book / "guide" / "page.html", "../index.html")):
                page = path.read_text(encoding="utf-8")
                self.assertIn(f'<a class="pytexmd-hub-book" href="{href}">Book &amp; &lt;Title&gt;</a>', page)
                self.assertTrue((path.parent / href).is_file())
            css = (output / "_static" / "hub-book.css").read_text(encoding="utf-8")
            self.assert_drawer_layout((book / "guide" / "page.html").read_text(encoding="utf-8"), css)
            self.assertNotIn('content: "Book home"', css)
            self.assertIn('.sidebar-brand { display: none; }', css)

    def test_rejects_unsafe_url(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "conf.py").write_text(
                "extensions = ['pytexmd.sphinx_hub_book']\nhtml_theme = 'furo'\n"
                "hub_book_url = 'javascript:alert(1)'\n", encoding="utf-8"
            )
            (root / "index.rst").write_text("Test\n====\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "sphinx", "-b", "html", str(root), str(root / "out")],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("hub_book_url must be an HTTP(S) or root-relative URL", result.stderr)


if __name__ == "__main__":
    unittest.main()
