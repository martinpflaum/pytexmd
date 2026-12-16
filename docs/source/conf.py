from pathlib import Path
import sys
import tomllib

repository = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repository))

project = "PyTeXmd"
author = "Martin Pflaum"
release = tomllib.loads((repository / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

extensions = [
    "pytexmd.sphinx_theme",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
]
exclude_patterns = ["modules.rst"]
autodoc_member_order = "bysource"

html_theme = "pytexmd"
html_theme_options = {"pytexmd_preview_seasons": True, "pytexmd_page_outline": True}
html_show_copyright = False
html_title = "PyTeXmd Documentation"
