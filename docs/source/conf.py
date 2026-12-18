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
    "myst_parser",
    "sphinx.ext.mathjax",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
]
myst_enable_extensions = ["amsmath", "attrs_block", "colon_fence", "deflist", "dollarmath"]
exclude_patterns = ["modules.rst"]
autodoc_member_order = "bysource"

html_theme = "pytexmd"
html_theme_options = {"pytexmd_preview_seasons": True}
html_show_copyright = False
html_title = "PyTeXmd Documentation"
