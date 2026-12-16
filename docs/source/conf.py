from pathlib import Path
import sys
import tomllib

repository = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repository))
from pytexmd.sphinx_doc import sphinx_theme_assets

project = "PyTeXmd"
author = "Martin Pflaum"
release = tomllib.loads((repository / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
]
exclude_patterns = ["modules.rst"]
autodoc_member_order = "bysource"

html_theme = "furo"
html_title = "PyTeXmd Documentation"
html_static_path = [str(asset) for asset in sphinx_theme_assets()]
html_css_files = ["pytexmd.css"]
html_js_files = [
    ("pytexmd-theme.js", {"data-preview-seasons": "true"}),
    ("pytexmd-lists.js", {"defer": "defer"}),
]
