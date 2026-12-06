"""Combine existing Sphinx HTML builds into a deployable static website."""

from __future__ import annotations

import ast
import html
import json
import os
import re
import shutil
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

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
    css_href: str,
    script_href: str,
    hub_title: str,
    book_title: str,
    source_url: str = "",
    source_label: str = "Sources",
) -> str:
    """Add a hub bar to a built Sphinx page, replacing a Furo announcement."""
    # Current PyTeXmd/Furo builds may already have an announcement pointing at
    # a different output layout. Replace it instead of displaying two bars.
    source = re.sub(
        r'\s*<div class="announcement">\s*<aside class="announcement-content">.*?</aside>\s*</div>',
        "",
        source,
        count=1,
        flags=re.DOTALL,
    )
    has_page_toc = not re.search(r'toc-header-icon no-toc', source)
    # Furo has a separate mobile title bar. Its useful controls are retained in
    # the hub bar so readers never see two stacked title bars.
    source = re.sub(r'\s*<header class="mobile-header">.*?</header>', "", source, count=1, flags=re.DOTALL)
    source = re.sub(r'<nav class="pytexmd-hub-nav".*?</nav>', "", source, count=1, flags=re.DOTALL)
    source = re.sub(r'<link rel="stylesheet" href="[^"]*/hub-book\.css">\s*', "", source, count=1)
    stylesheet = f'<link rel="stylesheet" href="{html.escape(css_href, quote=True)}">'
    script = f'<script src="{html.escape(script_href, quote=True)}" defer></script>'
    escaped_hub_href = html.escape(hub_href, quote=True)
    toc_control = ""
    if has_page_toc:
        toc_control = (
            '<label class="pytexmd-hub-toc" for="__toc" aria-label="Toggle page contents">'
            '<span class="icon"><svg><use href="#svg-toc"></use></svg></span></label>'
        )
    source_link = ""
    if source_url:
        source_link = (
            f'<a class="pytexmd-hub-source" href="{html.escape(source_url, quote=True)}">'
            f'{html.escape(source_label)}</a>'
        )
    navigation = (
        '<nav class="pytexmd-hub-nav" aria-label="Library navigation">'
        '<div class="pytexmd-hub-inner">'
        '<label class="pytexmd-hub-menu" for="__navigation" aria-label="Toggle book navigation">'
        '<span class="icon"><svg><use href="#svg-menu"></use></svg></span></label>'
        f'<a class="pytexmd-hub-home" href="{escaped_hub_href}">{html.escape(hub_title)}</a>'
        f'<span class="pytexmd-hub-book">{html.escape(book_title)}</span>'
        '<span class="pytexmd-hub-links">'
        f'<a class="pytexmd-hub-index" href="{escaped_hub_href}#books">Books</a>'
        + source_link
        + '</span>'
        + toc_control
        + '<button class="pytexmd-hub-theme-toggle" type="button" data-book-theme-toggle '
        'aria-label="Change color theme">Theme: <span data-theme-label>Auto</span></button>'
        '</div></nav>'
    )
    head = re.search(r"</head\s*>", source, flags=re.IGNORECASE)
    if head:
        source = source[:head.start()] + stylesheet + "\n" + script + "\n" + source[head.start():]
    body = re.search(r"<body(?:\s[^>]*)?>", source, flags=re.IGNORECASE)
    if body:
        source = source[:body.end()] + "\n" + navigation + source[body.end():]
    return source


def _copy_book(
    project: SphinxProject,
    destination: Path,
    output: Path,
    hub_title: str,
    source_url: str = "",
    source_label: str = "Sources",
) -> None:
    shutil.copytree(project.html_dir, destination)
    css_path = output / "_static" / "hub-book.css"
    script_path = output / "_static" / "hub-book.js"
    for page in destination.rglob("*.html"):
        try:
            source = page.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(f"warning: could not add hub navigation to {page}: {exc}", file=sys.stderr)
            continue
        updated = _inject_book_chrome(
            source,
            hub_href=_relative_url(output / "index.html", page.parent),
            css_href=_relative_url(css_path, page.parent),
            script_href=_relative_url(script_path, page.parent),
            hub_title=hub_title,
            book_title=project.title,
            source_url=source_url,
            source_label=source_label,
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
    footer = str(config.get("footer", "Generated from existing Sphinx projects with PyTeXmd."))
    source_url = str(config.get("source_url", ""))
    source_label = str(config.get("source_label", "Sources"))

    output = Path(output_dir).expanduser().resolve()
    _prepare_output(output)
    static = output / "_static"
    static.mkdir(parents=True, exist_ok=True)
    (static / "hub.css").write_text(_read_template("hub.css"), encoding="utf-8")
    (static / "hub-book.css").write_text(_read_template("hub-book.css"), encoding="utf-8")
    (static / "hub-book.js").write_text(_read_template("hub-book.js"), encoding="utf-8")
    (static / "hub.js").write_text(_read_template("hub.js"), encoding="utf-8")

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
    page = (
        _read_template("hub_index.html")
        .replace("XXTITLEXX", html.escape(title))
        .replace("XXTAGLINEXX", html.escape(tagline))
        .replace("XXCOLLECTIONLABELXX", collection_label)
        .replace("XXPROJECTSXX", "\n".join(entries))
        .replace("XXFOOTERXX", html.escape(footer))
        .replace("XXSOURCELINKXX", source_link)
        .replace("XXSOURCEACTIONXX", source_action)
        .replace("XXNAVSOURCEXX", nav_source)
    )
    index_path = output / "index.html"
    index_path.write_text(page, encoding="utf-8")
    (output / _OUTPUT_MARKER).write_text(
        json.dumps({"generator": "pytexmd-hub", "version": 1, "projects": manifest_projects}, indent=2),
        encoding="utf-8",
    )
    return index_path
