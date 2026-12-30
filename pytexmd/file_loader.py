r"""File loader utilities for LaTeX projects.

This module provides functions and classes to load LaTeX files and their associated resources
(recursively), such as .tex, .bib, and image files. It also expands \input{} commands in the main
LaTeX file.

Typical usage example:
    latex_file = load_tex_file("main.tex")
"""

__all__ = [
    "load_tex_file",
    "LatexFile",
    "merge_bib_files",
    "convert_bbl_to_bib",
    "TEX_EXTENSIONS",
    "BIB_EXTENSIONS",
    "IMAGE_EXTENSIONS",
    "INPUT_PATTERN",
]

import os
import re
import regex
from typing import List, Dict, Tuple, Optional, Any, NamedTuple
from pytexmd.filter.bibtex.core import convert_bbl_to_bib

TEX_EXTENSIONS = (".tex", ".sty", ".cls")
BIB_EXTENSIONS = (".bib", ".bbl", ".bibtex", ".biblatex")
IMAGE_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".tiff",
    ".svg",
    ".pdf",
    ".eps",
)
INPUT_PATTERN = r"\\input\{([^}]+)\}"
_SOURCE_DIRECTIVES = regex.compile(
    r"(?:\\begin\{(?P<literal>verbatim\*?|Verbatim\*?|lstlisting|minted)\}.*?\\end\{(?P=literal)\}"
    r"|\\verb\*?(?P<delimiter>[^\sA-Za-z]).*?(?P=delimiter)"
    r"|(?<!\\)(?:\\\\)*%[^\n]*"
    r"|(?<!\\)\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand)\*?\s*(?:\{\s*\\[A-Za-z@]+\s*\}|\\[A-Za-z@]+)\s*(?:\[[^\]\n]*\]\s*){0,2}(?&group)"
    r"|(?<!\\)\\(?:def|gdef|edef|xdef)\s*\\[A-Za-z@]+[^{}\n]*(?&group)"
    r"|(?<!\\)\\IfFileExists\s*(?P<test>(?&group))\s*(?P<yes>(?&group))\s*(?P<no>(?&group))"
    r"|(?<!\\)\\(?P<import_cmd>import|subimport|inputfrom|subinputfrom|includefrom|subincludefrom)\s*\{(?P<import_dir>[^{}\n]*)\}\s*\{(?P<import_name>[^{}\n]+)\}"
    r"|(?<!\\)\\(?P<input_cmd>input|include|subfile)\s*\{(?P<input>[^{}\n]+)\})"
    r"(?(DEFINE)(?P<group>\{(?:\\[{}%]|%[^\n]*|[^{}%\\]+|\\(?![{}%])|(?&group))*\}))",
    regex.DOTALL,
)

class LatexFile(NamedTuple):
    r"""Container for loaded LaTeX project files.

    Attributes:
        content (str): The expanded content of the main LaTeX file, with \input{} resolved.
        tex_files (Dict[str, str]): Mapping from base filename (without extension) to absolute path for .tex/.sty/.cls files.
        bib_files (Dict[str, str]): Mapping from base filename (without extension) to absolute path for .bib/.bbl/.bibtex/.biblatex files.
        image_files (Dict[str, str]): Mapping from base filename (without extension) to absolute path for image files.
        all_files (Dict[str, str]): Combined mapping of all supported files.
        merged_bib_content (str): Merged and deduplicated content of all found .bib files.
    """
    content: str
    tex_files: Dict[str, str]
    bib_files: Dict[str, str]
    image_files: Dict[str, str]
    all_files: Dict[str, str]
    merged_bib_content: str = ""


def _split_bib_entries(content: str) -> List[str]:
    """Split .bib file content into individual top-level @-entries."""
    entries = []
    i = 0
    n = len(content)
    while i < n:
        if content[i] != '@':
            i += 1
            continue
        start = i
        while i < n and content[i] != '{':
            i += 1
        if i >= n:
            break
        depth = 1
        i += 1
        while i < n and depth > 0:
            if content[i] == '{':
                depth += 1
            elif content[i] == '}':
                depth -= 1
            i += 1
        entries.append(content[start:i])
    return entries


def _extract_bib_key(entry: str) -> Optional[str]:
    """Return the citation key from a bib entry, or None for @string/@preamble/@comment."""
    m = re.match(r'@(\w+)\s*\{\s*([^,\s}]+)', entry, re.IGNORECASE)
    if not m:
        return None
    if m.group(1).lower() in ('string', 'preamble', 'comment'):
        return None
    return m.group(2)


def merge_bib_files(bib_paths: List[str]) -> str:
    """Read and merge multiple .bib files, deduplicating entries by citation key.

    Args:
        bib_paths: List of absolute paths to .bib/.bbl files.

    Returns:
        str: Merged .bib content with duplicate entries removed (first occurrence wins).
    """
    seen_keys: set = set()
    merged: List[str] = []
    for bib_path in bib_paths:
        try:
            with open(bib_path, 'r', encoding='utf-8', errors='replace') as f:
                raw = f.read()
        except OSError as exc:
            print(f"Warning: could not read {bib_path}: {exc}")
            continue
        for entry in _split_bib_entries(raw):
            key = _extract_bib_key(entry)
            if key is None:
                merged.append(entry.strip())
            elif key not in seen_keys:
                seen_keys.add(key)
                merged.append(entry.strip())
    return "\n\n".join(e for e in merged if e)


def _clean_latex(text: str) -> str:
    """Strip common LaTeX markup from a string, leaving plain text."""
    # Unwrap braced groups: {text} -> text (but keep content)
    text = re.sub(r'\{([^{}]*)\}', r'\1', text)
    # Remove remaining LaTeX commands (e.g. \newblock, \em, \textbf)
    text = re.sub(r'\\[a-zA-Z]+\*?', ' ', text)
    # Remove lone backslashes
    text = text.replace('\\', '')
    # Collapse whitespace
    return re.sub(r'\s+', ' ', text).strip()


def load_tex_file(file_name: str, exclude_directories=(), *, search_paths=(), source_encoding="utf-8") -> LatexFile:
    r"""Load a LaTeX file and its associated resources recursively.

    Expands all \input{} commands in the main file, and collects all .tex, .bib, and image files
    in the same directory tree.

    Args:
        file_name (str): Path to the main LaTeX file.
        exclude_directories: Output directories to omit from resource discovery.
        search_paths: Ordered fallback directories for includes and named bibliographies.
        source_encoding: Text encoding of the manuscript and its included TeX files.

    Returns:
        LatexFile: A named tuple containing the expanded content and dictionaries of found files.

    Raises:
        FileNotFoundError: If the main file does not exist.
        OSError: If there is an error reading files from disk.

    Example:
        latex_file = load_tex_file("main.tex")
        print(latex_file.content)
    """
    def load_file(file_name: str) -> str:
        r"""Read the contents of a file.

        Args:
            file_name (str): Path to the file.

        Returns:
            str: Contents of the file.
        """
        with open(file_name, "r", encoding=source_encoding) as f:
            return f.read()
    
    # Get the folder where file_name resides
    #folder_path = os.path.dirname(file_name)
    file_name = os.path.realpath(os.path.abspath(os.path.expanduser(file_name)))
    absolute_folder = os.path.dirname(file_name)
    excluded = {os.path.normcase(os.path.realpath(path)) for path in exclude_directories}
    shared_roots = tuple(dict.fromkeys(os.path.realpath(path) for path in search_paths))
    shared_files = []
    for folder in shared_roots:
        if not os.path.isdir(folder):
            raise ValueError(f"LaTeX search directory not found: {folder}")
        by_name = {}
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(name for name in dirs if name != ".git")
            for name in sorted(files):
                by_name.setdefault(os.path.normcase(name), []).append(os.path.join(root, name))
        shared_files.append((folder, by_name))

    def find_shared(name, extensions):
        names = (name,) if os.path.splitext(name)[1].lower() in extensions else (name, *(name + ext for ext in extensions))
        for folder, by_name in shared_files:
            for candidate in names:
                direct = os.path.join(folder, candidate)
                if os.path.isfile(direct):
                    return os.path.realpath(direct)
            if "/" not in name:
                for candidate in names:
                    matches = by_name.get(os.path.normcase(candidate), ())
                    if len(matches) > 1:
                        raise ValueError(f"Ambiguous LaTeX resource {name!r} in {folder}: " + ", ".join(matches))
                    if matches:
                        return os.path.realpath(matches[0])
        return None

    # Get all image files, .bib files, and .tex files in the folder (recursively)
    image_extensions = IMAGE_EXTENSIONS
    tex_extensions = TEX_EXTENSIONS
    bib_extensions = BIB_EXTENSIONS
    target_extensions = tex_extensions + image_extensions + bib_extensions

    all_files = []
    tex_files = []
    bib_files = []
    image_files = []

    if os.path.exists(absolute_folder):
        # Walk through all subdirectories recursively
        for root, dirs, files in os.walk(absolute_folder):
            # Previous Sphinx output is not part of the original TeX project.
            dirs[:] = [name for name in dirs
                       if os.path.normcase(os.path.realpath(os.path.join(root, name))) not in excluded
                       and not (os.path.isfile(os.path.join(root, name, "source", "conf.py"))
                                and (os.path.isfile(os.path.join(root, name, "make.bat"))
                                     or os.path.isfile(os.path.join(root, name, "Makefile"))))]
            dirs.sort(key=str.casefold)
            files.sort(key=str.casefold)
            for file in files:
                file_path = os.path.join(root, file)
                relative_path = os.path.realpath(os.path.abspath(file_path))
                file_ext = os.path.splitext(file)[1].lower()
                
                if file_ext in tex_extensions:
                    tex_files.append(relative_path)
                elif file_ext in bib_extensions:
                    bib_files.append(relative_path)
                elif file_ext in image_extensions:
                    image_files.append(relative_path)

    print(f"Folder (recursive): {absolute_folder}")
    print(f"TEX files: {tex_files}")
    print(f"BIB files: {bib_files}")
    print(f"Image files: {image_files}")

    content = load_file(file_name)
    # Authors often put statement declarations and equation wrappers in a
    # local style file. Import only complete, simple structural declarations.
    # Do not execute package code or search the system TeX installation.
    preamble, begin, body = content.partition(r"\begin{document}")
    loaded_styles = set()

    def package_declarations(match):
        declarations = [match[0]]
        for package in match[1].split(","):
            package = package.strip()
            is_class = match[0].lstrip().startswith(r"\documentclass")
            filename = package + (".cls" if is_class else ".sty")
            if not re.fullmatch(r"[\w.-]+", package) or filename in loaded_styles:
                continue
            path = os.path.join(os.path.dirname(file_name), filename)
            if not os.path.isfile(path):
                continue
            loaded_styles.add(filename)
            try:
                lines = load_file(path).splitlines()
            except UnicodeDecodeError:
                continue
            # Recognize simple three-argument theorem factories without
            # importing arbitrary package code into the article.
            style = "\n".join(line.partition("%")[0] for line in lines)
            factories = {}
            for factory in re.finditer(
                r"\\newcommand\{\\([A-Za-z]+)\}\[3\]\{\s*"
                r"(\\newtheorem\{#1\}\{#2\}\[#3\]|"
                r"\\newaliascnt\{#1\}\{#3\}\s*\\newtheorem\{#1\}\[#1\]\{#2\})", style
            ):
                factories[factory[1]] = factory[2].startswith(r"\newaliascnt")
            for line in lines:
                line = line.partition("%")[0].strip()
                if line == r"\endinput":
                    break
                call = re.fullmatch(r"\\([A-Za-z]+)\{(\w+)\}\{([^{}]+)\}\{(\w+)\}", line)
                if call and call[1] in factories:
                    _, env, title, counter = call.groups()
                    line = (rf"\newtheorem{{{env}}}[{counter}]{{{title}}}" if factories[call[1]]
                            else rf"\newtheorem{{{env}}}{{{title}}}[{counter}]")
                if re.fullmatch(r"\\(?:numberwithin|counterwithin\*?|@addtoreset)\{equation\}\{\w+\}", line):
                    declarations.append(line)
                elif is_class:
                    continue
                elif re.fullmatch(r"\\newcommand\{\\[A-Za-z]+\}\{\\(?:nonumber|notag)\}", line):
                    declarations.append(line)
                elif re.fullmatch(r"\\newtheorem\*?\s*\{\w+\}(?:\[[^\]]*\])?\{[^{}]+\}(?:\[[^\]]*\])?", line):
                    declarations.append(line)
                elif re.fullmatch(
                    r"\\newcommand\{\\[a-zA-Z]+\}\[1\]\{(?:\\(?:label|ref|eqref)\{#1\}"
                    r"|\\begin\{(\w+\*?)\}#1\\end\{\1\})\}", line
                ):
                    declarations.append(line)
        return "\n".join(declarations)

    if begin:
        preamble = re.sub(r"(?m)^[ \t]*\\(?:usepackage|documentclass)(?:\[[^\]]*\])?\{([^{}]+)\}",
                          package_declarations, preamble)
        content = preamble + begin + body

    def remove_extensions(file_name: str) -> str:
        """Strip a single trailing known extension from a basename."""
        root, ext = os.path.splitext(file_name)
        if ext.lower() in target_extensions:
            return root
        return file_name

    def _basename_key(abs_path: str) -> str:
        """Return the bare basename (no extension) used as dict key."""
        return remove_extensions(os.path.basename(abs_path))

    _tex_files = {_basename_key(f): f for f in tex_files}
    _bib_files = {_basename_key(f): f for f in bib_files}
    _image_files = {_basename_key(f): f for f in image_files}
    all_files = {**_tex_files, **_bib_files, **_image_files}

    def input_to_filename(input_name: str, current_file: str) -> str:
        r"""Convert LaTeX input name to absolute filename.

        Tries direct relative-path resolution first (handles paths like
        ``../sibling/file`` or ``sections/foo``), then falls back to a
        basename-only dict lookup for plain names like ``foo``.

        Args:
            input_name (str): Name from \input{} command.

        Returns:
            str: Absolute path to the file.

        Raises:
            FileNotFoundError: If no matching file can be located.
        """
        # Normalise separators so os.path works cross-platform
        norm = input_name.replace("\\", "/")

        # Strategy 1: resolve as a path relative to the project root
        for directory in (os.path.dirname(current_file), absolute_folder):
            candidate = os.path.normpath(os.path.join(directory, norm))
            for ext in ("", *tex_extensions):
                if os.path.isfile(candidate + ext):
                    return os.path.realpath(candidate + ext)

        # Strategy 2: bare-basename dict lookup (legacy fallback)
        bare = remove_extensions(norm.split("/")[-1])
        if "/" not in norm:
            suffix = os.path.splitext(norm)[1].lower()
            for key in (bare, bare + ".license-text"):
                path = _tex_files.get(key)
                if path and (suffix not in tex_extensions or os.path.splitext(path)[1].lower() == suffix):
                    return path
        shared = find_shared(norm, tex_extensions)
        if shared is not None:
            return shared

        raise FileNotFoundError(
            f"Cannot resolve \\input{{{input_name}}}: tried '{candidate}' "
            f"and basename key '{bare}' in scanned files."
        )

    _resolved_input_dirs: set[str] = set()

    def expand_inputs(source: str, current_file: str, active: tuple[str, ...], import_dir: str) -> str:
        def expand(match):
            if match["test"] is not None:
                if "#" in match["test"] or "\\" in match["test"]:
                    return match[0]
                try:
                    input_to_filename(match["test"][1:-1].strip(), current_file)
                except FileNotFoundError:
                    branch = match["no"]
                else:
                    branch = match["yes"]
                return expand_inputs(branch[1:-1], current_file, active, import_dir)
            input_name = match["input"]
            import_name = match["import_name"]
            if any(value and ("#" in value or "\\" in value)
                   for value in (input_name, import_name, match["import_dir"])):
                return match[0]
            if (import_name and import_name.strip().lower().endswith(".pdf_tex")) or (input_name and input_name.strip().lower().endswith(".pdf_tex")):
                if current_file == file_name and not shared_roots:
                    if import_name is not None and match["import_cmd"] == "subimport":
                        return r"\import{" + match["import_dir"] + "}{" + import_name + "}"
                    return match[0]
                requested = (os.path.join(match["import_dir"], import_name)
                             if import_name is not None else input_name.strip())
                local = os.path.abspath(os.path.join(os.path.dirname(current_file), requested))
                root_path = os.path.abspath(os.path.join(absolute_folder, requested))
                resolved = local if os.path.isfile(local) or not os.path.isfile(root_path) else root_path
                if not os.path.isfile(resolved):
                    resolved = find_shared(requested.replace("\\", "/"), (".pdf_tex",)) or resolved
                # Absolute paths retain provenance after the parent file is expanded.
                if import_name is not None:
                    return r"\import{" + os.path.dirname(resolved).replace("\\", "/") + "/}{" + os.path.basename(resolved) + "}"
                return r"\input{" + resolved.replace("\\", "/") + "}"
            if input_name is None:
                if import_name is None:
                    # Leave comments and code unchanged for the conversion filters.
                    return match[0]
                base = import_dir if match["import_cmd"].startswith("sub") else absolute_folder
                directory = os.path.normpath(os.path.join(base, match["import_dir"].strip().replace("\\", "/")))
                filename = os.path.join(directory, import_name.strip().replace("\\", "/"))
                filename = next((os.path.realpath(filename + ext) for ext in ("", *tex_extensions)
                                 if os.path.isfile(filename + ext)), None)
                if filename is None:
                    requested = os.path.join(match["import_dir"].strip(), import_name.strip()).replace("\\", "/")
                    filename = find_shared(requested, tex_extensions)
                    if filename is not None:
                        directory = os.path.dirname(filename)
                if filename is None:
                    print(f"File not found for import: {match[0]}")
                    return ""
            else:
                directory = import_dir
                try:
                    filename = input_to_filename(input_name.strip(), current_file)
                except FileNotFoundError as exc:
                    print(f"File not found for input: {input_name} ({exc})")
                    return ""
            if filename in active:
                print(f"Skipping cyclic LaTeX input: {filename}")
                return ""
            _resolved_input_dirs.add(os.path.dirname(filename))
            child = load_file(filename)
            # An epslatex overlay's local macros set up the picture and its
            # axis labels. Keep them inside the drawing, out of the manuscript.
            if (child.lstrip().startswith("% GNUPLOT: LaTeX picture")
                    and r"\begin{picture}" in child and r"\end{picture}" in child):
                return (r"\begin{tikzpicture}\node[inner sep=0pt]{" + "\n" + child
                        + "\n" + r"};\end{tikzpicture}")
            if match["input_cmd"] == "subfile":
                body = re.search(r"\\begin\s*\{document\}(.*?)\\end\s*\{document\}", child, re.DOTALL)
                if body:
                    child = body.group(1)
            return expand_inputs(child, filename, (*active, filename), directory)

        return _SOURCE_DIRECTIVES.sub(expand, source)

    content = expand_inputs(content, file_name, (file_name,), absolute_folder)

    # Collect .bib files from directories outside the project root that were
    # touched by \input{} resolution (the initial os.walk already covers the
    # tree rooted at absolute_folder).
    for _d in sorted(_resolved_input_dirs):
        _d = os.path.normpath(_d)
        if any(os.path.normcase(_d) == os.path.normcase(base)
               or os.path.normcase(_d).startswith(os.path.normcase(base + os.sep)) for base in shared_roots):
            continue
        try:
            if os.path.commonpath((_d, absolute_folder)) == absolute_folder:
                continue  # already covered by the initial recursive walk
        except ValueError:
            pass  # different drive on Windows — definitely outside project root
        if os.path.isdir(_d):
            for _root, _dirs, _fls in os.walk(_d):
                _dirs.sort(key=str.casefold)
                _fls.sort(key=str.casefold)
                for _fl in _fls:
                    if os.path.splitext(_fl)[1].lower() in bib_extensions:
                        _abs = os.path.realpath(os.path.join(_root, _fl))
                        if _abs not in bib_files:
                            bib_files.append(_abs)

    # Import only named shared bibliographies so alternate catalogs do not collide.
    _bib_files = {_basename_key(f): f for f in bib_files}
    if shared_roots:
        uncommented = re.sub(r"(?m)(?<!\\)%[^\n]*", "", content)
        for group in re.findall(r"\\(?:bibliography|addbibresource)(?:\s*\[[^\]]*\])?\s*\{([^{}]+)\}", uncommented):
            for name in group.split(","):
                name = name.strip().replace("\\", "/")
                key = _basename_key(name)
                if not name or key in _bib_files:
                    continue
                shared = find_shared(name, bib_extensions)
                if shared:
                    _bib_files[key] = shared
                    bib_files.append(shared)
    all_files = {**_tex_files, **_bib_files, **_image_files}

    # Merge all collected .bib files, deduplicating by citation key
    merged_bib_content = merge_bib_files(bib_files)

    out = {"content": content, "tex_files": _tex_files, "bib_files": _bib_files, "image_files": _image_files, "all_files": all_files, "merged_bib_content": merged_bib_content}
    return LatexFile(**out)
