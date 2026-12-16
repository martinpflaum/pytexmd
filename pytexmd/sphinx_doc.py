"""Create and build the Sphinx project used by pytexmd."""

import ast
import os
import re
import shutil
import time
from pathlib import Path
from pprint import pformat
from typing import Optional

from sphinx.cmd.build import main as sphinx_build
from sphinx.cmd.quickstart import main as sphinx_quickstart

from .config import DEFAULT_MATHJAX_MACROS
_MATHJAX_TAGS_MARKER = "# PyTeXmd manual equation tags"


def _ensure_mathjax_manual_tags(source_dir: str | Path) -> None:
    """Enable manual ``\\tag`` rendering in older generated configurations."""
    config_path = Path(source_dir) / "conf.py"
    content = config_path.read_text(encoding="utf-8")
    if _MATHJAX_TAGS_MARKER in content:
        return
    try:
        tree = ast.parse(content)
        assignment = next(
            node
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "mathjax3_config"
                for target in node.targets
            )
        )
        config = ast.literal_eval(assignment.value)
    except (StopIteration, SyntaxError, ValueError):
        return
    if "tags" in config.get("tex", {}):
        return
    config_path.write_text(
        content.rstrip()
        + "\n\n"
        + _MATHJAX_TAGS_MARKER
        + '\nmathjax3_config.setdefault("tex", {})["tags"] = "ams"\n',
        encoding="utf-8",
    )


def load_config_template() -> str:
    """Load the Sphinx configuration template."""
    template_path = Path(__file__).parent / "templates" / "conf.txt"
    with open(template_path, "r", encoding="utf-8") as file:
        return file.read()


def standalone_tikz_preamble(source: str) -> tuple[str, str]:
    """Transfer a small, known-safe subset of standalone settings."""
    from .filter.extended import argument, protect_literals

    source, _ = protect_literals(source, render=False)
    preamble = re.sub(r"(?m)(?<!\\)%[^\n]*", "", source.partition(r"\begin{document}")[0])
    cls = re.search(r"\\documentclass\s*(?:\[([^\]]*)\]\s*)?\{standalone\}", preamble)
    if not cls:
        return "", ""
    sizes = re.findall(r"(?:^|,)\s*(10pt|11pt|12pt)\s*(?=,|$)", cls.group(1) or "")
    size = sizes[0] if len(sizes) == 1 else "10pt" if not sizes else ""
    result = []
    allowed = {"helvet": {"", "scaled"}, "fontenc": {"T1"},
               "sansmath": {"", "eulergreek"}, "tikz-3dplot": {""}}
    for match in re.finditer(r"\\usepackage\s*(?:\[([^\]]*)\]\s*)?\{([^{}]*)\}", preamble):
        options = (match.group(1) or "").strip()
        for package in (name.strip() for name in match.group(2).split(",")):
            if package in allowed and options in allowed[package]:
                result.append(r"\usepackage" + ("[" + options + "]" if options else "") + "{" + package + "}")
    for match in re.finditer(r"\\definecolor(?![A-Za-z])", preamble):
        try:
            name, rest = argument(preamble[match.end():])
            model, rest = argument(rest)
            value, rest = argument(rest)
        except ValueError:
            continue
        result.append(r"\definecolor{" + name + "}{" + model + "}{" + value + "}")
    if re.search(r"\\renewcommand\s*\{?\\familydefault\}?\s*\{\s*\\sfdefault\s*\}", preamble):
        result.append(r"\renewcommand\familydefault{\sfdefault}")
    return size, "\n".join(result)


def create_config_file(
    output_dir: str,
    project_name: str,
    author: str,
    version: str,
    bib_filenames: list = None,
    mathjax_macros: dict = None,
    bibtex_reference_style: str = "label",
    tikz_source_preamble: str = "",
    tikz_source_size: str = "",
    tikz_additional_files: list = None,
) -> None:
    """Create the Sphinx ``conf.py`` in the source directory."""
    try:
        source_dir = Path(output_dir) / "source"
        source_dir.mkdir(parents=True, exist_ok=True)
        config_path = source_dir / "conf.py"

        config_content = (
            load_config_template()
            .replace("XXPROJECTXX", repr(project_name))
            .replace("XXAUTHORSXX", repr(author))
            .replace("XXRELEASEXX", repr(version))
            .replace("XXBIBTEXREFERENCESTYLEXX", repr(bibtex_reference_style))
            .replace("XXTIKZSOURCEPREAMBLEXX", repr(tikz_source_preamble))
            .replace("XXTIKZSOURCESIZEXX", repr(tikz_source_size))
            .replace("XXTIKZADDITIONALFILESXX", repr(tikz_additional_files or []))
            .replace("XXREADINGTHEMEXX", "\n".join(
                f"{key} = {value!r}" for key, value in sphinx_theme_config().items()
            ))
            .replace(
                "XXMATHJAXMACROSXX",
                pformat(
                    mathjax_macros
                    if mathjax_macros is not None
                    else DEFAULT_MATHJAX_MACROS,
                    sort_dicts=False,
                ),
            )
        )

        bib_list = bib_filenames if bib_filenames is not None else ["references.bib"]
        config_content = config_content.replace(
            "bibtex_bibfiles = ['references.bib']",
            f"bibtex_bibfiles = {bib_list!r}",
        )

        with open(config_path, "w", encoding="utf-8") as file:
            file.write(config_content)
        static_dir = source_dir / "_static"
        static_dir.mkdir(exist_ok=True)
        for asset in sphinx_theme_assets():
            shutil.copyfile(asset, static_dir / asset.name)

        print(f"Configuration file created at {config_path}")
    except Exception as exc:
        print(f"An error occurred while creating the configuration file: {exc}")


def sphinx_theme_assets():
    templates = Path(__file__).parent / "templates"
    return (templates / "pytexmd.css", templates / "pytexmd-reading.css", templates / "pytexmd-theme.js",
            *templates.glob("pytexmd-lists.*"), *templates.glob("christmas-*"))


def sphinx_theme_config(*, preview_seasons=False):
    """Return the shared reader theme settings for a Sphinx configuration."""
    theme_script = ("pytexmd-theme.js", {"data-preview-seasons": "true"}) if preview_seasons else "pytexmd-theme.js"
    return {
        "html_theme": "furo",
        "html_show_copyright": False,
        "html_css_files": ["pytexmd.css"],
        "html_js_files": [theme_script, ("pytexmd-lists.js", {"defer": "defer"})],
    }


def create_sphinx_documentation(
    output_dir: str,
    project_name: str = "My Project",
    author: str = "Author",
    version: str = "1.0",
) -> None:
    """Create a Sphinx documentation structure with source and build folders."""
    if os.path.exists(output_dir) and os.path.exists(
        os.path.join(output_dir, "Makefile")
    ):
        print(f"Sphinx documentation already exists at {output_dir}. Skipping creation.")
        return

    output_dir = os.path.abspath(output_dir)
    sphinx_quickstart(
        [
            output_dir,
            "--release",
            version,
            "--sep",
            "--project",
            project_name,
            "--author",
            author,
            "--makefile",
            "--batchfile",
            "--language",
            "en",
        ]
    )

    print("waiting 0.5 seconds to let the file system catch up")
    time.sleep(0.5)

    try:
        index_rst_path = Path(output_dir) / "source" / "index.rst"
        if index_rst_path.exists():
            index_rst_path.unlink()
            print(f"Deleted auto-generated index.rst file at {index_rst_path}")
    except Exception as exc:
        print(f"Warning: Could not delete index.rst: {exc}")

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    create_config_file(output_dir, project_name, author, version)


def make_html(output_dir: str, raise_on_error: bool = False) -> Optional[Path]:
    """Build the Sphinx documentation to HTML format."""
    try:
        source_dir = os.path.join(output_dir, "source")
        build_dir = os.path.join(output_dir, "build")
        _ensure_mathjax_manual_tags(source_dir)
        result = sphinx_build(["-M", "html", source_dir, build_dir])
        if result != 0:
            raise RuntimeError(f"Sphinx HTML build failed with exit code {result}")
        print(f"Sphinx documentation built successfully at {build_dir}")
        return Path(build_dir) / "html"
    except Exception as exc:
        print(f"An error occurred while building the documentation: {exc}")
        if raise_on_error:
            raise
        return None
