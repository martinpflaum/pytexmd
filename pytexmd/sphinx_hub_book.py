"""Use the hub book presentation in an independent Furo project."""

from pathlib import Path
from urllib.parse import urlsplit

from sphinx.errors import ConfigError
from sphinx.util.fileutil import copy_asset_file
from .credits import footer_context
from .sphinx_math import configure_mathjax_loading


_TEMPLATES = Path(__file__).parent / "templates"


def _configure(app, config):
    if config.html_theme not in {"furo", "pytexmd"}:
        raise ConfigError("pytexmd.sphinx_hub_book requires the PyTeXmd or Furo theme")
    for name in ("hub_book_url", "hub_book_source_url"):
        value = getattr(config, name)
        if not isinstance(value, str):
            raise ConfigError(f"{name} must be a URL string")
        if not value and name == "hub_book_source_url":
            continue
        parsed = urlsplit(value)
        if (any(ord(char) <= 32 or ord(char) == 127 for char in value)
                or "\\" in value
                or not ((parsed.scheme in ("http", "https") and parsed.netloc)
                        or (value.startswith("/") and not value.startswith("//")))):
            raise ConfigError(f"{name} must be an HTTP(S) or root-relative URL")
    config.templates_path.append(str(_TEMPLATES / "hub_book_sphinx"))


def _page_context(app, pagename, templatename, context, doctree):
    context["hub_book"] = {
        "url": app.config.hub_book_url,
        "title": app.config.hub_book_title,
        "book_title": app.config.hub_book_book_title or app.config.project,
        "source_url": app.config.hub_book_source_url,
        "source_label": app.config.hub_book_source_label,
    }


def _copy_assets(app, exception):
    if exception is None and app.builder.format == "html":
        static = Path(app.outdir) / "_static"
        static.mkdir(parents=True, exist_ok=True)
        for name in ("hub-book.css", "hub-book.js", "hub-theme-init.js", "pytexmd-reading.css", "pytexmd-lists.css",
                     "pytexmd-lists.js", "seasonal-theme.css", "pytexmd-navigation.js"):
            copy_asset_file(str(_TEMPLATES / name), str(static / name))
        for asset in _TEMPLATES.glob("christmas-*"):
            copy_asset_file(str(asset), str(static / asset.name))
        for asset in _TEMPLATES.glob("season-*.png"):
            copy_asset_file(str(asset), str(static / asset.name))


def setup(app):
    app.add_config_value("hub_book_url", "/", "html")
    app.add_config_value("hub_book_title", "Home", "html")
    app.add_config_value("hub_book_book_title", "", "html")
    app.add_config_value("hub_book_source_url", "", "html")
    app.add_config_value("hub_book_source_label", "Sources", "html")
    app.connect("config-inited", _configure)
    app.connect("html-page-context", _page_context)
    app.connect("html-page-context", footer_context)
    if "pytexmd.sphinx_theme" not in app.extensions:
        app.connect("html-page-context", configure_mathjax_loading, priority=900)
    app.connect("build-finished", _copy_assets)
    app.add_css_file("hub-book.css", priority=900)
    if "pytexmd.sphinx_theme" not in app.extensions:
        app.add_js_file("pytexmd-navigation.js", priority=899)
    app.add_js_file("hub-book.js", defer="defer", priority=900)
    app.add_js_file("pytexmd-lists.js", defer="defer", priority=900)
    return {"parallel_read_safe": True, "parallel_write_safe": True}
