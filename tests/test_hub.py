import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pytexmd.hub import discover_projects, generate_hub
from pytexmd.hub_cli import main as hub_main
from pytexmd.credits import FOOTER_CREDIT


PAGE = """<!doctype html>
<html><head><title>Book</title><script defer="defer" src="_static/hub-book.js?v=old"></script></head><body>
<header class="mobile-header">
  <div class="theme-toggle-container theme-toggle-header">
    <button class="theme-toggle" aria-label="Toggle theme"><svg><use href="#svg-sun"></use></svg></button>
  </div>
  <label class="toc-overlay-icon toc-header-icon no-toc" for="__toc">Contents</label>
</header>
<div class="announcement"><aside class="announcement-content"><a href="old">Old</a></aside></div>
<div class="page"><article>Book content</article></div>
<footer>Made with <a href="https://www.sphinx-doc.org/">Sphinx</a> and <a class="muted-link" href="https://pradyunsg.me">@pradyunsg</a>'s
<a href="https://github.com/pradyunsg/furo">Furo</a></footer>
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
            project = make_project(projects, "AlphaProject", "Alpha & <Geometry>")
            mathjax_url = "https://cdn.jsdelivr.net/npm/mathjax@4/tex-mml-chtml.js"
            original_page = project / "build/html/index.html"
            original_page.write_text(PAGE.replace("</body>",
                f'<script defer="defer" src="{mathjax_url}"></script></body>'), encoding="utf-8")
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
            self.assertIn(FOOTER_CREDIT, landing)
            self.assertTrue((output / "_static" / "hub.js").is_file())
            self.assertLess(landing.index("hub-theme-init.js"), landing.index("hub.css"))
            self.assertFalse((root / "conf-must-not-execute").exists())
            self.assertFalse((projects / "conf-must-not-execute").exists())

            book = output / "books" / "alphaproject"
            page = (book / "index.html").read_text(encoding="utf-8")
            self.assertEqual(page.count('class="pytexmd-hub-nav"'), 1)
            self.assertNotIn('class="mobile-header"', page)
            self.assertIn('class="pytexmd-hub-menu"', page)
            self.assertNotIn('class="pytexmd-hub-toc"', page)
            self.assertEqual(page.count('class="pytexmd-hub-theme-toggle"'), 1)
            self.assertEqual(page.count("hub-book.js"), 1)
            self.assertLess(page.index("hub-theme-init.js"), page.index('class="pytexmd-hub-nav"'))
            self.assertIn(f'<link rel="preload" as="script" href="{mathjax_url}">', page.split("</head>")[0])
            self.assertEqual(page.count(f'src="{mathjax_url}"'), 1)
            self.assertIn(FOOTER_CREDIT, page)
            self.assertNotIn('class="theme-toggle"', page)
            self.assertNotIn('class="pytexmd-hub-index"', page)
            self.assertIn('<a class="pytexmd-hub-home" href="../../index.html" aria-label="Test Library">', page)
            self.assertIn('<span class="pytexmd-hub-wordmark">Test Library</span>', page)
            self.assertIn('GitLab sources', page)
            self.assertNotIn('class="announcement"', page)
            self.assertIn('href="../../index.html"', page)
            self.assertIn('href="../../_static/hub-book.css"', page)
            self.assertIn('src="../../_static/hub-book.js"', page)
            self.assertIn('src="../../_static/pytexmd-lists.js"', page)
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
            make_project(root, "Second", "Second Book")
            projects = discover_projects([root])
            self.assertEqual([project.title for project in projects], ["First Book", "Second Book"])
            direct = discover_projects([first / "build" / "html"])
            self.assertEqual(direct[0].title, "First Book")
            self.assertEqual(direct[0].root, first.resolve())
            self.assertEqual(direct[0].html_dir, (first / "build" / "html").resolve())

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
        self.assertIn('body:not([data-theme="light"]):not([data-theme="christmas"]) .content img[alt="Figure made with TikZ"]', css)
        self.assertEqual(css.count("background: #f4f7fa;"), 2)
        self.assertNotIn("filter: invert", css)

    def test_pager_is_previous_then_next(self):
        templates = Path(__file__).parents[1] / "pytexmd" / "templates"
        css = (templates / "pytexmd-reading.css").read_text(encoding="utf-8")
        self.assertIn(".related-pages a.prev-page { order: 0;", css)
        self.assertIn(".related-pages a.next-page { order: 1;", css)

    def test_sidebar_hides_brand_and_insets_search(self):
        css = (Path(__file__).parents[1] / "pytexmd/templates/hub-book.css").read_text(encoding="utf-8")
        self.assertNotIn('content: "Book home"', css)
        self.assertIn('.sidebar-brand { display: none; }', css)
        self.assertNotIn('.pytexmd-hub-book { display: none;', css)
        reading = (Path(__file__).parents[1] / "pytexmd/templates/pytexmd-reading.css").read_text(encoding="utf-8")
        self.assertIn('margin-right: 1rem;', reading)
        self.assertIn('margin-left: 1rem;', reading)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for JavaScript behavior tests")
    def test_seasonal_calendar(self):
        root = Path(__file__).parents[1]
        subprocess.run([shutil.which("node"), str(root / "tests/hub_season.js"),
                        str(root / "pytexmd/templates/hub.js"),
                        str(root / "pytexmd/templates/hub-book.js")], check=True)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for JavaScript behavior tests")
    def test_theme_controls(self):
        root = Path(__file__).parents[1]
        subprocess.run([shutil.which("node"), str(root / "tests/hub_theme.js"),
                        str(root / "pytexmd/templates/hub.js"),
                        str(root / "pytexmd/templates/hub-book.js")], check=True)

    @unittest.skipUnless(os.environ.get("PYTEXMD_TEST_BROWSER"), "PYTEXMD_TEST_BROWSER is not set")
    def test_mobile_book_navigation_is_compact(self):
        stylesheet = (Path(__file__).parents[1] / "pytexmd/templates/hub-book.css").as_uri()
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "index.html"
            page.write_text(
                f'<!doctype html><link rel="stylesheet" href="{stylesheet}">'
                '<header class="pytexmd-hub-nav"><div class="pytexmd-hub-inner">'
                '<label class="pytexmd-hub-menu"><span class="icon">Menu</span></label>'
                '<a class="pytexmd-hub-home" href="/" aria-label="Example Library">'
                '<span class="pytexmd-hub-wordmark">Example Library</span></a>'
                '<a class="pytexmd-hub-book" href="/book">An Example Book</a></div></header>'
                '<nav class="related-pages">'
                '<a class="prev-page" href="/prev"><span class="page-info"><span class="context">Previous</span>'
                '<span class="title">Previous chapter’s long title</span></span></a>'
                '<a class="next-page" href="/next"><span class="page-info"><span class="context">Next</span>'
                '<span class="title">Next chapter’s long title</span></span></a></nav>'
                '<script>const q = (selector) => document.querySelector(selector);'
                'const prev = q(".prev-page").getBoundingClientRect();'
                'const next = q(".next-page").getBoundingClientRect();'
                'document.body.dataset.mobile = [prev.top === next.top && prev.right <= next.left,'
                'getComputedStyle(q(".pytexmd-hub-wordmark")).display,'
                'getComputedStyle(q(".pytexmd-hub-home"), "::before").maskImage.startsWith("url"),'
                'getComputedStyle(q(".next-page .title")).clipPath,'
                'q(".pytexmd-hub-book").getBoundingClientRect().width > 0].join("|");'
                'const colors = []; for (const theme of ["light", "dark", "summer"]) {'
                'document.body.dataset.theme = theme === "dark" ? "dark" : "light";'
                'if (theme === "summer") document.body.dataset.pytexmdSeason = theme;'
                'else delete document.body.dataset.pytexmdSeason;'
                'const home = q(".pytexmd-hub-home");'
                'colors.push([getComputedStyle(home).color, '
                'getComputedStyle(home, "::before").backgroundColor, '
                'getComputedStyle(q(".pytexmd-hub-menu .icon")).color].join("|"));}'
                'document.body.dataset.iconColors = colors.join(";");</script>',
                encoding="utf-8",
            )
            result = subprocess.run(
                [os.environ["PYTEXMD_TEST_BROWSER"], "--headless=new", "--disable-gpu", "--no-sandbox",
                 "--window-size=520,900", "--allow-file-access-from-files",
                 "--user-data-dir=" + str(Path(directory) / "profile"), "--dump-dom", page.as_uri()],
                capture_output=True, text=True, timeout=60, check=True,
            )
            self.assertIn('data-mobile="true|none|true|inset(50%)|true"', result.stdout)
            self.assertIn('data-icon-colors="' + ';'.join(['|'.join([color] * 3) for color in
                ('rgb(41, 51, 62)', 'rgb(231, 237, 243)', 'rgb(255, 248, 235)')]) + '"', result.stdout)

    @unittest.skipUnless(os.environ.get("PYTEXMD_TEST_BROWSER"), "PYTEXMD_TEST_BROWSER is not set")
    def test_christmas_in_dark_browser(self):
        import furo

        root = Path(__file__).parents[1]
        furo_css = Path(furo.__file__).parent / "theme/furo/static/styles/furo.css"
        css = root / "pytexmd/templates/hub-book.css"
        script = root / "pytexmd/templates/hub-book.js"
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "index.html"
            page.write_text(
                f'<link rel="stylesheet" href="{furo_css.as_uri()}">'
                f'<link rel="stylesheet" href="{css.as_uri()}">'
                '<body data-theme="christmas"><nav class="pytexmd-hub-nav"></nav>'
                '<button data-book-theme-toggle><span data-theme-label></span></button>'
                '<div class="only-light">light</div><div class="only-dark">dark</div>'
                '<div class="page"><aside class="sidebar-drawer"></aside><div class="main">'
                '<main class="content" style="width: 50%"><article>'
                '<dl class="simple myst" id="numbered"><dt>(1)</dt><dd><p>First line</p><p>Next paragraph</p></dd></dl>'
                '<dl class="simple myst" id="definition"><dt>Definition term</dt><dd><p>Explanation</p></dd></dl>'
                '</article><footer></footer></main>'
                '<aside class="toc-drawer">Page contents</aside></div></div>'
                '<script>Date = class extends Date { constructor() { super(2024, 11, 1); } };</script>'
                f'<script src="{script.with_name("pytexmd-navigation.js").as_uri()}"></script>'
                f'<script src="{script.as_uri()}"></script>'
                f'<script src="{script.with_name("pytexmd-lists.js").as_uri()}"></script>'
                '<script>const main = document.querySelector(".main");'
                'const label = document.querySelector("#numbered dt").getBoundingClientRect();'
                'const text = document.querySelector("#numbered dd p").getBoundingClientRect();'
                'document.body.dataset.result = '
                '[matchMedia("(prefers-color-scheme: dark)").matches,'
                'getComputedStyle(document.body).getPropertyValue("--color-foreground-primary").trim(),'
                'getComputedStyle(document.querySelector(".only-light")).display,'
                'getComputedStyle(document.querySelector(".only-dark")).display,'
                'document.querySelector("[data-theme-label]").textContent,'
                'getComputedStyle(document.body).backgroundImage,'
                'getComputedStyle(document.body).backgroundColor,'
                'main.clientWidth < document.body.clientWidth,'
                'Math.abs(parseFloat(getComputedStyle(main, "::after").width) - main.getBoundingClientRect().width) < 1,'
                'getComputedStyle(main, "::after").backgroundImage.includes("christmas-snowdrifts.png"),'
                'getComputedStyle(document.querySelector(".toc-drawer")).display,'
                'Math.abs(label.top - text.top) < 1 && label.right < text.left,'
                '!document.querySelector("#definition").classList.contains("pytexmd-enumeration"),'
                'document.documentElement.scrollWidth === document.documentElement.clientWidth'
                '].join("|");</script></body>',
                encoding="utf-8",
            )
            result = subprocess.run(
                [os.environ["PYTEXMD_TEST_BROWSER"], "--headless=new", "--disable-gpu", "--no-sandbox",
                 "--window-size=1440,900",
                 "--force-dark-mode", "--allow-file-access-from-files", "--disable-extensions",
                 "--user-data-dir=" + str(Path(directory) / "profile"), "--dump-dom", page.as_uri()],
                capture_output=True, text=True, timeout=60, check=True,
            )
            self.assertIn('data-result="true|#32261c|block|none|Christmas|none|rgb(246, 236, 217)|true|true|true|none|true|true|true"', result.stdout)

    @unittest.skipUnless(os.environ.get("PYTEXMD_TEST_BROWSER"), "PYTEXMD_TEST_BROWSER is not set")
    def test_christmas_admonition_styles_in_browser(self):
        import furo

        root = Path(__file__).parents[1]
        furo_css = Path(furo.__file__).parent / "theme/furo/static/styles/furo.css"
        with tempfile.TemporaryDirectory() as directory:
            for stylesheet in ("hub-book.css", "pytexmd.css"):
                css = root / "pytexmd/templates" / stylesheet
                page = Path(directory) / "index.html"
                page.write_text(
                    f'<link rel="stylesheet" href="{furo_css.as_uri()}">'
                    f'<link rel="stylesheet" href="{css.as_uri()}">'
                    '<body><a class="back-to-top" href="#">Back to top</a>'
                    '<div class="pytexmd-admonition theorem admonition">'
                    '<p class="admonition-title">Theorem</p><p>Mathematics <a href="#link">link</a></p></div>'
                    '<script>const box = document.querySelector(".admonition");'
                    'const title = document.querySelector(".admonition-title");'
                    'for (const theme of ["light", "dark", "christmas"]) {'
                    'document.body.dataset.theme = theme;'
                    'const b = getComputedStyle(box), t = getComputedStyle(title);'
                    'document.body.dataset[theme] = [b.backgroundColor,b.color,'
                    't.color,t.borderBottomWidth,getComputedStyle(box.querySelector("a")).color,'
                    't.backgroundImage.includes("repeating-linear-gradient")].join("|");'
                    'document.body.dataset[theme + "BackToTop"] = getComputedStyle(document.querySelector(".back-to-top")).display;'
                    '}</script></body>', encoding="utf-8",
                )
                result = subprocess.run(
                    [os.environ["PYTEXMD_TEST_BROWSER"], "--headless=new", "--disable-gpu", "--no-sandbox",
                     "--force-dark-mode", "--allow-file-access-from-files", "--disable-extensions",
                     "--user-data-dir=" + str(Path(directory) / (stylesheet + "-profile")),
                     "--dump-dom", page.as_uri()],
                    capture_output=True, text=True, timeout=60, check=True,
                )
                self.assertIn('data-christmas="rgb(255, 248, 235)|rgb(50, 38, 28)|rgb(255, 248, 235)|3px|rgb(132, 35, 43)|false"', result.stdout)
                for theme in ("light", "dark", "christmas"):
                    self.assertIn(f'data-{theme}-back-to-top="none"', result.stdout)
                for theme in ("light", "dark"):
                    match = re.search(r'data-' + theme + r'="([^"]+)"', result.stdout)
                    self.assertIsNotNone(match)
                    self.assertTrue(match.group(1).endswith("|false"), (stylesheet, theme, match.group(1)))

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
