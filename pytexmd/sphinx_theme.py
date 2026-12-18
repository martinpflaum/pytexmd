"""The PyTeXmd reading theme, built on Furo."""

from pathlib import Path
from .credits import footer_context
from .sphinx_math import configure_mathjax_loading

THEME_FILES = Path(__file__).parent / "templates"


def sphinx_theme_assets():
    return (
        *(THEME_FILES / name for name in (
            "pytexmd.css", "pytexmd-reading.css", "pytexmd-theme.js",
            "pytexmd-navigation.js",
            "seasonal-theme.css",
            "pytexmd-hide-outline.css", "pytexmd-lists.css", "pytexmd-lists.js",
        )),
        *THEME_FILES.glob("christmas-*"),
        *THEME_FILES.glob("season-*.png"),
    )


def _configure_assets(app):
    if app.builder.format != "html" or app.config.html_theme != "pytexmd":
        return
    app.config.html_static_path = [
        *app.config.html_static_path,
        *(str(path) for path in sphinx_theme_assets()),
    ]
    app.add_css_file("pytexmd.css")
    app.add_css_file("pytexmd-hide-outline.css")
    app.add_js_file("pytexmd-navigation.js")
    app.add_js_file("pytexmd-lists.js", defer="defer")


def _unique_wrapper_ids(app, doctree, docname):
    """Keep Furo's math and table anchors unique in HTML."""
    if app.builder.format != "html" or app.config.html_theme != "pytexmd":
        return
    from docutils import nodes

    for wrapper in doctree.findall(nodes.container):
        if wrapper.children and {"math-wrapper", "table-wrapper"}.intersection(wrapper["classes"]):
            inner_ids = wrapper.children[0].get("ids", [])
            wrapper["ids"] = [anchor for anchor in wrapper["ids"] if anchor not in inner_ids]


def setup(app):
    app.add_html_theme("pytexmd", str(Path(__file__).parent / "theme"))
    app.connect("builder-inited", _configure_assets)
    app.connect("doctree-resolved", _unique_wrapper_ids)
    app.connect("html-page-context", configure_mathjax_loading, priority=900)
    app.connect("html-page-context", footer_context)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
