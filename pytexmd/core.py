"""Core utilities for processing LaTeX files and generating documentation.

This module provides the main entry point for converting LaTeX files to Markdown and generating Sphinx documentation.
"""

__all__ = ["process_file"]

import os
import json
import re
from pathlib import Path
from pybtex.database.input.bibtex import Parser as BibtexParser, PybtexSyntaxError, UndefinedMacro
from pybtex.exceptions import PybtexError
from .filter import process_string
from .file_loader import load_tex_file, convert_bbl_to_bib
from .sphinx_doc import create_sphinx_documentation, make_html, create_config_file
from .filter.splitting import split_rename


def _update_generated_pages(output_folder, sections, include_bibliography):
    """Remove obsolete converter pages without removing hand-written sources."""
    output = Path(output_folder).resolve()
    source = output / "source"
    manifest = output / ".pytexmd-generated.json"
    try:
        previous = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(previous, list) or not all(isinstance(name, str) for name in previous):
            raise ValueError("Invalid generated-page manifest")
    except (OSError, ValueError):
        # Older outputs have no manifest. Our section markers identify pages
        # authored by the converter, including names changed by macro fixes.
        previous = [page.name for page in source.glob("*.md")
                    if "<!-- XXSEC_DEF_SPLITTERXX" in page.read_text(encoding="utf-8")]
    current = set()

    def collect(section):
        if "filename" in section:
            current.add(section["filename"] + ".md")
        for child in section.get("children", []):
            collect(child)

    collect(sections)
    if include_bibliography:
        current.add("references.md")
    for name in set(previous) - current:
        if not isinstance(name, str) or Path(name).name != name or not name.endswith(".md"):
            continue
        for directory, filename in (
            (source, name),
            (output / "build/html", Path(name).stem + ".html"),
            (output / "build/html/_sources", name + ".txt"),
        ):
            target = directory / filename
            if target.resolve().parent == directory.resolve() and target.is_file():
                target.unlink()
    temporary = manifest.with_suffix(".tmp")
    temporary.write_text(json.dumps(sorted(current), indent=2), encoding="utf-8")
    temporary.replace(manifest)

def process_file(
    input_file: str,
    output_folder: str,
    depth: int = 3,
    output_suffix: str = ".md",
    project_name: str = "My Project",
    author: str = "Author",
    version: str = "1.0",
    mathjax_macros: dict = None,
    *,
    latex_numbering: bool = False,
    single_page: bool = False,
    external_label_file=None,
    pdf_aux_file=None,
    aux_mode: str = "off",
    appendix_counter_formats=None,
    external_url_template=None,
    allow_pdf_tex_compile: bool = False,
    latex_search_paths=(),
    source_encoding: str = "utf-8",
) -> None:
    """Process a LaTeX file and generate documentation.

    Loads the LaTeX file, expands its content, generates Sphinx documentation, and converts the content to Markdown.

    Args:
        input_file (str): Path to the input LaTeX file.
        output_folder (str): Path to the output folder for documentation.
        depth (int, optional): Depth for processing sections. Defaults to 3.
        output_suffix (str, optional): Suffix for output files. Defaults to ".md".
        mathjax_macros (dict, optional): MathJax macro definitions for conf.py.
        pdf_aux_file: Auxiliary file from the matching PDF build, used with LaTeX numbering.
        aux_mode: "off", "auto" or "strict". Only enable compilation for trusted sources.
        allow_pdf_tex_compile (bool): Compile PDF+LaTeX overlays with TeX. Only
            enable for trusted projects; TeX is not sandboxed. Defaults to False.
        latex_search_paths: Ordered fallback directories for includes and named bibliographies.
        source_encoding: Text encoding for the main and included LaTeX files.

    Returns:
        None

    Example:
        process_file("main.tex", "docs")
    """
    from .audit import Audit, active
    from .auxiliary import MODES, resolve_numbers
    if aux_mode not in MODES or (pdf_aux_file is not None and aux_mode != "off"):
        raise ValueError("Choose aux_mode off, auto or strict. Explicit pdf_aux_file requires off.")
    latex_search_paths = tuple(latex_search_paths)
    latex_content = load_tex_file(input_file, exclude_directories=(output_folder,),
                                  search_paths=latex_search_paths, source_encoding=source_encoding)
    audit = Audit(input_file, aux_mode, source_encoding)
    audit.sources = list(dict.fromkeys([str(audit.tex), *latex_content.tex_files.values()]))
    if aux_mode != "off":
        pdf_labels = resolve_numbers(input_file, output_folder, latex_search_paths, aux_mode, audit.numbering)
    elif pdf_aux_file is not None:
        from .external_refs import load_pdf_labels
        pdf_labels = load_pdf_labels(pdf_aux_file)
        audit.numbering["status"] = "provided"
    else:
        pdf_labels = None
    token = active.set(audit)
    try:
        _convert(input_file, output_folder, depth, output_suffix, project_name, author, version,
                 mathjax_macros, latex_numbering or aux_mode != "off" or pdf_labels is not None,
                 single_page, external_label_file, appendix_counter_formats, external_url_template,
                 allow_pdf_tex_compile, latex_content, pdf_labels)
    finally:
        active.reset(token)
    report_path = audit.write(output_folder)
    differences = audit.numbering["differences"]
    if differences:
        message = f"{len(differences)} numbering differences from LaTeX. See {report_path}"
        if aux_mode == "strict":
            raise RuntimeError(message)
        print("WARNING:", message)


def _convert(input_file, output_folder, depth, output_suffix, project_name, author, version,
             mathjax_macros, latex_numbering, single_page, external_label_file,
             appendix_counter_formats, external_url_template, allow_pdf_tex_compile,
             latex_content, pdf_labels):
    file_string = latex_content.content
    from .external_refs import load_external_labels
    external_labels = load_external_labels(file_string, input_file, external_label_file, external_url_template)
    create_sphinx_documentation(output_folder,project_name,author,version)
    source_folder = os.path.join(output_folder, "source")
    from .filter.assets import copy_graphics, copy_tikz_graphics, render_pdf_tex
    file_string = render_pdf_tex(file_string, input_file, source_folder,
                                 allow_pdf_tex_compile=allow_pdf_tex_compile)
    file_string = copy_graphics(file_string, input_file, source_folder, latex_content.image_files)
    tikz_additional_files = copy_tikz_graphics(
        file_string, input_file, source_folder, latex_content.image_files)

    # Copy every .bib file found in the project directly to the Sphinx
    # source folder. For .bbl files (compiled bibliography output), convert
    # them to .bib format first so sphinxcontrib.bibtex can parse them.
    import shutil
    copied_bib_names: list[str] = []
    # Prefer authored metadata to compiled entries when both contain a key.
    bibliography_files = sorted(latex_content.bib_files.values(),
                                key=lambda path: Path(path).suffix.lower() == ".bbl")
    for abs_path in bibliography_files:
        ext = os.path.splitext(abs_path)[1].lower()
        if ext == '.bbl':
            # Convert \begin{thebibliography} format → BibTeX database format
            dest_name = os.path.basename(abs_path) + '.bib'
            while dest_name in copied_bib_names:
                dest_name = "compiled-" + dest_name
            dest = os.path.join(source_folder, dest_name)
            try:
                with open(abs_path, 'r', encoding='utf-8', errors='replace') as f:
                    bbl_content = f.read()
                bib_content = convert_bbl_to_bib(bbl_content)
                with open(dest, 'w', encoding='utf-8') as f:
                    f.write(bib_content)
                copied_bib_names.append(dest_name)
                print(f"Bibliography converted .bbl -> .bib: {dest}")
            except OSError as exc:
                print(f"Warning: could not convert {abs_path}: {exc}")
        else:
            dest = os.path.join(source_folder, os.path.basename(abs_path))
            try:
                shutil.copy2(abs_path, dest)
                copied_bib_names.append(os.path.basename(abs_path))
                print(f"Bibliography file copied: {dest}")
            except OSError as exc:
                print(f"Warning: could not copy {abs_path}: {exc}")

    inline_bibliographies = []

    def extract_bibliography(match):
        rendered = convert_bbl_to_bib(match[0])
        if not rendered.strip():
            return match[0]
        inline_bibliographies.append(rendered)
        keys = re.findall(r"^@misc\{([^,\s]+),", rendered, re.MULTILINE)
        return r"\nocite{" + ",".join(keys) + "}"

    file_string = re.sub(
        r"\\begin\{thebibliography\}.*?\\end\{thebibliography\}",
        extract_bibliography, file_string, flags=re.DOTALL,
    )
    if inline_bibliographies:
        inline_name = "pytexmd-inline-references.bib"
        while inline_name in copied_bib_names:
            inline_name = "inline-" + inline_name
        (Path(source_folder) / inline_name).write_text(
            "\n\n".join(inline_bibliographies), encoding="utf-8"
        )
        copied_bib_names.append(inline_name)

    citation_keys = set()
    citation_keys_folded = set()
    usable_bib_names = []
    for name in copied_bib_names:
        path = os.path.join(source_folder, name)

        class RecoveringBibtexParser(BibtexParser):
            def process_entry(self, entry_type, key, fields):
                # Pybtex assigns a synthetic key to keyless records.
                if key is None:
                    self.recovered = True
                elif key in self.data.entries:
                    print(f"Warning: {path}: repeated bibliography entry {key}; keeping the first")
                    self.recovered = True
                    return
                super().process_entry(entry_type, key, fields)

            def handle_error(self, error):
                if isinstance(error, UndefinedMacro):
                    print(f"Warning: {path}: {error}; undefined string value omitted")
                    self.recovered = True
                elif isinstance(error, PybtexSyntaxError):
                    print(f"Warning: {path}: {error}; malformed bibliography entry skipped")
                    self.recovered = True
                else:
                    super().handle_error(error)

        parser = RecoveringBibtexParser(encoding="utf-8")
        parser.recovered = False
        try:
            bibliography = parser.parse_file(path)
            # Translate BibLaTeX fields that Pybtex's BibTeX styles do not
            # recognize. Preserve explicit BibTeX fields when both exist.
            for entry in bibliography.entries.values():
                fields = entry.fields
                # Some bibliography exports put pairs of numeric catalogue
                # identifiers in the URL field. Keep them as plain text.
                if re.fullmatch(r"\d{7},(?:\d{4}\.\d{5})?", fields.get("url", "")):
                    identifiers = fields.pop("url").rstrip(",")
                    fields["note"] = " ".join(filter(None, (fields.get("note"), identifiers)))
                    parser.recovered = True
                if entry.type == "thesis":
                    kind = fields.get("type", "").casefold()
                    entry.type = kind if kind in ("phdthesis", "mastersthesis") else "misc"
                    entry.original_type = entry.type
                    if "institution" in fields:
                        fields.setdefault("school", fields["institution"])
                    parser.recovered = True
                if "journal" not in fields and "journaltitle" in fields:
                    fields["journal"] = fields["journaltitle"]
                    parser.recovered = True
                if "year" not in fields and (year := re.match(r"\d{4}\b", fields.get("date", ""))):
                    fields["year"] = year[0]
                    parser.recovered = True
            duplicates = [key for key in bibliography.entries if key.casefold() in citation_keys_folded]
            for key in duplicates:
                del bibliography.entries[key]
            if parser.recovered or duplicates:
                bibliography.to_file(path, bib_format="bibtex", encoding="utf-8")
        except (PybtexError, OSError, UnicodeError) as exc:
            print(f"Warning: could not parse bibliography {path}: {exc}; skipping file")
            continue
        if not bibliography.entries:
            continue
        citation_keys.update(bibliography.entries)
        citation_keys_folded.update(key.casefold() for key in bibliography.entries)
        usable_bib_names.append(name)
    copied_bib_names = usable_bib_names
    sections = process_string(
        source_folder, file_string, depth, output_suffix,
        latex_numbering=latex_numbering or single_page, project_title=project_name,
        single_page=single_page,
        include_bibliography=bool(copied_bib_names),
        mathjax_macros=mathjax_macros,
        available_citation_keys=citation_keys,
        graphics_resolver=lambda content: copy_graphics(
            content, input_file, source_folder, latex_content.image_files),
        external_labels=external_labels, pdf_labels=pdf_labels,
        appendix_counter_formats=appendix_counter_formats,
    )
    if output_suffix == ".md":
        _update_generated_pages(output_folder, sections, bool(copied_bib_names) and not single_page)
    # Re-write conf.py with discovered bibliography files and user macros.
    from .sphinx_doc import standalone_tikz_preamble
    tikz_size, tikz_preamble = standalone_tikz_preamble(file_string)
    create_config_file(output_folder, sections.get("project_title", project_name), author, version,
                        bib_filenames=copied_bib_names,
                        mathjax_macros=mathjax_macros,
                        tikz_source_preamble=tikz_preamble,
                        tikz_source_size=tikz_size,
                        tikz_additional_files=tikz_additional_files,
                        bibtex_reference_style=sections.get("bibliography_reference_style", "label"))
    #make_html(output_folder)
