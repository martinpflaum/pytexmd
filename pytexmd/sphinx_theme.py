"""The PyTeXmd reading theme, built on Furo."""

from pathlib import Path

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
    options = app.config.html_theme_options
    app.config.html_static_path = [
        *app.config.html_static_path,
        *(str(path) for path in sphinx_theme_assets()),
    ]
    app.add_css_file("pytexmd.css")
    app.add_css_file("pytexmd-hide-outline.css")
    preview = {"data-preview-seasons": "true"} if options.get("pytexmd_preview_seasons", False) else {}
    app.add_js_file("pytexmd-navigation.js")
    app.add_js_file("pytexmd-theme.js", **preview)
    app.add_js_file("pytexmd-lists.js", defer="defer")


def setup(app):
    app.add_html_theme("pytexmd", str(Path(__file__).parent / "theme"))
    app.connect("builder-inited", _configure_assets)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
