"""Conservative external LaTeX label metadata loading."""

import re
from pathlib import Path
from urllib.parse import quote, urlsplit

from .filter.extended import argument, optional


def safe_url(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc or any(c.isspace() for c in url):
        return ""
    return quote(url, safe=":/#?&=%+@,;~!$'*-")


def load_external_labels(source, input_file, tag_file=None, url_template=None):
    """Load simple xr labels and optionally an explicit CSV identifier mapping.

    Auxiliary files are metadata, not TeX: only literal newlabel records and
    simple printable reference numbers are accepted. No TeX is executed.
    """
    if tag_file is None and url_template is not None:
        raise ValueError("External URL template requires an external label file")
    preamble = source.partition(r"\begin{document}")[0]
    preamble = re.sub(r"(?m)(?<!\\)%[^\n]*", "", preamble)
    labels = {}
    ambiguous = set()
    for match in re.finditer(r"(?<!\\)\\externaldocument\*?(?![A-Za-z])", preamble):
        try:
            prefix, rest = optional(preamble[match.end():])
            filename, rest = argument(rest)
            url, _ = optional(rest)
        except ValueError:
            continue
        if not filename or any(c in filename for c in "{}\\\n"):
            continue
        path = Path(input_file).resolve().parent / filename
        if path.suffix != ".aux":
            path = Path(str(path) + ".aux")
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for line in content.splitlines():
            item = re.match(r"\s*\\newlabel\s*", line)
            if not item:
                continue
            try:
                key, tail = argument(line[item.end():])
                fields, _ = argument(tail)
                number, fields = argument(fields)
                _, fields = argument(fields)  # page
            except ValueError:
                continue
            anchor = ""
            try:
                _, fields = argument(fields)  # title
                anchor, fields = argument(fields)
            except ValueError:
                pass
            if not key or key.endswith("@cref") or not re.fullmatch(r"[\w.:-]+", number):
                continue
            destination = safe_url(url)
            if destination and re.fullmatch(r"[\w.:-]+", anchor):
                destination = destination.split("#", 1)[0] + "#" + anchor
            else:
                destination = ""
            full = prefix + key
            if full in labels:
                ambiguous.add(full)
            else:
                labels[full] = (number, destination)
    for key in ambiguous:
        labels.pop(key, None)

    if tag_file is not None:
        if not url_template or url_template.count("{id}") != 1:
            raise ValueError("External URL template must contain exactly one {id}")
        mapped = {}
        duplicates = set()
        for line in Path(tag_file).read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split(",")
            if len(parts) != 2:
                continue
            identifier, key = (part.strip() for part in parts)
            if not re.fullmatch(r"[A-Za-z0-9._-]+", identifier) or not key:
                continue
            if key in mapped:
                duplicates.add(key)
            mapped[key] = identifier
        for key, identifier in mapped.items():
            if key in duplicates or key in ambiguous:
                continue
            url = safe_url(url_template.replace("{id}", identifier))
            if url:
                number, _ = labels.get(key, ("", ""))
                labels[key] = (number or "Tag " + identifier, url)
    return labels
