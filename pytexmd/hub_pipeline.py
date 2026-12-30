"""Build a static hub from versioned LaTeX Git repositories."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from .config import DEFAULT_MATHJAX_MACROS
from .core import process_file
from .hub import _IMG_TAG_RE, _img_attributes, generate_hub
from .audit import check_html
from .auxiliary import MODES
from .sphinx_doc import make_html


def _version(value, field):
    if type(value) not in (str, int) or not str(value).strip():
        raise ValueError(f"{field} must be a nonempty string or integer")
    return value


def _checkout_file(root, name, field):
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        raise ValueError(f"{field} must be a path relative to the repository")
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"{field} is missing or outside the repository: {name}")
    return path


def _clone_repository(source, ref, checkout, config_dir, *, submodules=False):
    local = config_dir / source
    clone = ["git", "clone", "--no-checkout"]
    if local.is_dir():
        clone.append("--local")
        source = local.resolve().as_posix()
    subprocess.run([*clone, "--", source, checkout.as_posix()], check=True)
    git = ["git", "-C", str(checkout)]
    remote_ref = f"refs/remotes/origin/{ref}"
    if subprocess.run([*git, "show-ref", "--verify", "--quiet", remote_ref]).returncode == 0:
        ref = remote_ref
    subprocess.run([*git, "checkout", "--detach", ref], check=True)
    if submodules:
        subprocess.run([*git, "submodule", "update", "--init", "--recursive"], check=True)


def _search_entries(value, field):
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list of paths or Git repositories")
    for entry in value:
        if isinstance(entry, str) and entry.strip():
            continue
        if isinstance(entry, dict):
            source, ref, paths = entry.get("repository"), entry.get("ref", "HEAD"), entry.get("paths")
            if (isinstance(source, str) and source.strip() and not source.startswith("-")
                    and isinstance(ref, str) and ref.strip() and not ref.startswith("-")
                    and isinstance(paths, list) and paths
                    and all(isinstance(path, str) and path.strip() and not Path(path).is_absolute() for path in paths)):
                continue
        raise ValueError(f"{field} entries must be paths or objects with repository and relative paths")
    return value


def _source_dependencies(value, field):
    if not isinstance(value, dict):
        raise ValueError(f"{field} must map sibling checkout names to repositories")
    for name, dependency in value.items():
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name)
                or name.casefold() in {"checkout", "sphinx"}
                or not isinstance(dependency, dict)):
            raise ValueError(f"Invalid sibling checkout {name!r} in {field}")
        for key in ("repository", "ref"):
            setting = dependency.get(key, "HEAD" if key == "ref" else None)
            if not isinstance(setting, str) or not setting.strip() or setting.startswith("-"):
                raise ValueError(f"{field}.{name}.{key} must be a nonempty string")
    if len({name.casefold() for name in value}) != len(value):
        raise ValueError(f"{field} has duplicate sibling checkout names")
    return value


def _search_directories(entries, config_dir, work, clones):
    directories = []
    for entry in entries:
        if isinstance(entry, str):
            paths = [(config_dir / entry).resolve()]
        else:
            key = (entry["repository"], entry.get("ref", "HEAD"))
            if key not in clones:
                checkout = work / f"dependency-{len(clones)}"
                _clone_repository(*key, checkout, config_dir)
                clones[key] = checkout.resolve()
            checkout = clones[key]
            paths = [(checkout / path).resolve() for path in entry["paths"]]
            if any(not path.is_relative_to(checkout) for path in paths):
                raise ValueError("A LaTeX search directory is outside its dependency repository")
        for path in paths:
            if not path.is_dir():
                raise ValueError(f"LaTeX search directory not found: {path}")
            if path not in directories:
                directories.append(path)
    return directories


@contextmanager
def _tex_environment(checkout, book_folder, search_paths):
    if not search_paths:
        yield
        return
    directories = [".", str(book_folder)]
    for folder in (checkout, *search_paths):
        for root, children, _ in os.walk(folder):
            children[:] = sorted(child for child in children if child != ".git")
            if root not in directories:
                directories.append(root)
    previous = {name: os.environ.get(name) for name in ("TEXINPUTS", "BIBINPUTS")}
    try:
        for name, value in previous.items():
            # The trailing empty component keeps TeX's distribution defaults.
            os.environ[name] = os.pathsep.join([*directories, value or "", ""])
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _check_tikz(book_id, html_dir):
    """Reject source fallbacks and missing TikZ images before publishing a book."""
    failures = []
    count = 0
    for page in sorted(html_dir.rglob("*.html")):
        source = page.read_text(encoding="utf-8")
        for _ in re.finditer(r'<(?:div|code)\b[^>]*\bclass="[^"]*\btikz-fallback\b[^"]*"', source):
            failures.append(f"{page.relative_to(html_dir)}: TikZ source fallback")
        for tag in _IMG_TAG_RE.finditer(source):
            attrs = _img_attributes(tag.group())
            src = attrs.get("src", "")
            if attrs.get("alt") != "Figure made with TikZ" and not Path(src).name.startswith("tikz-"):
                continue
            image = page.parent / unquote(src)
            if not image.is_file() or image.stat().st_size == 0:
                failures.append(f"{page.relative_to(html_dir)}: missing or empty TikZ image {src!r}")
            else:
                count += 1
    if failures:
        raise RuntimeError(f"TikZ rendering failed for {book_id}:\n" + "\n".join(failures))
    print(f"Verified {count} TikZ images for {book_id}", flush=True)


def _revision(folder):
    return subprocess.check_output(["git", "-C", str(folder), "rev-parse", "HEAD"],
                                   text=True).strip()


def _build_book(book_id, book, hub_version, cache, config_dir, search_entries, resolve_search_paths, *, require_tikz=False):
    book_version = book["version"]
    from importlib.metadata import version
    versions = [hub_version, book_version, {
        "pytexmd": version("pytexmd"),
        "aux_mode": book["aux_mode"],
        "source_encoding": book.get("source_encoding", "utf-8"),
        "latex_numbering": book.get("latex_numbering", True),
        "single_page": book.get("single_page", False),
        "pdf_aux_file": book.get("pdf_aux_file"),
        "appendix_counter_formats": book.get("appendix_counter_formats", {}),
    }]
    if search_entries:
        versions.append(search_entries)
    dependencies = book.get("source_dependencies", {})
    if dependencies:
        versions.append(dependencies)
    key = hashlib.sha256(json.dumps(versions, sort_keys=True).encode()).hexdigest()
    target = cache / book_id / key / book_id
    ready = target / "build" / "html" / "index.html"
    if ready.is_file():
        if require_tikz:
            _check_tikz(book_id, ready.parent)
        print(f"Reuse {book_id} (version {book_version})", flush=True)
        return target

    print(f"Build {book_id} (version {book_version})", flush=True)
    with TemporaryDirectory(dir=cache) as directory:
        work = Path(directory).resolve()
        checkout = work / "checkout"
        _clone_repository(book["repository"], book.get("ref", "HEAD"), checkout, config_dir,
                          submodules=book.get("submodules", False))
        for name, dependency in dependencies.items():
            _clone_repository(dependency["repository"], dependency.get("ref", "HEAD"), work / name, config_dir)
        tex = _checkout_file(checkout, book["main_tex"], f"{book_id}.main_tex")
        sphinx = work / "sphinx"
        search_paths = resolve_search_paths(search_entries)
        with _tex_environment(checkout, tex.parent, search_paths):
            process_file(
                str(tex), str(sphinx),
                project_name=book.get("title", book_id),
                author=book.get("author", book.get("authors", "")),
                version=str(book_version),
                depth=book.get("depth", 3),
                mathjax_macros={**DEFAULT_MATHJAX_MACROS, **book.get("mathjax_macros", {})},
                latex_numbering=book.get("latex_numbering", True),
                aux_mode=book["aux_mode"],
                source_encoding=book.get("source_encoding", "utf-8"),
                single_page=book.get("single_page", False),
                latex_search_paths=search_paths,
                pdf_aux_file=_checkout_file(checkout, book["pdf_aux_file"], f"{book_id}.pdf_aux_file")
                if book.get("pdf_aux_file") else None,
                appendix_counter_formats=book.get("appendix_counter_formats"),
            )
            built = make_html(str(sphinx), raise_on_error=True)
        if not (built / "index.html").is_file() or not (built / "_static").is_dir():
            raise RuntimeError(f"Sphinx did not produce a complete HTML site for {book_id}")
        if require_tikz:
            _check_tikz(book_id, built)
        failures = check_html(built)
        if failures:
            raise RuntimeError(f"HTML validation failed for {book_id}:\n" + "\n".join(failures))

        # Publish only a completed entry. The cache excludes clones and Sphinx doctrees.
        staged = work / book_id
        (staged / "build").mkdir(parents=True)
        shutil.move(str(built), staged / "build" / "html")
        shutil.copyfile(sphinx / "conversion-report.json", staged / "conversion-report.json")
        if (sphinx / "sphinx-warnings.log").exists():
            shutil.copyfile(sphinx / "sphinx-warnings.log", staged / "sphinx-warnings.log")
        manifest = {"revision": _revision(checkout), "pytexmd": version("pytexmd"),
                    "dependencies": {name: _revision(work / name) for name in dependencies},
                    "search_paths": [{"paths": entry["paths"], "revision": _revision(path)}
                                     if isinstance(entry, dict) else {"path": str(entry)}
                                     for entry in search_entries
                                     for path in resolve_search_paths([entry])[:1]]}
        (staged / "build-inputs.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
        if book.get("repository_pdf"):
            pdf = _checkout_file(checkout, book["repository_pdf"], f"{book_id}.repository_pdf")
            shutil.copyfile(pdf, staged / "book.pdf")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            staged.rename(target)
        except OSError:
            if not ready.is_file():
                raise
    return target


def build_hub(config_path, output, cache_dir):
    """Build changed books and assemble the hub from their cached HTML."""
    config_path = Path(config_path).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("The pipeline config must be a JSON object")
    hub = config.get("hub")
    if not isinstance(hub, dict):
        raise ValueError("hub must be a JSON object")
    hub_version = _version(hub.get("version"), "hub.version")
    require_tikz = hub.get("require_tikz", False)
    if not isinstance(require_tikz, bool):
        raise ValueError("hub.require_tikz must be true or false")
    books = config.get("repositories")
    if not isinstance(books, dict) or not books:
        raise ValueError("repositories must be a nonempty JSON object")
    shared = _search_entries(config.get("latex_search_paths", []), "latex_search_paths")
    book_paths = {}
    for book_id, book in books.items():
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", book_id) or not isinstance(book, dict):
            raise ValueError(f"Invalid repository entry: {book_id}")
        _version(book.get("version"), f"{book_id}.version")
        for field in ("repository", "main_tex", "ref"):
            value = book.get(field, "HEAD" if field == "ref" else None)
            if not isinstance(value, str) or not value.strip() or value.startswith("-"):
                raise ValueError(f"{book_id}.{field} must be a nonempty string")
        if not isinstance(book.get("mathjax_macros", {}), dict):
            raise ValueError(f"{book_id}.mathjax_macros must be a JSON object")
        if not isinstance(book.get("latex_numbering", True), bool):
            raise ValueError(f"{book_id}.latex_numbering must be true or false")
        mode = book.setdefault("aux_mode", hub.get("aux_mode", "off"))
        if mode not in MODES or (mode != "off" and
                                 ("pdf_aux_file" in book or not book.get("latex_numbering", True))):
            raise ValueError(f"Invalid {book_id}.aux_mode or incompatible numbering configuration")
        if not isinstance(book.get("single_page", False), bool):
            raise ValueError(f"{book_id}.single_page must be true or false")
        if "pdf_aux_file" in book and (not book.get("latex_numbering", True)
                                       or not isinstance(book["pdf_aux_file"], str)
                                       or not book["pdf_aux_file"].strip()):
            raise ValueError(f"{book_id}.pdf_aux_file requires a filename and LaTeX numbering")
        formats = book.get("appendix_counter_formats", {})
        if not isinstance(formats, dict) or any(
            not re.fullmatch(r"[A-Za-z]+", key) or not isinstance(value, str) or not value.strip()
            for key, value in formats.items()
        ):
            raise ValueError(f"{book_id}.appendix_counter_formats must map counters to format strings")
        book_paths[book_id] = _search_entries(book.get("latex_search_paths", []), f"{book_id}.latex_search_paths")
        _source_dependencies(book.get("source_dependencies", {}), f"{book_id}.source_dependencies")

    cache = Path(cache_dir).resolve()
    output = Path(output).resolve()
    if cache.is_relative_to(output) or output.is_relative_to(cache):
        raise ValueError("The book cache and website output must be separate directories")
    if output.is_dir() and any(output.iterdir()) and not (output / ".pytexmd-hub.json").is_file():
        raise ValueError(f"Not a generated PyTeXmd hub: {output}")
    cache.mkdir(parents=True, exist_ok=True)
    inputs = []
    projects = {}
    with TemporaryDirectory(dir=cache) as directory:
        clones = {}

        def resolve_search_paths(entries):
            return _search_directories(entries, config_path.parent, Path(directory).resolve(), clones)

        for order, (book_id, book) in enumerate(books.items()):
            project = _build_book(book_id, book, hub_version, cache, config_path.parent,
                                  [*book_paths[book_id], *shared], resolve_search_paths,
                                  require_tikz=require_tikz)
            inputs.append(project)
            metadata = {**book, "title": book.get("title", book_id), "order": book.get("order", order)}
            if book.get("repository_pdf"):
                metadata["pdf"] = str(project / "book.pdf")
            projects[book_id] = metadata
    hub_config = {"dark_diagrams": {"enabled": True}, **hub, "projects": projects}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as directory:
        work = Path(directory)
        staged = work / "site"
        if output.exists():
            def keep_unmanaged(folder, names):
                return {"books", "pdfs"} if Path(folder) == output else set()

            shutil.copytree(output, staged, ignore=keep_unmanaged)
        generate_hub(inputs, staged, config=hub_config, config_dir=config_path.parent)
        failures = check_html(staged)
        if failures:
            raise RuntimeError("Hub validation failed:\n" + "\n".join(failures))
        backup = work / "previous"
        if output.exists():
            output.rename(backup)
        try:
            staged.rename(output)
        except OSError:
            if backup.exists():
                backup.rename(output)
            raise
    return output / "index.html"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--output", type=Path, default=Path("public"))
    parser.add_argument("--cache", type=Path, default=Path(".pytexmd-cache"))
    args = parser.parse_args()
    try:
        index = build_hub(args.config, args.output, args.cache)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"pytexmd-hub-build: {exc}\n")
    print(f"Static website generated at: {index}")


if __name__ == "__main__":
    main()
