import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pytexmd.hub_pipeline import build_hub


class HubPipelineTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "Git is required")
    def test_pipeline_reuses_books_and_rebuilds_on_version_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            self.check_pipeline(Path(directory))

    def check_pipeline(self, tmp_path):
        repo = tmp_path / "source-book"
        repo.mkdir()
        (repo / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n\\section{Start}\nSample text $\\projectMacro{x}$.\n\\end{document}\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "-C", str(repo), "add", "main.tex"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.test",
                        "commit", "-qm", "Fixture"], check=True)

        (tmp_path / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        (tmp_path / "brand.css").write_text(".wordmark { color: purple; }", encoding="utf-8")
        config = {
            "hub": {"version": 1, "title": "Custom Library", "logo": "logo.svg",
                    "stylesheet": "brand.css", "collection_title": "Read the manuscripts"},
            "repositories": {
                name: {"version": 1, "repository": "source-book", "main_tex": "main.tex",
                       "title": name.title(), "mathjax_macros": {"projectMacro": ["{#1}", 1]}}
                for name in ("alpha", "beta")
            },
        }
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

        _, unchanged = run()
        assert "Reuse alpha" in unchanged and "Reuse beta" in unchanged
        config["repositories"]["alpha"]["version"] = 2
        _, selective = run()
        assert "Build alpha" in selective and "Reuse beta" in selective
        config["hub"]["version"] = 2
        _, full = run()
        assert "Build alpha" in full and "Build beta" in full
