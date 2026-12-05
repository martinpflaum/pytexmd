"""Structured MyST editing that preserves directive options and fence nesting."""

import re


def directive_parts(value):
    lines = value.splitlines()
    match = re.match(r"^(\s*)(:{3,}|`{3,})\{([^}]+)\}\s*(.*)$", lines[0])
    if not match:
        raise ValueError("Expected a fenced MyST directive.")
    indent, fence, name, argument = match.groups()
    options = []
    index = 1
    while index < len(lines) - 1 and re.match(r"\s*:[\w-]+:", lines[index]):
        options.append(lines[index].removeprefix(indent))
        index += 1
    while index < len(lines) - 1 and not lines[index].strip():
        index += 1
    content = "\n".join(line.removeprefix(indent) for line in lines[index:-1]).rstrip()
    return {"indent": indent, "fence": fence, "directive": name, "argument": argument,
            "options": options, "content": content}


def rebuild_directive(parts, argument=None, content=None, updates=None):
    body = parts["content"] if content is None else content
    options = parts["options"][:]
    for key, value in (updates or {}).items():
        options = [line for line in options if not line.startswith(f":{key}:")]
        if str(value).strip():
            if "\n" in str(value) or "\r" in str(value):
                raise ValueError("Directive options must fit on one line.")
            options.append(f":{key}: {str(value).strip()}")
    argument = parts["argument"] if argument is None else argument.strip()
    if "\n" in argument or "\r" in argument:
        raise ValueError("Directive arguments must fit on one line.")
    char = parts["fence"][0]
    longest = max((len(m.group(1)) for m in re.finditer(r"(?m)^\s*(" + re.escape(char) + r"{3,})", body)), default=2)
    fence = char * max(len(parts["fence"]), longest + 1)
    lines = [f"{fence}{{{parts['directive']}}}" + (" " + argument if argument else "")]
    lines.extend(options)
    if body:
        lines.extend(["", body])
    lines.append(fence)
    indent = parts["indent"]
    return "\n".join(indent + line if line else "" for line in lines)


def structured_metadata(kind, value):
    if kind == "footnote":
        lines = value.splitlines()
        match = re.match(r"^\[\^([^]]+)\]:\s*(.*)$", lines[0])
        return {"identifier": match.group(1), "content": "\n".join([match.group(2)] + [line.removeprefix("    ") for line in lines[1:]]).rstrip()}
    if kind == "code" and not re.match(r"^\s*[:`]{3,}\{", value):
        lines = value.splitlines()
        match = re.match(r"^\s*(`{3,}|~{3,})(.*)$", lines[0])
        return {"format": "fence", "language": match.group(2).strip(), "content": "\n".join(lines[1:-1]), "fence":match.group(1)}
    if kind == "table" and value.lstrip().startswith("<table"):
        return {"format": "html", "structured": False}
    parts = directive_parts(value)
    options = {}
    for option in parts["options"]:
        match = re.match(r":([^:]+):\s*(.*)$", option)
        if match:
            options[match.group(1)] = match.group(2)
    metadata = {"format": parts["directive"], "options": options, "content": parts["content"]}
    if kind in ("image", "figure"):
        metadata.update({"path":parts["argument"], "alt":options.get("alt", ""),
                         "width":options.get("width", ""), "height":options.get("height", ""),
                         "align":options.get("align", ""), "caption":parts["content"]})
    elif kind == "code":
        metadata["language"] = parts["argument"]
    elif kind == "table":
        rows = []
        valid = True
        for line in parts["content"].splitlines():
            first = re.match(r"^\*\s+-\s?(.*)$", line)
            cell = re.match(r"^\s+-\s?(.*)$", line)
            if first:
                rows.append([first.group(1)])
            elif cell and rows:
                rows[-1].append(cell.group(1))
            elif line.strip():
                valid = False
        metadata.update({"rows":rows, "structured":valid and bool(rows) and len({len(row) for row in rows}) == 1,
                         "header_rows": options.get("header-rows", "0"), "caption":parts["argument"]})
    return metadata


def update_structured(kind, value, fields):
    if kind == "footnote":
        metadata = structured_metadata(kind, value)
        identifier = str(fields.get("identifier", metadata["identifier"]))
        if identifier != metadata["identifier"]:
            raise ValueError("Footnote identifiers cannot be renamed here because references would also need updating.")
        lines = str(fields.get("content", metadata["content"])).splitlines() or [""]
        return f"[^{identifier}]: " + lines[0] + "".join("\n    " + line if line else "\n" for line in lines[1:])
    metadata = structured_metadata(kind, value)
    if kind == "code":
        language = str(fields.get("language", metadata["language"]))
        content = str(fields.get("content", metadata["content"]))
        if not re.fullmatch(r"[\w+.#-]*", language):
            raise ValueError("Enter a language name such as python, javascript, or text.")
        if metadata["format"] == "fence":
            char = metadata["fence"][0]
            length = max((len(match.group()) for match in re.finditer(re.escape(char) + "+", content)), default=2) + 1
            fence = char * max(3, len(metadata["fence"]), length)
            return f"{fence}{language}\n{content}\n{fence}"
        return rebuild_directive(directive_parts(value), argument=language, content=content)
    parts = directive_parts(value)
    if kind in ("image", "figure"):
        path = str(fields.get("path", metadata["path"])).strip()
        if not path or "\n" in path or "\r" in path:
            raise ValueError("An image path or URL on one line is required.")
        updates = {key: str(fields.get(key, metadata[key])) for key in ("alt", "width", "height", "align")}
        if updates["align"] not in ("", "left", "center", "right"):
            raise ValueError("Image alignment must be left, center, or right.")
        for key in ("width", "height"):
            if updates[key] and not re.fullmatch(r"\d+(?:\.\d+)?(?:%|px|pt|cm|mm|in|em|ex)?", updates[key]):
                raise ValueError(f"Invalid image {key}.")
        return rebuild_directive(parts, argument=path,
                                 content=str(fields.get("caption", metadata["caption"])), updates=updates)
    if kind == "table":
        if not metadata["structured"]:
            raise ValueError("This table contains merged cells or complex source; use Raw MyST to preserve it.")
        rows = fields.get("rows", metadata["rows"])
        if not isinstance(rows, list) or not rows or any(not isinstance(row, list) or not row for row in rows):
            raise ValueError("A table requires at least one row and column.")
        if len({len(row) for row in rows}) != 1:
            raise ValueError("Every table row must have the same number of cells.")
        if any("\n" in str(cell) or "\r" in str(cell) for row in rows for cell in row):
            raise ValueError("Use Raw MyST for multiline table cells.")
        headers = int(fields.get("header_rows", metadata["header_rows"]))
        if not 0 <= headers <= len(rows):
            raise ValueError("Header rows must be between zero and the number of rows.")
        content = "\n".join("* " + "\n  ".join("- " + str(cell) for cell in row) for row in rows)
        return rebuild_directive(parts, argument=str(fields.get("caption", metadata["caption"])),
                                 content=content, updates={"header-rows":headers})
    raise ValueError("Unsupported structured element.")
