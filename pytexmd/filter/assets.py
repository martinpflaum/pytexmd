"""Resolve LaTeX graphics paths and copy resources into Sphinx's source tree."""

import re
import shutil
from pathlib import Path

from .extended import argument, protect_literals


def copy_graphics(source, input_file, source_folder, image_files):
    root = Path(input_file).resolve().parent
    destination = Path(source_folder) / "_pytexmd_assets"
    search_paths = [root]
    for match in re.finditer(r"\\graphicspath(?![A-Za-z])", source):
        paths, _ = argument(source[match.end():])
        while paths.strip():
            path, paths = argument(paths)
            search_paths.append(root / path)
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
        shutil.copy2(found, target)
        return match.group(1) + "{/_pytexmd_assets/" + relative.as_posix() + "}"

    source = pattern.sub(replace, source)
    for token, original in literals.items():
        source = source.replace(token, original)
    return source
