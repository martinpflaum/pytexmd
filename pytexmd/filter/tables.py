"""Tabular-family conversion, including HTML cells with row/column spans."""

import re
from html import escape

from . import core
from .extended import argument, optional, Wrapped, report, CommandSearcher
from .splitting import begin_end_split


def split_top_level(source, separator):
    """Split table rows/cells outside braces, math and nested environments."""
    parts = []
    start = index = braces = environments = 0
    math = ""
    while index < len(source):
        token = source[index:]
        env = re.match(r"\\(begin|end)\{[^}]+\}", token)
        if env:
            environments += 1 if env.group(1) == "begin" else -1
            index += env.end()
            continue
        if token.startswith(r"\(") or token.startswith(r"\["):
            math = token[:2]
            index += 2
            continue
        if token.startswith(r"\)") or token.startswith(r"\]"):
            math = ""
            index += 2
            continue
        if source[index] == "$":
            math = "" if math else "$"
        if not braces and not environments and not math and token.startswith(separator):
            parts.append(source[start:index])
            index += len(separator)
            if separator == r"\\":
                _, tail = optional(source[index:])
                index = len(source) - len(tail)
            start = index
            continue
        if source[index] == "\\":
            index += 2
            continue
        if source[index] == "{":
            braces += 1
        elif source[index] == "}":
            braces -= 1
        index += 1
    parts.append(source[start:])
    return parts


_COLUMN_TYPE_DECLARATION = re.compile(r"\\newcolumntype(?![A-Za-z])")
_COLUMN_PARAMETER = re.compile(r"#([1-9])")


def _read_column_types(source, aliases):
    """Collect column templates declared before a table."""
    for match in _COLUMN_TYPE_DECLARATION.finditer(source):
        try:
            name, rest = argument(source[match.end():])
            count, rest = optional(rest)
            definition, rest = argument(rest)
            if len(name) == 1 and name.isalpha():
                aliases[name] = (int(count or 0), definition)
        except ValueError:
            continue


def _expand_column_types(specification, aliases, seen=frozenset()):
    """Expand declared column templates, including their required arguments."""
    if not aliases:
        return specification
    result = []
    while specification:
        char, specification = specification[0], specification[1:]
        if char in "@!><pmb":
            value, specification = argument(specification)
            result.extend((char, "{", value, "}"))
        elif char == "*":
            match = re.match(r"\s*(\d+)", specification)
            if match:
                count, specification = match.group(1), specification[match.end():]
            else:
                count, specification = argument(specification)
            repeated, specification = argument(specification)
            result.extend(("*{", count, "}{", _expand_column_types(repeated, aliases, seen), "}"))
        elif char in aliases and char not in seen:
            count, definition = aliases[char]
            arguments = []
            for _ in range(count):
                value, specification = argument(specification)
                arguments.append(value)
            definition = _COLUMN_PARAMETER.sub(
                lambda match: arguments[int(match[1]) - 1]
                if int(match[1]) <= len(arguments) else match[0], definition)
            result.append(_expand_column_types(definition, aliases, seen | {char}))
        else:
            result.append(char)
    return "".join(result)


def columns(specification, with_math=False):
    """Read standard alignments, paragraph widths, repetitions and X columns."""
    result = []
    math_prefix = ""
    alignment = None
    while specification:
        char, specification = specification[0], specification[1:]
        if char in "lcrX":
            align = alignment or {"l": "left", "c": "center", "r": "right", "X": "left"}[char]
            result.append((align, "", math_prefix))
            math_prefix = ""
            alignment = None
        elif char in "pmb":
            width, specification = argument(specification)
            result.append((alignment or "left", width, math_prefix))
            math_prefix = ""
            alignment = None
        elif char == "*":
            match = re.match(r"\s*(\d+)", specification)
            if match:
                count, specification = match.group(1), specification[match.end():]
            else:
                count, specification = argument(specification)
            repeated, specification = argument(specification)
            result.extend(columns(repeated, with_math=True) * int(count))
        elif char in "@!><":
            modifier, specification = argument(specification)
            if char == ">":
                if re.search(r"\\begin\{math\}|(?<!\\)\$", modifier):
                    math_prefix = " "
                if math_prefix and r"\displaystyle" in modifier:
                    math_prefix = r"\displaystyle "
                alignments = re.findall(r"\\(?:centering|raggedleft|raggedright)\b", modifier)
                if alignments:
                    alignment = {
                        r"\centering": "center",
                        r"\raggedleft": "right",
                        r"\raggedright": "left",
                    }[alignments[-1]]
    return result if with_math else [column[:2] for column in result]


def css_length(value):
    match = re.fullmatch(r"([\d.]+)?\\(?:textwidth|linewidth|columnwidth)", value.strip())
    if match:
        return f"{float(match.group(1) or 1) * 100:g}%"
    return value if re.fullmatch(r"[\d.]+(?:cm|mm|in|pt|em|ex|px|%)", value) else ""


class ThreePartTableSearcher(core.Searcher):
    pattern = re.compile(r"\\begin\{(threeparttable|tablenotes)\}")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        name = match.group(1)
        pre, content, post = begin_end_split(string, rf"\begin{{{name}}}", rf"\end{{{name}}}")
        options, content = optional(content)
        if name == "threeparttable":
            return pre, Wrapped(content, parent), post
        if options:
            report(parent.search_class(core.Document), "tablenotes",
                   "Table note layout options are not reproduced")
        return pre, TableNotes(content, parent), post


class TableNotes(core.Element):
    def __init__(self, content, parent):
        super().__init__("", parent)
        self.children = []
        tokens = re.compile(r"\\(?:begin|end)\{[^}]+\}|\\item(?![A-Za-z])|\\[{}]|[{}]")
        braces = depth = 0
        items = []
        for token in tokens.finditer(content):
            value = token.group()
            if value == "{":
                braces += 1
            elif value == "}":
                braces = max(0, braces - 1)
            elif not braces and value.startswith(r"\begin{"):
                depth += 1
            elif not braces and value.startswith(r"\end{"):
                depth = max(0, depth - 1)
            elif not braces and not depth and value == r"\item":
                items.append(token)
        start = items[0].start() if items else len(content)
        self.children.append(Wrapped(content[:start], self))
        for index, item in enumerate(items):
            end = items[index + 1].start() if index + 1 < len(items) else len(content)
            label, body = optional(content[item.end():end])
            if label:
                self.children.append(Wrapped(label, self, "\n\n<sup>", "</sup> "))
            else:
                self.children.append(core.RawText("\n\n", self))
            self.children.append(Wrapped(body.strip(), self))

    def to_string(self):
        return "\n\n" + "".join(child.to_string() for child in self.children).strip() + "\n\n"


class TableNoteMarkerSearcher(core.Searcher):
    pattern = re.compile(r"\\tnote(?![A-Za-z])")

    def position(self, string):
        match = self.pattern.search(string)
        while match:
            math = next((span for span in CommandSearcher.math_pattern.finditer(string)
                         if span.start() <= match.start() < span.end()), None)
            if math is None:
                return match.start()
            match = self.pattern.search(string, math.end())
        return -1

    def split_and_create(self, string, parent):
        position = self.position(string)
        label, post = argument(string[position + len(r"\tnote"):])
        return string[:position], Wrapped(label, parent, "<sup>", "</sup>"), post


class TableSearcher(core.Searcher):
    pattern = re.compile(r"\\begin\{(tabular\*?|tabularx|tabulary|longtable)\}")

    def __init__(self):
        super().__init__()
        self.column_types = {}
        self.preamble_read = False

    def position(self, string):
        match = self.pattern.search(string)
        # Generic command filters may consume declarations before the table.
        _read_column_types(string[:match.start()] if match else string, self.column_types)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        name = match.group(1)
        if not self.preamble_read:
            preamble_types = {}
            document = parent.search_class(core.Document)
            _read_column_types(getattr(document, "source_preamble", ""), preamble_types)
            self.column_types = {**preamble_types, **self.column_types}
            self.preamble_read = True
        _read_column_types(string[:match.start()], self.column_types)
        pre, content, post = begin_end_split(string, rf"\begin{{{name}}}", rf"\end{{{name}}}")
        _, content = optional(content)
        width = ""
        if name in ("tabularx", "tabulary", "tabular*"):
            width, content = argument(content)
        _, content = optional(content)
        specification, content = argument(content)
        column_types = self.column_types
        if name == "tabulary":
            column_types = {"L": (0, "l"), "C": (0, "c"), "R": (0, "r"),
                            "J": (0, "l"), **column_types}
        specification = _expand_column_types(specification, column_types)
        return pre, Table(content, parent, specification, width, name == "longtable"), post


class Table(core.Element):
    def __init__(self, content, parent, specification, width, longtable=False):
        super().__init__("", parent)
        self.columns = columns(specification, with_math=True)
        self.width = width
        self.longtable = longtable
        self.children = []
        document = parent.search_class(core.Document)
        self.prefix = None
        # longtable can carry its own caption and target.
        caption = re.search(r"\\caption\*?(?![A-Za-z])", content)
        if caption:
            _, rest = optional(content[caption.end():])
            _, rest = argument(rest)
            caption_text = content[caption.start():len(content) - len(rest)]
            if longtable:
                # Caption labels precede the header row. Parsing them as a
                # cell can wrap the label in math and lose the table target.
                labels = re.match(r"(?:\s*\\label\s*\{[^{}]*\})+", rest)
                if labels:
                    caption_text = labels[0] + caption_text
                    rest = rest[labels.end():]
            self.prefix = Wrapped(caption_text, self)
            self.children.append(self.prefix)
            content = content[:caption.start()] + rest
        # Keep the first header, omit repetitions intended for subsequent pages.
        if r"\endfirsthead" in content:
            first, rest = content.split(r"\endfirsthead", 1)
            if r"\endhead" in rest:
                _, rest = rest.split(r"\endhead", 1)
            content = first + rest
        content = re.sub(r"\\(?:endhead|endfoot|endlastfoot)\b", "", content)
        content = re.sub(r"\\tabularnewline\b", lambda _: r"\\", content)
        content = re.sub(r"\\specialrule\s*(?:\{[^{}]*\}\s*){3}", "", content)
        # A zero-width strut adds vertical space but must not hide a following
        # multirow or multicolumn command from the cell parser.
        content = re.sub(r"\\rule\s*(?:\[[^\]]*\])?\s*\{0+(?:\.0+)?(?:pt|em|ex|cm|mm|in)?\}\s*\{[^{}]*\}", "", content)
        content = re.sub(r"\\(?:hline|toprule|midrule|bottomrule)(?:\s*\[[^]]*\])?", "", content)
        content = re.sub(r"\\(?:cline|cmidrule)(?:\([^)]*\))?\s*\{[^}]*\}", "", content)
        self.rows = []
        occupied = {}
        for row_number, row in enumerate(split_top_level(content, r"\\")):
            if not row.strip():
                continue
            cells = []
            column = 0
            for raw in split_top_level(row, "&"):
                colspan = rowspan = 1
                alignment = None
                value = raw.strip()
                # A placeholder beneath a multirow occupies a source column.
                if occupied.get(column, -1) > row_number and not value:
                    column += 1
                    continue
                while occupied.get(column, -1) > row_number:
                    column += 1
                while value.startswith((r"\multicolumn", r"\multirow")):
                    multi_column = value.startswith(r"\multicolumn")
                    command = r"\multicolumn" if multi_column else r"\multirow"
                    rest = value[len(command):]
                    _, rest = optional(rest)
                    count, rest = argument(rest)
                    if not multi_column:
                        _, rest = optional(rest)
                    if not multi_column and rest.lstrip().startswith(("*", "=")):
                        # The natural-width and column-width tokens may be
                        # supplied without braces, e.g. \multirow{3}*{...}.
                        layout, rest = rest.lstrip()[0], rest.lstrip()[1:]
                    else:
                        layout, rest = argument(rest)
                    if not multi_column:
                        _, rest = optional(rest)
                    inner, rest = argument(rest)
                    if multi_column:
                        colspan = int(count)
                        alignment = columns(layout, with_math=True)
                    else:
                        rowspan = int(count)
                        if rowspan < 1:
                            report(document, command, "Only positive integer row spans are supported")
                            rowspan = 1
                    value = inner + rest
                alignments = alignment or self.columns[column:column + 1]
                align, cell_width, math = alignments[0] if alignments else ("left", "", False)
                if math and value:
                    value = "$" + math + value + "$"
                cell = Wrapped(value.replace(r"\&", "&"), self)
                self.children.append(cell)
                cells.append((cell, colspan, rowspan, align, cell_width))
                if rowspan > 1:
                    for position in range(column, column + colspan):
                        occupied[position] = row_number + rowspan
                column += colspan
            self.rows.append(cells)

    def to_string(self):
        # Ordinary tables retain the portable list-table representation.
        advanced = bool(css_length(self.width)) or any(
            span != 1 or rows != 1 or align != "left" or width
            for row in self.rows for _, span, rows, align, width in row)
        prefix = self.prefix.to_string() if self.prefix else ""
        if not advanced:
            rows = []
            for row in self.rows:
                rows.append("* " + "\n  ".join("- " + cell.to_string().strip().replace("\n", "\n    ")
                                              for cell, *_ in row))
            fence = ":" * max(3, self._max_child_colon_count + 1)
            return prefix + f"\n\n{fence}{{list-table}}\n:header-rows: 0\n\n" + "\n".join(rows) + f"\n{fence}\n\n"
        width = css_length(self.width)
        style = f' style="width: {width}"' if width else ""
        output = [prefix, f'\n\n<table class="pytexmd-table"{style}>\n']
        for row in self.rows:
            output.append("<tr>\n")
            for cell, colspan, rowspan, alignment, width in row:
                style = "text-align: " + alignment
                if css_length(width):
                    style += "; width: " + css_length(width)
                output.append(f'<td colspan="{colspan}" rowspan="{rowspan}" style="{escape(style)}">\n\n')
                output.append(cell.to_string().strip() + "\n\n</td>\n")
            output.append("</tr>\n")
        output.append("</table>\n\n")
        return "".join(output)

    def _after_finish_up(self):
        if self.parent is not None:
            self.parent._propagate_colon_count(max(3, self._max_child_colon_count + 1))
