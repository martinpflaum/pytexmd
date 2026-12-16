import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pytexmd.file_loader import load_tex_file
from pytexmd.hub_pipeline import _check_tikz, build_hub


class HubPipelineTests(unittest.TestCase):
    def test_tikz_audit_rejects_source_fallbacks_and_missing_images(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            page = root / "chapter.html"
            image = '<img src="_images/tikz.svg" alt="Figure made with TikZ">'
            page.write_text('<div class="admonition warning tikz-fallback"></div>' + image, encoding="utf-8")
            with self.assertRaises(RuntimeError) as error:
                _check_tikz("example", root)
            self.assertIn("chapter.html: TikZ source fallback", str(error.exception))
            self.assertIn("chapter.html: missing or empty TikZ image", str(error.exception))
            page.write_text(image, encoding="utf-8")
            (root / "_images").mkdir()
            (root / "_images" / "tikz.svg").write_text("<svg/>", encoding="utf-8")
            _check_tikz("example", root)

    def test_shared_search_keeps_local_precedence_and_rejects_ambiguous_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            book = root / "book"
            book.mkdir()
            main = book / "main.tex"
            main.write_text(r"\input{intro}\input{chapter}", encoding="utf-8")
            (book / "intro.tex").write_text("Local intro. ", encoding="utf-8")
            shared = root / "shared"
            for name in ("first", "second"):
                folder = shared / name
                folder.mkdir(parents=True)
                (folder / "chapter.tex").write_text(f"From {name}.", encoding="utf-8")
            (shared / "intro.tex").write_text("Shared intro.", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Ambiguous LaTeX resource 'chapter'"):
                load_tex_file(str(main), search_paths=[shared])
            main.write_text(r"\input{intro}\import{second}{chapter}", encoding="utf-8")
            self.assertEqual(load_tex_file(str(main), search_paths=[shared]).content, "Local intro. From second.")

    @unittest.skipUnless(shutil.which("git"), "Git is required")
    def test_pipeline_reuses_books_and_rebuilds_on_version_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            self.check_pipeline(Path(directory))

    def check_pipeline(self, tmp_path):
        repo = tmp_path / "source-book"
        repo.mkdir()
        (repo / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n\\section{Start}\n"
            "Sample text $\\projectMacro{x}$ and $\\ltsbrak x\\rtsbrak$. "
            "\\input{shared-part} \\input{../Companion/snippets/sibling-part}\n"
            "\\bibliography{shared-catalog}\n\\end{document}\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "add", "main.tex"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.test",
                        "commit", "-qm", "Fixture"], check=True)
        dependency = tmp_path / "source-dependency"
        (dependency / "snippets").mkdir(parents=True)
        (dependency / "catalog").mkdir()
        (dependency / "snippets" / "shared-part.tex").write_text(r"Shared content \cite{sharedEntry}.", encoding="utf-8")
        (dependency / "snippets" / "sibling-part.tex").write_text("Sibling repository content.", encoding="utf-8")
        (dependency / "catalog" / "shared-catalog.bib").write_text(
            "@book{malformed, title {Unparseable title}}\n"
            "@book{sharedEntry, author={Test, A.}, title={Shared Bibliography Title}, publisher={Test Press}, year={2026}}\n"
            "@book{sharedEntry, author={Test, B.}, title={Duplicate Title}, publisher={Test Press}, year={2026}}",
            encoding="utf-8",
        )
        subprocess.run(["git", "init", "-q", str(dependency)], check=True)
        subprocess.run(["git", "-C", str(dependency), "add", "snippets", "catalog"], check=True)
        subprocess.run(["git", "-C", str(dependency), "-c", "user.name=Test", "-c", "user.email=test@example.test",
                        "commit", "-qm", "Dependency fixture"], check=True)

        (tmp_path / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        (tmp_path / "brand.css").write_text(".wordmark { color: purple; }", encoding="utf-8")
        config = {
            "latex_search_paths": [{"repository": "source-dependency", "paths": ["snippets", "catalog"]}],
            "hub": {"version": 1, "title": "Custom Library", "logo": "logo.svg",
                    "stylesheet": "brand.css", "collection_title": "Read the manuscripts"},
            "repositories": {
                name: {"version": 1, "repository": "source-book", "main_tex": "main.tex",
                       "title": name.title(), "mathjax_macros": {"projectMacro": ["{#1}", 1]},
                       "source_dependencies": {"Companion": {"repository": "source-dependency"}}}
                for name in ("alpha", "beta")
            },
        }
        config["repositories"]["beta"]["single_page"] = True
        config_path = tmp_path / "hub.json"
        output = tmp_path / "public"

        def run():
            config_path.write_text(json.dumps(config), encoding="utf-8")
            log = io.StringIO()
            with redirect_stdout(log):
                index = build_hub(config_path, output, tmp_path / "cache")
            return index.read_text(encoding="utf-8"), log.getvalue()

        html, first = run()
        assert "Build alpha" in first and "Build beta" in first
        assert "Read the manuscripts" in html
        assert 'src="_static/hub-logo.svg"' in html
        assert (output / "_static" / "hub-logo.svg").is_file()
        assert (output / "_static" / "hub-book.css").read_text(encoding="utf-8").endswith("color: purple; }")
        book = (output / "books" / "alpha" / "index.html").read_text(encoding="utf-8")
        assert 'src="../../_static/hub-logo.svg"' in book
        book_pages = " ".join(path.read_text(encoding="utf-8") for path in (output / "books" / "alpha").glob("*.html"))
        assert "projectMacro" in book_pages and "ensuremath" in book_pages
        assert "[tex]/unicode" in book_pages and "x3015" in book_pages and r"\rtsbrak" in book_pages
        assert "Shared content" in book_pages and "Shared Bibliography Title" in book_pages
        assert "Sibling repository content." in book_pages
        article = output / "books" / "beta"
        article_html = (article / "index.html").read_text(encoding="utf-8")
        assert "Shared content" in article_html and "Shared Bibliography Title" in article_html
        assert "Duplicate Title" not in article_html
        assert not (article / "references.html").exists()

        _, unchanged = run()
        assert "Reuse alpha" in unchanged and "Reuse beta" in unchanged
        override = tmp_path / "override"
        override.mkdir()
        (override / "shared-part.tex").write_text("Preferred book override.", encoding="utf-8")
        config["repositories"]["alpha"]["latex_search_paths"] = ["override"]
        _, updated_paths = run()
        assert "Build alpha" in updated_paths and "Reuse beta" in updated_paths
        assert any("Preferred book override." in page.read_text(encoding="utf-8")
                   for page in (output / "books" / "alpha").glob("*.html"))
        config["repositories"]["alpha"]["version"] = 2
        _, selective = run()
        assert "Build alpha" in selective and "Reuse beta" in selective
        config["hub"]["version"] = 2
        _, full = run()
        assert "Build alpha" in full and "Build beta" in full
