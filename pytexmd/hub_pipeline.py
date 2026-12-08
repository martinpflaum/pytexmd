"""Build a static hub from versioned LaTeX Git repositories."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .config import DEFAULT_MATHJAX_MACROS
from .core import process_file
from .hub import generate_hub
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


def _build_book(book_id, book, hub_version, cache, config_dir):
    book_version = book["version"]
    key = hashlib.sha256(json.dumps([hub_version, book_version]).encode()).hexdigest()
    target = cache / book_id / key / book_id
    ready = target / "build" / "html" / "index.html"
    if ready.is_file():
        print(f"Reuse {book_id} (version {book_version})", flush=True)
        return target

    print(f"Build {book_id} (version {book_version})", flush=True)
    with TemporaryDirectory(dir=cache) as directory:
        work = Path(directory).resolve()
        checkout = work / "checkout"
        repository = book["repository"]
        local = config_dir / repository
        clone = ["git", "clone", "--no-checkout"]
        if local.is_dir():
            clone.append("--local")
            repository = local.resolve().as_posix()
        subprocess.run([*clone, "--", repository, checkout.as_posix()], check=True)
        git = ["git", "-C", str(checkout)]
        ref = book.get("ref", "HEAD")
        # A non-default branch is present as a remote-tracking ref after clone.
        remote_ref = f"refs/remotes/origin/{ref}"
        if subprocess.run([*git, "show-ref", "--verify", "--quiet", remote_ref]).returncode == 0:
            ref = remote_ref
        subprocess.run([*git, "checkout", "--detach", ref], check=True)
        if book.get("submodules", False):
            subprocess.run([*git, "submodule", "update", "--init", "--recursive"], check=True)
        tex = _checkout_file(checkout, book["main_tex"], f"{book_id}.main_tex")
        sphinx = work / "sphinx"
        process_file(
            str(tex), str(sphinx),
            project_name=book.get("title", book_id),
            author=book.get("author", book.get("authors", "")),
            version=str(book_version),
            depth=book.get("depth", 3),
            mathjax_macros={**DEFAULT_MATHJAX_MACROS, **book.get("mathjax_macros", {})},
            latex_numbering=book.get("latex_numbering", False),
        )
        built = make_html(str(sphinx), raise_on_error=True)
        if not (built / "index.html").is_file() or not (built / "_static").is_dir():
            raise RuntimeError(f"Sphinx did not produce a complete HTML site for {book_id}")

        # Publish only a completed entry. The cache excludes clones and Sphinx doctrees.
        staged = work / book_id
        (staged / "build").mkdir(parents=True)
        shutil.move(str(built), staged / "build" / "html")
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
    books = config.get("repositories")
    if not isinstance(books, dict) or not books:
        raise ValueError("repositories must be a nonempty JSON object")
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

    cache = Path(cache_dir).resolve()
    output = Path(output).resolve()
    if cache.is_relative_to(output) or output.is_relative_to(cache):
        raise ValueError("The book cache and website output must be separate directories")
    if output.is_dir() and any(output.iterdir()) and not (output / ".pytexmd-hub.json").is_file():
        raise ValueError(f"Not a generated PyTeXmd hub: {output}")
    cache.mkdir(parents=True, exist_ok=True)
    inputs = []
    projects = {}
    for order, (book_id, book) in enumerate(books.items()):
        project = _build_book(book_id, book, hub_version, cache, config_path.parent)
        inputs.append(project)
        metadata = {**book, "title": book.get("title", book_id), "order": book.get("order", order)}
        if book.get("repository_pdf"):
            metadata["pdf"] = str(project / "book.pdf")
        projects[book_id] = metadata
    return generate_hub(inputs, output, config={**hub, "projects": projects}, config_dir=config_path.parent)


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
