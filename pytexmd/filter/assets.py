"""Resolve LaTeX graphics paths and copy resources into Sphinx's source tree."""

import re
import shutil
import subprocess
import tempfile
import warnings
from pathlib import Path

from .extended import argument, optional, protect_literals


def render_pdf_tex(source, input_file, source_folder, *, allow_pdf_tex_compile=False):
    r"""Render Inkscape PDF+LaTeX overlays without modifying the input project."""
    root = Path(input_file).resolve().parent
    destination = Path(source_folder) / "_pytexmd_assets" / "pdf_tex"
    source, literals = protect_literals(source, render=False)
    pattern = re.compile(
        r"(?P<comment>(?<!\\)(?:\\\\)*%[^\n]*)"
        r"|(?P<width>\\def\s*\\svgwidth\s*\{(?P<size>[^{}]+)\}\s*)?"
        r"(?P<command>\\import\s*\{(?P<dir>[^{}]*)\}\s*\{(?P<name>[^{}]+\.pdf_tex)\}"
        r"|\\input\s*\{(?P<input>[^{}]+\.pdf_tex)\})", re.IGNORECASE)
    rendered = {}

    def replace(match):
        if match.group("comment") is not None:
            return match.group()
        requested = (Path(match.group("input")) if match.group("input") is not None
                     else Path(match.group("dir")) / match.group("name"))
        path = (root / requested).resolve()
        if path not in rendered:
            try:
                if not allow_pdf_tex_compile:
                    raise OSError("TeX compilation disabled; enable allow_pdf_tex_compile only for trusted projects")
                if not path.is_file():
                    raise OSError("overlay file not found")
                latex, converter = shutil.which("pdflatex"), shutil.which("pdftocairo")
                if not latex or not converter:
                    raise OSError("pdflatex and pdftocairo are required")
                import hashlib
                name = hashlib.sha256(str(path).encode()).hexdigest()[:16] + ".svg"
                with tempfile.TemporaryDirectory(prefix="pytexmd-pdf-tex-") as temp:
                    temp = Path(temp)
                    shutil.copy2(path, temp / "overlay.pdf_tex")
                    document = (r"\documentclass{standalone}" "\n"
                                r"\usepackage{graphicx,xcolor,transparent,amsmath,amssymb}" "\n"
                                r"\graphicspath{{" + path.parent.as_posix() + "/}}\n"
                                r"\begin{document}\input{overlay.pdf_tex}\end{document}" "\n")
                    (temp / "figure.tex").write_text(document, encoding="utf-8")
                    for command in ([latex, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "figure.tex"],
                                    [converter, "-svg", "figure.pdf", "figure.svg"]):
                        result = subprocess.run(command, cwd=temp, capture_output=True, timeout=120)
                        if result.returncode:
                            raise OSError(f"{Path(command[0]).name} failed: " +
                                          result.stdout.decode(errors="replace")[-1000:])
                    destination.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(temp / "figure.svg", destination / name)
                rendered[path] = name
            except (OSError, subprocess.SubprocessError) as exc:
                warnings.warn(f"Could not render PDF+LaTeX figure {path}: {exc}", stacklevel=2)
                rendered[path] = None
        if rendered[path] is None:
            companion = next((path.with_suffix(ext) for ext in (".svg", ".pdf")
                              if path.with_suffix(ext).is_file()), None)
            message = "PDF+LaTeX overlay unavailable: " + path.name
            if companion is None:
                return r"\texttt{" + message + "}"
            size = match.group("size")
            options = f"[width={size}]" if size else ""
            return (r"\texttt{" + message + r" (companion image only)}" + "\n" +
                    r"\includegraphics" + options + "{" + companion.as_posix() + "}")
        size = match.group("size")
        options = f"[width={size}]" if size else ""
        return r"\includegraphics" + options + "{/_pytexmd_assets/pdf_tex/" + rendered[path] + "}"

    source = pattern.sub(replace, source)
    for token, original in literals.items():
        source = source.replace(token, original)
    return source


def copy_tikz_graphics(source, input_file, source_folder, image_files):
    """Stage images used inside drawings for sphinxcontrib-tikz's temp dir."""
    root = Path(input_file).resolve().parent
    destination = Path(source_folder) / "_pytexmd_assets" / "tikz"
    image_paths = [Path(path) for path in image_files.values()]
    extensions = (".png", ".jpg", ".jpeg", ".pdf", ".eps")
    _, literals = protect_literals(source, render=False)
    references = []
    command = re.compile(r"\\(pgfdeclareimage|includegraphics)\*?(?![A-Za-z])")
    for drawing in literals.drawings.values():
        drawing = re.sub(r"(?m)(?<!\\)%[^\n]*", "", drawing)
        for match in command.finditer(drawing):
            rest = drawing[match.end():]
            try:
                _, rest = optional(rest)
                if match.group(1) == "pgfdeclareimage":
                    _, rest = argument(rest)
                filename, _ = argument(rest)
            except ValueError:
                continue
            references.append(filename)

    copied = []
    for filename in dict.fromkeys(references):
        requested = Path(filename)
        candidates = [root / requested]
        if not requested.suffix:
            candidates = [candidate.with_suffix(ext) for candidate in candidates for ext in extensions]
        found = next((path for path in candidates if path.is_file()), None)
        if found is None:
            found = next((path for path in image_paths
                          if path.name == requested.name
                          or (not requested.suffix and path.stem == requested.name)), None)
        if found is None:
            continue
        target = destination / found.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(found, target)
        copied.append(target.relative_to(source_folder).as_posix())
    return copied


def copy_graphics(source, input_file, source_folder, image_files):
    root = Path(input_file).resolve().parent
    destination = Path(source_folder) / "_pytexmd_assets"
    search_paths = [root]
    scan, _ = protect_literals(source, render=False)
    scan = re.sub(r"(?m)(?<!\\)%[^\n]*", "", scan)
    for match in re.finditer(r"\\graphicspath(?![A-Za-z])", scan):
        try:
            paths, _ = argument(scan[match.end():])
            parsed = []
            while paths.strip(" \t\r\n,"):
                path, paths = argument(paths.lstrip(" \t\r\n,"))
                parsed.append(root / path)
            search_paths.extend(parsed)
        except ValueError:
            continue
    image_paths = [Path(path) for path in image_files.values()]
    extensions = (".png", ".jpg", ".jpeg", ".svg", ".pdf", ".eps", ".gif")
    # Opaque code must not cause resource lookups or be rewritten.
    source, literals = protect_literals(source, render=False)
    pattern = re.compile(r"(\\includegraphics\*?(?:\s*\[[^]]*\])?\s*)\{([^}]+)\}")

    def replace(match):
        requested = Path(match.group(2))
        candidates = [directory / requested for directory in search_paths]
        if not requested.suffix:
            candidates = [candidate.with_suffix(ext) for candidate in candidates for ext in extensions]
        found = next((path for path in candidates if path.is_file()), None)
        if found is None:
            for candidate in candidates:
                if candidate.parent.is_dir():
                    matches = [path for path in candidate.parent.iterdir()
                               if path.is_file() and path.name.casefold() == candidate.name.casefold()]
                    if len(matches) == 1:
                        found = matches[0]
                        break
        if found is None:
            found = next((path for path in image_paths
                          if path.name == requested.name or (not requested.suffix and path.stem == requested.name)), None)
        if found is None:
            return match.group()
        found = found.resolve()
        try:
            relative = found.relative_to(root)
        except ValueError:
            import hashlib
            relative = Path(hashlib.sha256(str(found).encode()).hexdigest()[:12]) / found.name
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        prefix = match.group(1)
        if found.suffix.lower() == ".pdf":
            page_match = re.search(r"(?<![A-Za-z])page\s*=\s*(\d+)", prefix)
            page = int(page_match.group(1)) if page_match else 1
            converter = shutil.which("pdftocairo")
            try:
                if not converter or page < 1:
                    raise OSError("pdftocairo and a positive page number are required")
                svg_relative = relative.with_name(relative.name + f"-page{page}.svg")
                svg_target = destination / svg_relative
                with tempfile.TemporaryDirectory(prefix="pytexmd-pdf-") as temp:
                    svg = Path(temp) / "image.svg"
                    result = subprocess.run([converter, "-f", str(page), "-l", str(page),
                                             "-svg", str(found), str(svg)],
                                            capture_output=True, timeout=120)
                    if result.returncode or not svg.is_file():
                        raise OSError(result.stderr.decode(errors="replace")[-1000:])
                    shutil.copy2(svg, svg_target)
                if page_match:
                    prefix = prefix[:page_match.start()] + prefix[page_match.end():]
                return prefix + "{/_pytexmd_assets/" + svg_relative.as_posix() + "}"
            except (OSError, subprocess.SubprocessError) as exc:
                warnings.warn(f"Could not convert PDF graphic {found}: {exc}", stacklevel=2)
        shutil.copy2(found, target)
        return prefix + "{/_pytexmd_assets/" + relative.as_posix() + "}"

    source = pattern.sub(replace, source)
    for token, original in literals.items():
        source = source.replace(token, original)
    return source
