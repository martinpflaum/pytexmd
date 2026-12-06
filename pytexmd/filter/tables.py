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


def columns(specification, with_math=False):
    """Read standard alignments, paragraph widths, repetitions and X columns."""
    result = []
    math_prefix = ""
    while specification:
        char, specification = specification[0], specification[1:]
        if char in "lcrX":
            result.append(({"l": "left", "c": "center", "r": "right", "X": "left"}[char], "", math_prefix))
            math_prefix = ""
        elif char in "pmb":
            width, specification = argument(specification)
            result.append(("left", width, math_prefix))
            math_prefix = ""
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
    pattern = re.compile(r"\\begin\{(tabular\*?|tabularx|longtable)\}")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        name = match.group(1)
        pre, content, post = begin_end_split(string, rf"\begin{{{name}}}", rf"\end{{{name}}}")
        _, content = optional(content)
        width = ""
        if name in ("tabularx", "tabular*"):
            width, content = argument(content)
        _, content = optional(content)
        specification, content = argument(content)
        return pre, Table(content, parent, specification, width), post


class Table(core.Element):
    def __init__(self, content, parent, specification, width):
        super().__init__("", parent)
        self.columns = columns(specification, with_math=True)
        self.width = width
        self.children = []
        document = parent.search_class(core.Document)
        self.prefix = None
        # longtable can carry its own caption and target.
        caption = re.search(r"\\caption\*?(?![A-Za-z])", content)
        if caption:
            _, rest = optional(content[caption.end():])
            _, rest = argument(rest)
            consumed = len(content) - len(rest)
            self.prefix = Wrapped(content[caption.start():consumed], self)
            self.children.append(self.prefix)
            content = content[:caption.start()] + rest
        # Keep the first header, omit repetitions intended for subsequent pages.
        if r"\endfirsthead" in content:
            first, rest = content.split(r"\endfirsthead", 1)
            if r"\endhead" in rest:
                _, rest = rest.split(r"\endhead", 1)
            content = first + rest
        content = re.sub(r"\\(?:endhead|endfoot|endlastfoot)\b", "", content)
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
