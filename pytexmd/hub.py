"""Combine existing Sphinx HTML builds into a deployable static website."""

from __future__ import annotations

import ast
import html
import json
import math
import os
import re
import shutil
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping
from urllib.parse import unquote, urlsplit, urlunsplit

from .credits import FOOTER_CREDIT, update_footer_credit
from .oklch import DEFAULT_CHROMA, create_dark_variant

_TEMPLATE_DIR = Path(__file__).parent / "templates"
_OUTPUT_MARKER = ".pytexmd-hub.json"


@dataclass
class SphinxProject:
    """An existing Sphinx HTML build and its landing-page metadata."""

    root: Path
    html_dir: Path
    slug: str
    title: str
    authors: str = ""
    subject: str = ""
    description: str = ""
    pdf: Path | None = None
    order: int = 1000


@dataclass(frozen=True)
class _DarkDiagramOptions:
    chroma: float
    default_mode: str


def _dark_diagram_options(config: Mapping[str, object]) -> _DarkDiagramOptions | None:
    raw = config.get("dark_diagrams", {})
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise ValueError("dark_diagrams must be a JSON object")
    if not bool(raw.get("enabled", False)):
        return None
    try:
        chroma = float(raw.get("chroma", DEFAULT_CHROMA))
    except (TypeError, ValueError) as exc:
        raise ValueError("dark_diagrams.chroma must be a number") from exc
    if not math.isfinite(chroma) or chroma < 0:
        raise ValueError("dark_diagrams.chroma must be finite and non-negative")
    default_mode = str(raw.get("default_mode", "dark")).lower()
    if default_mode == "original":
        default_mode = "light"
    if default_mode not in {"dark", "light"}:
        raise ValueError("dark_diagrams.default_mode must be 'dark' or 'light'")
    return _DarkDiagramOptions(chroma=chroma, default_mode=default_mode)


def _slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    if not slug:
        raise ValueError(f"Cannot derive a URL-safe project name from {value!r}")
    return slug


def _read_conf_metadata(conf_path: Path) -> dict[str, str]:
    """Read simple assignments from conf.py without executing project code."""
    if not conf_path.is_file():
        return {}
    try:
        tree = ast.parse(conf_path.read_text(encoding="utf-8"), filename=str(conf_path))
    except (OSError, UnicodeError, SyntaxError):
        return {}
    values: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if not isinstance(target, ast.Name) or target.id not in {"project", "author", "html_title"}:
                continue
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, TypeError):
                continue
            if isinstance(value, (str, int, float)):
                values[target.id] = str(value)
    return values


def _locate_project(path: Path) -> tuple[Path, Path, Path | None] | None:
    """Return project root, HTML directory and optional conf.py."""
    built_index = path / "build" / "html" / "index.html"
    if built_index.is_file():
        return path, built_index.parent, path / "source" / "conf.py"
    if (path / "index.html").is_file() and (path / "_static").is_dir():
        root = path
        if path.name.lower() == "html" and path.parent.name.lower() == "build":
            root = path.parent.parent
        conf = root / "source" / "conf.py"
        return root, path, conf if conf.is_file() else None
    return None


def _apply_overrides(project: SphinxProject, overrides: Mapping[str, object], config_dir: Path) -> None:
    for field in ("title", "authors", "subject", "description"):
        value = overrides.get(field)
        if value is not None:
            setattr(project, field, str(value))
    if "author" in overrides and "authors" not in overrides:
        project.authors = str(overrides["author"])
    if "slug" in overrides:
        project.slug = _slugify(str(overrides["slug"]))
    if "order" in overrides:
        try:
            project.order = int(overrides["order"])  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid project order for {project.title!r}") from exc
    if "pdf" in overrides:
        pdf_value = overrides["pdf"]
        if pdf_value in (None, ""):
            project.pdf = None
        else:
            pdf = Path(str(pdf_value)).expanduser()
            project.pdf = pdf if pdf.is_absolute() else (config_dir / pdf).resolve()


def _load_project(path: Path, overrides: Mapping[str, Mapping[str, object]], config_dir: Path) -> SphinxProject | None:
    located = _locate_project(path)
    if located is None:
        return None
    root, html_dir, conf_path = located
    metadata = _read_conf_metadata(conf_path) if conf_path else {}
    title = metadata.get("html_title") or metadata.get("project") or root.name.replace("_", " ").replace("-", " ").title()
    project = SphinxProject(
        root=root,
        html_dir=html_dir,
        slug=_slugify(root.name),
        title=title,
        authors=metadata.get("author", ""),
    )
    project_overrides = overrides.get(root.name, overrides.get(project.slug, {}))
    _apply_overrides(project, project_overrides, config_dir)
    return project


def discover_projects(
    inputs: Iterable[str | os.PathLike[str]],
    *,
    overrides: Mapping[str, Mapping[str, object]] | None = None,
    config_dir: str | os.PathLike[str] | None = None,
) -> list[SphinxProject]:
    """Discover Sphinx project roots or built HTML directories below inputs."""
    overrides = overrides or {}
    base = Path(config_dir).resolve() if config_dir is not None else Path.cwd()
    projects: list[SphinxProject] = []
    seen_html: set[Path] = set()
    for value in inputs:
        path = Path(value).expanduser().resolve()
        if not path.is_dir():
            raise ValueError(f"Sphinx input directory not found: {path}")
        candidates = [path]
        if _locate_project(path) is None:
            candidates = sorted((child for child in path.iterdir() if child.is_dir()), key=lambda p: p.name.casefold())
        for candidate in candidates:
            project = _load_project(candidate, overrides, base)
            if project is None or project.html_dir.resolve() in seen_html:
                continue
            projects.append(project)
            seen_html.add(project.html_dir.resolve())
    if not projects:
        raise ValueError("No Sphinx HTML projects were found in the supplied directories")
    slugs = [project.slug for project in projects]
    duplicates = sorted({slug for slug in slugs if slugs.count(slug) > 1})
    if duplicates:
        raise ValueError("Duplicate project URL names: " + ", ".join(duplicates))
    return sorted(projects, key=lambda project: (project.order, project.title.casefold()))


def _read_template(name: str) -> str:
    return (_TEMPLATE_DIR / name).read_text(encoding="utf-8")


def _relative_url(target: Path, start_dir: Path) -> str:
    return Path(os.path.relpath(target, start_dir)).as_posix()


def _inject_book_chrome(
    source: str,
    *,
    hub_href: str,
    book_href: str,
    css_href: str,
    theme_init_href: str,
    script_hrefs: Iterable[str],
    hub_title: str,
    book_title: str,
    source_url: str = "",
    source_label: str = "Sources",
    logo_href: str = "",
    dark_diagrams_default: str | None = None,
) -> str:
    """Add a hub bar to a built Sphinx page, replacing a Furo announcement."""
    source = update_footer_credit(source)
    # Current PyTeXmd/Furo builds may already have an announcement pointing at
    # a different output layout. Replace it instead of displaying two bars.
    source = re.sub(
        r'\s*<div class="announcement">\s*<aside class="announcement-content">.*?</aside>\s*</div>',
        "",
        source,
        count=1,
        flags=re.DOTALL,
    )
    # Furo has a separate mobile title bar. Its useful controls are retained in
    # the hub bar so readers never see two stacked title bars.
    source = re.sub(r'\s*<header class="mobile-header">.*?</header>', "", source, count=1, flags=re.DOTALL)
    source = re.sub(r'<nav class="pytexmd-hub-nav".*?</nav>', "", source, count=1, flags=re.DOTALL)
    source = re.sub(r'<link rel="stylesheet" href="[^"]*/hub-book\.css">\s*', "", source, count=1)
    source = re.sub(
        r'<script\b(?=[^>]*\bsrc="[^"]*/(?:hub-book|hub-theme-init|pytexmd-theme|pytexmd-lists)\.js(?:[?#][^"]*)?")[^>]*>\s*</script>\s*',
        "",
        source,
    )
    # Older Furo pages initialize the theme in an inline body script. Replace
    # that initialization so it cannot overwrite the hub's saved season.
    source = re.sub(
        r'<script>\s*document\.body\.dataset\.theme\s*=\s*localStorage\.getItem\("theme"\)\s*\|\|\s*"auto";\s*</script>',
        "",
        source,
    )
    stylesheet = f'<link rel="stylesheet" href="{html.escape(css_href, quote=True)}">'
    scripts = "".join(f'<script src="{html.escape(href, quote=True)}" defer></script>\n'
                      for href in script_hrefs)
    escaped_hub_href = html.escape(hub_href, quote=True)
    source_link = ""
    if source_url:
        source_link = (
            f'<a class="pytexmd-hub-source" href="{html.escape(source_url, quote=True)}">'
            f'{html.escape(source_label)}</a>'
        )
    dark_diagrams_attribute = ""
    if dark_diagrams_default is not None:
        dark_diagrams_attribute = f' data-dark-diagrams="{dark_diagrams_default}"'
    navigation = (
        '<nav class="pytexmd-hub-nav" aria-label="Library navigation"'
        + dark_diagrams_attribute
        + '><div class="pytexmd-hub-inner">'
        '<label class="pytexmd-hub-menu" for="__navigation" aria-label="Toggle book navigation">'
        '<span class="icon"><svg><use href="#svg-menu"></use></svg></span></label>'
        f'<a class="pytexmd-hub-home" href="{escaped_hub_href}" aria-label="{html.escape(hub_title, quote=True)}">'
        f'<span class="pytexmd-hub-wordmark">{_logo(logo_href)}{html.escape(hub_title)}</span></a>'
        f'<a class="pytexmd-hub-book" href="{html.escape(book_href, quote=True)}">{html.escape(book_title)}</a>'
        '<span class="pytexmd-hub-links">'
        + source_link
        + '</span>'
        + '<button class="pytexmd-hub-theme-toggle" type="button" data-book-theme-toggle '
        'aria-label="Change color theme">Theme: <span data-theme-label>Auto</span></button>'
        + '</div></nav>'
    )
    head = re.search(r"</head\s*>", source, flags=re.IGNORECASE)
    if head:
        # Cached Sphinx builds can still load MathJax at the end of the body.
        # Fetch the standard CDN component early without changing their setup.
        mathjax = re.search(
            r'<script\b[^>]*\bsrc="(https://cdn\.jsdelivr\.net/npm/mathjax@[^"<>\s]+/tex[^"<>\s]*\.js)"[^>]*>',
            source[head.end():],
        )
        preload = ""
        if mathjax and mathjax.group(1) not in source[:head.start()] and "crossorigin" not in mathjax.group(0):
            preload = (
                '<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>\n'
                f'<link rel="preload" as="script" href="{html.escape(mathjax.group(1), quote=True)}">\n'
            )
        source = source[:head.start()] + preload + stylesheet + "\n" + scripts + source[head.start():]
    body = re.search(r"<body(?:\s[^>]*)?>", source, flags=re.IGNORECASE)
    if body:
        theme_init = f'<script src="{html.escape(theme_init_href, quote=True)}"></script>\n'
        source = source[:body.end()] + "\n" + theme_init + navigation + source[body.end():]
    return source


_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE | re.DOTALL)
_HTML_ATTRIBUTE_RE = re.compile(
    r"""([^\s=/>]+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'=<>`]+)))?"""
)


def _img_attributes(tag: str) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for match in _HTML_ATTRIBUTE_RE.finditer(tag[4:-1]):
        value = next((group for group in match.groups()[1:] if group is not None), "")
        attributes[match.group(1).lower()] = value
    return attributes


def _append_img_attributes(tag: str, attributes: Mapping[str, str]) -> str:
    insertion = "".join(
        f' {name}="{html.escape(value, quote=True)}"' for name, value in attributes.items()
    )
    end = tag.rfind(">")
    before = tag[:end]
    stripped = before.rstrip()
    if stripped.endswith("/"):
        slash = before.rfind("/")
        return before[:slash] + insertion + " " + before[slash:].lstrip() + ">"
    return before + insertion + ">"


def _dark_variant_url(
    value: str,
    *,
    page: Path,
    book: Path,
    output: Path,
    chroma: float,
    cache: dict[Path, bool],
) -> str | None:
    original_url = html.unescape(value.strip())
    try:
        parsed = urlsplit(original_url)
    except ValueError:
        return None
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    suffix = Path(parsed.path).suffix.lower()
    if suffix not in {".png", ".svg"} or parsed.path.lower().endswith(".dark" + suffix):
        return None
    try:
        if parsed.path.startswith("/"):
            source = output / unquote(parsed.path).lstrip("/")
        else:
            source = page.parent / unquote(parsed.path)
        source = source.resolve()
        source.relative_to(book.resolve())
    except (OSError, ValueError):
        return None
    destination = source.with_name(source.stem + ".dark" + suffix)
    if destination not in cache:
        cache[destination] = create_dark_variant(source, destination, chroma=chroma)
        if not cache[destination]:
            print(f"warning: could not create dark diagram variant for {source}", file=sys.stderr)
    if not cache[destination]:
        return None
    extension_at = parsed.path.rfind(".")
    dark_path = parsed.path[:extension_at] + ".dark" + suffix
    return urlunsplit(("", "", dark_path, parsed.query, parsed.fragment))


def _dark_srcset(
    value: str,
    *,
    page: Path,
    book: Path,
    output: Path,
    chroma: float,
    cache: dict[Path, bool],
) -> tuple[str, bool]:
    candidates = []
    saw_candidate = False
    complete = True
    for candidate in value.split(","):
        match = re.fullmatch(r"(\s*)(\S+)(.*)", candidate, flags=re.DOTALL)
        if match is None:
            candidates.append(candidate)
            continue
        leading, url, descriptor = match.groups()
        saw_candidate = True
        dark_url = _dark_variant_url(
            url,
            page=page,
            book=book,
            output=output,
            chroma=chroma,
            cache=cache,
        )
        if dark_url is None:
            complete = False
        else:
            url = dark_url
        candidates.append(leading + url + descriptor)
    # Mixing original and dark candidates would make it impossible for CSS to
    # know whether the browser selected an image that still needs a backing.
    return ",".join(candidates), saw_candidate and complete


def _annotate_dark_diagrams(
    source: str,
    *,
    page: Path,
    book: Path,
    output: Path,
    chroma: float,
    cache: dict[Path, bool],
) -> str:
    def annotate(match: re.Match[str]) -> str:
        tag = match.group(0)
        attributes = _img_attributes(tag)
        original_src = attributes.get("src", "")
        path = html.unescape(original_src).partition("?")[0].partition("#")[0]
        if (html.unescape(attributes.get("alt", "")) != "Figure made with TikZ"
                and not Path(path).name.startswith("tikz-")
                and not path.lower().endswith(".svg")):
            return tag
        dark_src = None
        if original_src:
            dark_src = _dark_variant_url(
                original_src,
                page=page,
                book=book,
                output=output,
                chroma=chroma,
                cache=cache,
            )
        original_srcset = attributes.get("srcset")
        dark_srcset = None
        srcset_changed = False
        if original_srcset is not None:
            dark_srcset, srcset_changed = _dark_srcset(
                original_srcset,
                page=page,
                book=book,
                output=output,
                chroma=chroma,
                cache=cache,
            )
        if dark_src is None and not srcset_changed:
            return tag

        annotations: dict[str, str] = {}
        if original_src:
            annotations["data-light-src"] = html.unescape(original_src)
        if dark_src is not None:
            annotations["data-dark-src"] = dark_src
        if original_srcset is not None:
            annotations["data-light-srcset"] = html.unescape(original_srcset)
            # An empty dark srcset deliberately removes a srcset that could not
            # be converted in full so a successful data-dark-src can display.
            annotations["data-dark-srcset"] = dark_srcset if srcset_changed else ""
        return _append_img_attributes(tag, annotations)

    return _IMG_TAG_RE.sub(annotate, source)


def _copy_book(
    project: SphinxProject,
    destination: Path,
    output: Path,
    hub_title: str,
    source_url: str = "",
    source_label: str = "Sources",
    logo: Path | None = None,
    dark_diagrams: _DarkDiagramOptions | None = None,
) -> None:
    shutil.copytree(project.html_dir, destination)
    css_path = output / "_static" / "hub-book.css"
    script_paths = [output / "_static" / name for name in ("pytexmd-navigation.js", "hub-book.js", "pytexmd-lists.js")]
    variant_cache: dict[Path, bool] = {}
    for page in destination.rglob("*.html"):
        try:
            source = page.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(f"warning: could not add hub navigation to {page}: {exc}", file=sys.stderr)
            continue
        if dark_diagrams is not None:
            source = _annotate_dark_diagrams(
                source,
                page=page,
                book=destination,
                output=output,
                chroma=dark_diagrams.chroma,
                cache=variant_cache,
            )
        updated = _inject_book_chrome(
            source,
            hub_href=_relative_url(output / "index.html", page.parent),
            book_href=_relative_url(destination / "index.html", page.parent),
            css_href=_relative_url(css_path, page.parent),
            theme_init_href=_relative_url(output / "_static" / "hub-theme-init.js", page.parent),
            script_hrefs=(_relative_url(path, page.parent) for path in script_paths),
            hub_title=hub_title,
            book_title=project.title,
            source_url=source_url,
            source_label=source_label,
            logo_href=_relative_url(logo, page.parent) if logo is not None else "",
            dark_diagrams_default=dark_diagrams.default_mode if dark_diagrams is not None else None,
        )
        page.write_text(updated, encoding="utf-8")


def _render_entry(project: SphinxProject, index: int, pdf_href: str | None) -> str:
    book_href = f"books/{project.slug}/index.html"
    authors = f'<p class="authors">{html.escape(project.authors)}</p>' if project.authors else ""
    description = f'<p class="description">{html.escape(project.description)}</p>' if project.description else ""
    pdf_link = f'<a class="pdf" href="{html.escape(pdf_href, quote=True)}">PDF</a>' if pdf_href else ""
    subject = project.subject or "Sphinx documentation"
    initial = html.escape((project.title.strip()[:1] or "∑").upper())
    return f"""      <li class="book cover-{index % 5}">
        <div class="book-heading">
          <span class="cover" aria-hidden="true">{initial}</span>
          <p class="kicker">{html.escape(subject)}</p>
        </div>
        <h3><a href="{book_href}">{html.escape(project.title)}</a></h3>
        {authors}
        {description}
        <p class="links"><a href="{book_href}">Read online <span aria-hidden="true">&rarr;</span></a>{pdf_link}</p>
      </li>"""


def _prepare_output(output: Path) -> None:
    if output.exists() and any(output.iterdir()) and not (output / _OUTPUT_MARKER).is_file():
        raise ValueError(
            f"Output directory is not empty and is not a PyTeXmd hub: {output}. "
            "Choose an empty directory to avoid overwriting existing files."
        )
    output.mkdir(parents=True, exist_ok=True)
    for name in ("books", "pdfs"):
        generated = output / name
        if generated.exists():
            shutil.rmtree(generated)


def _logo(href: str) -> str:
    if not href:
        return ""
    return f'<img class="pytexmd-hub-logo" src="{html.escape(href, quote=True)}" alt="">'


def generate_hub(
    inputs: Iterable[str | os.PathLike[str]],
    output_dir: str | os.PathLike[str],
    *,
    title: str = "Library",
    tagline: str = "A collection of Sphinx documentation.",
    config: Mapping[str, object] | None = None,
    config_dir: str | os.PathLike[str] | None = None,
) -> Path:
    """Import Sphinx builds and write a standalone static hub website."""
    config = config or {}
    base = Path(config_dir).resolve() if config_dir is not None else Path.cwd()
    projects = discover_projects(
        inputs,
        overrides=config.get("projects", {}),  # type: ignore[arg-type]
        config_dir=base,
    )
    title = str(config.get("title", title))
    tagline = str(config.get("tagline", tagline))
    footer = str(config.get("footer", ""))
    source_url = str(config.get("source_url", ""))
    source_label = str(config.get("source_label", "Sources"))
    dark_diagrams = _dark_diagram_options(config)
    logo_source = (base / str(config["logo"])).resolve() if config.get("logo") else None
    if logo_source is not None and (
        not logo_source.is_file() or logo_source.suffix.lower() not in {".svg", ".png", ".webp", ".jpg", ".jpeg"}
    ):
        raise ValueError(f"Logo must be an SVG, PNG, WebP or JPEG file: {logo_source}")
    custom_css = (base / str(config["stylesheet"])).read_text(encoding="utf-8") if config.get("stylesheet") else ""

    output = Path(output_dir).expanduser().resolve()
    _prepare_output(output)
    static = output / "_static"
    static.mkdir(parents=True, exist_ok=True)
    for css in ("hub.css", "hub-book.css"):
        (static / css).write_text(_read_template(css) + "\n" + custom_css, encoding="utf-8")
    shutil.copyfile(_TEMPLATE_DIR / "pytexmd-reading.css", static / "pytexmd-reading.css")
    shutil.copyfile(_TEMPLATE_DIR / "pytexmd-navigation.js", static / "pytexmd-navigation.js")
    shutil.copyfile(_TEMPLATE_DIR / "hub-theme-init.js", static / "hub-theme-init.js")
    shutil.copyfile(_TEMPLATE_DIR / "seasonal-theme.css", static / "seasonal-theme.css")
    logo = None
    if logo_source is not None:
        logo = static / f"hub-logo{logo_source.suffix.lower()}"
        if logo_source != logo:
            shutil.copyfile(logo_source, logo)
    (static / "hub-book.js").write_text(_read_template("hub-book.js"), encoding="utf-8")
    (static / "hub.js").write_text(_read_template("hub.js"), encoding="utf-8")
    for asset in _TEMPLATE_DIR.glob("pytexmd-lists.*"):
        shutil.copyfile(asset, static / asset.name)
    for asset in _TEMPLATE_DIR.glob("christmas-*"):
        shutil.copyfile(asset, static / asset.name)
    for asset in _TEMPLATE_DIR.glob("season-*.png"):
        shutil.copyfile(asset, static / asset.name)

    entries = []
    manifest_projects = []
    for index, project in enumerate(projects):
        _copy_book(
            project,
            output / "books" / project.slug,
            output,
            title,
            source_url=source_url,
            source_label=source_label,
            logo=logo,
            dark_diagrams=dark_diagrams,
        )
        pdf_href = None
        if project.pdf is not None:
            if project.pdf.is_file() and project.pdf.suffix.lower() == ".pdf":
                pdf_dir = output / "pdfs"
                pdf_dir.mkdir(parents=True, exist_ok=True)
                pdf_destination = pdf_dir / f"{project.slug}.pdf"
                shutil.copy2(project.pdf, pdf_destination)
                pdf_href = f"pdfs/{project.slug}.pdf"
            else:
                print(f"warning: PDF not found for {project.title}: {project.pdf}", file=sys.stderr)
        entries.append(_render_entry(project, index, pdf_href))
        manifest_projects.append({"slug": project.slug, "title": project.title})

    source_link = ""
    source_action = ""
    nav_source = ""
    if source_url:
        escaped_source_url = html.escape(source_url, quote=True)
        escaped_source_label = html.escape(source_label)
        source_link = f'<p><a href="{escaped_source_url}">{escaped_source_label}</a></p>'
        source_action = f'<a class="button button-secondary" href="{escaped_source_url}">{escaped_source_label}</a>'
        nav_source = f'<a href="{escaped_source_url}">{escaped_source_label}</a>'
    collection_label = f"{len(projects)} book" + ("" if len(projects) == 1 else "s")
    copy = {
        "XXHEROEYEBROWXX": config.get("hero_eyebrow", f"{collection_label} · Open mathematical library"),
        "XXHEROMARKXX": config.get("hero_mark", "∑"),
        "XXBROWSELABELXX": config.get("browse_label", "Browse the collection"),
        "XXCOLLECTIONKICKERXX": config.get("collection_kicker", "Collection"),
        "XXCOLLECTIONTITLEXX": config.get("collection_title", "Explore the books"),
        "XXCOLLECTIONDESCRIPTIONXX": config.get("collection_description",
                                                   "Read each book online with its original mathematical notation, navigation, and figures."),
    }
    page = (
        _read_template("hub_index.html")
        .replace("XXTITLEXX", html.escape(title))
        .replace("XXTAGLINEXX", html.escape(tagline))
        .replace("XXLOGOXX", _logo(_relative_url(logo, output)) if logo is not None else "")
        .replace("XXPROJECTSXX", "\n".join(entries))
        .replace("XXFOOTERXX", (html.escape(footer) + "<br>" if footer else "") + FOOTER_CREDIT)
        .replace("XXSOURCELINKXX", source_link)
        .replace("XXSOURCEACTIONXX", source_action)
        .replace("XXNAVSOURCEXX", nav_source)
    )
    for placeholder, value in copy.items():
        page = page.replace(placeholder, html.escape(str(value)))
    index_path = output / "index.html"
    index_path.write_text(page, encoding="utf-8")
    (output / _OUTPUT_MARKER).write_text(
        json.dumps({"generator": "pytexmd-hub", "version": 1, "projects": manifest_projects}, indent=2),
        encoding="utf-8",
    )
    return index_path
