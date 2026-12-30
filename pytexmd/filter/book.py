"""Book structure, presentation commands, and optional LaTeX counters."""

import re
import unicodedata
from collections import defaultdict

from . import core, equations, text, figures, tables, enumitem
from .extended import Block, DiagramMath, argument, optional


_LAYOUT = {
    "title": 1, "subtitle": 1, "author": 1, "date": 1, "publishers": 1,
    "maketitle": 0, "tableofcontents": 0, "listoffigures": 0, "listoftables": 0,
    "addcontentsline": 3, "addtocontents": 2, "phantomsection": 0,
    "pagenumbering": 1, "pagestyle": 1, "thispagestyle": 1,
    "ihead": 1, "chead": 1, "ohead": 1, "ifoot": 1, "cfoot": 1, "ofoot": 1,
    "markboth": 2, "markright": 1, "newpage": 0, "clearpage": 0, "cleardoublepage": 0,
    "enlargethispage": 1, "vspace": 1, "vskip": 0, "smallskip": 0,
    "medskip": 0, "bigskip": 0, "samepage": 0, "nopagebreak": 0, "pagebreak": 0,
    "mathversion": 1, "setlength": 2, "addtolength": 2,
    "bibliography": 1, "bibliographystyle": 1, "nocite": 1,
    "index": 1, "printindex": 0, "tightlist": 0, "lixo": 1,
    "fontfamily": 1, "fontsize": 2, "sectionmark": 1, "vfill": 0,
}
_DECLARATIONS = {
    "scshape": "", "upshape": "", "normalfont": "", "rmfamily": "",
    "tiny": "", "small": "", "footnotesize": "", "normalsize": "", "large": "",
    "Large": "", "LARGE": "", "huge": "", "Huge": "",
    "textcopyright": "©", "copyright": "©", "textregistered": "®",
    "ldots": "…", "dots": "…", "textbackslash": "\\",
    "sffamily": "", "sf": "", "ttfamily": "", "selectfont": "",
    "TeX": "TeX", "LaTeX": "LaTeX", "LaTeXe": "LaTeX2e", "S": "§", "P": "¶",
    "quad": "\u2003", "qquad": "\u2003\u2003", "textemdash": "—", "textendash": "–",
    "newline": "\\\n",
    "par": "\n\n",
}
_COUNTER_COMMANDS = {
    "frontmatter": 0, "mainmatter": 0, "matinmatter": 0, "backmatter": 0, "appendix": 0,
    "numberwithin": 2, "counterwithin": 2, "@addtoreset": 2,
    "setcounter": 2, "addtocounter": 2,
    "stepcounter": 1, "refstepcounter": 1, "renewcommand": 2,
}
_SECTION_LEVEL = {name[1:]: index - 1 for index, name in enumerate(core.SECTION_LIKE_COMMANDS)}
_PRINT_COUNTER = re.compile(r"\\(arabic|Roman|roman|Alph|alph)\{([A-Za-z]+)\}|\\the([A-Za-z]+)")
_ACCENT = re.compile(r"""\\(['`"^~=.]|[cvuH](?=[\s{]))\s*(?:\{([A-Za-z])\}|([A-Za-z]))""")
_ACCENTS = dict(zip("'`\"^~=.cvuH", "\u0301\u0300\u0308\u0302\u0303\u0304\u0307\u0327\u030c\u0306\u030b"))
_LETTERS = {"aa": "å", "AA": "Å", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ", "ss": "ß"}


def _accent(mark, letter):
    return unicodedata.normalize("NFC", letter + _ACCENTS[mark])


def readable_title(value):
    """Render plain heading typography without dropping inline math."""
    pieces = re.split(r"(?<!\\)(\$[^$]+\$)", value)
    for index in range(0, len(pieces), 2):
        prose = pieces[index]
        prose = re.sub(r"\\\\(?:\[[^]]*\])?", " ", prose)
        prose = re.sub(r"\\and\b", " and ", prose)
        prose = re.sub(r"\\(?:" + "|".join(name for name, value in _DECLARATIONS.items() if not value) + r")\b", "", prose)
        prose = re.sub(r"\\(?:textnormal|textrm|textup|textbf|emph|textit|textsc)\s*\{([^{}]*)\}", r"\1", prose)
        prose = re.sub(r"\{?\\(aa|AA|ae|AE|oe|OE|ss)\b\}?", lambda m: _LETTERS[m[1]], prose)
        prose = _ACCENT.sub(lambda m: _accent(m[1], m[2] or m[3]), prose)
        pieces[index] = prose.replace("~", " ").replace("{", "").replace("}", "")
    return " ".join("".join(pieces).split())


class CounterCommand(core.RawText):
    def __init__(self, parent, name, args):
        super().__init__("", parent)
        self.command = name
        self.arguments = args


class HtmlOnlyBoundary(core.RawText):
    def __init__(self, parent, begin):
        super().__init__("", parent)
        self.begin = begin


class HtmlOnlyBoundarySearcher(core.Searcher):
    pattern = re.compile(r"\\(begin|end)\s*\{htmlonly\}")

    def position(self, source):
        match = self.pattern.search(source)
        return match.start() if match else -1

    def split_and_create(self, source, parent):
        match = self.pattern.search(source)
        return source[:match.start()], HtmlOnlyBoundary(parent, match[1] == "begin"), source[match.end():]


class ProseSymbolSearcher(core.Searcher):
    pattern = re.compile(
        r"(?P<linebreak>\\\\(?:\s*\[[^]\n]+\])?)"
        r"|(?P<accent>" + _ACCENT.pattern + r")"
        r"|\\(?P<letter>aa|AA|ae|AE|oe|OE|ss)(?![A-Za-z])"
        r"|(?P<space>(?<!\\)~)"
        r"|(?P<quote>``|'')"
    )

    def position(self, source):
        match = self.pattern.search(source)
        return match.start() if match else -1

    def split_and_create(self, source, parent):
        match = self.pattern.search(source)
        if match["linebreak"]:
            value = "\\\n"
        elif match["accent"]:
            accent = _ACCENT.fullmatch(match["accent"])
            value = _accent(accent[1], accent[2] or accent[3])
        elif match["letter"]:
            value = _LETTERS[match["letter"]]
        elif match["space"]:
            value = "\u00a0"
        else:
            value = "“" if match["quote"] == "``" else "”"
        return source[:match.start()], core.RawText(value, parent), source[match.end():]


class LegacyFontGroupSearcher(core.Searcher):
    pattern = re.compile(r"(?<!\\)\{\s*\\(it|bf)(?![A-Za-z])")
    switches = re.compile(
        r"\\(?:it|bf|rm|sf|tt|sl|sc|em|normalfont|rmfamily|sffamily|ttfamily|"
        r"itshape|upshape|slshape|scshape|bfseries|mdseries|fontfamily|fontseries|"
        r"fontshape|selectfont|begin|end|begingroup|endgroup|par)(?![A-Za-z])"
    )

    def find(self, source):
        blocked_until = 0
        for match in self.pattern.finditer(source):
            if match.start() < blocked_until:
                continue
            try:
                content, rest = argument(source[match.start():])
            except ValueError:
                continue
            body = content[match.end() - match.start() - 1:].lstrip()
            if not self.switches.search(body) and not re.search(r"\n\s*\n", body):
                return match, body, rest
            blocked_until = len(source) - len(rest)
        return None

    def position(self, source):
        found = self.find(source)
        return found[0].start() if found else -1

    def split_and_create(self, source, parent):
        match, body, rest = self.find(source)
        if parent.search_on_func(lambda node: isinstance(node, (text.Textbf, text.Textit, text.Emph))):
            from .extended import report
            report(parent.search_class(core.Document), "\\" + match[1],
                   "Legacy font reset inside formatted text was not converted")
            return source[:match.start()], core.RawText(source[match.start():len(source) - len(rest)], parent), rest
        element = text.Textit if match[1] == "it" else text.Textbf
        return source[:match.start()], element(body, parent), rest


class BookCommandSearcher(core.Searcher):
    pattern = re.compile(
        r"\\(?P<name>" + "|".join(sorted(
            _LAYOUT.keys() | _COUNTER_COMMANDS.keys() | _DECLARATIONS.keys()
            | {"mbox", "textnormal", "textrm", "textup", "textsf", "text", "marginpar", "bfseries"},
            key=len, reverse=True,
        )) + r")\*?(?![A-Za-z])"
    )

    def position(self, source):
        match = self.pattern.search(source)
        return match.start() if match else -1

    def split_and_create(self, source, parent):
        match = self.pattern.search(source)
        name, rest = match["name"], source[match.end():]
        if name == "counterwithin" and match[0].endswith("*"):
            name = "@addtoreset"
        before = source[:match.start()]
        if name in _DECLARATIONS:
            return before, core.RawText(_DECLARATIONS[name], parent), rest
        if name == "bfseries":
            depth = 0
            stop = len(rest)
            for token in re.finditer(r"\\[{}]|[{}]", rest):
                if token[0] == "{":
                    depth += 1
                elif token[0] == "}":
                    if not depth:
                        stop = token.start()
                        break
                    depth -= 1
            return before, text.Textbf(rest[:stop], parent), rest[stop:]
        if name in {"mbox", "textnormal", "textrm", "textup", "textsf", "text", "marginpar"}:
            if name == "marginpar":
                _, rest = optional(rest)
            if rest.lstrip().startswith("{"):
                value, rest = argument(rest)
                if name == "marginpar":
                    return before, Block(value, parent, "note"), rest
                return before, core.Undefined(value, parent), rest
            return before, core.RawText(match[0], parent), rest
        if name == "renewcommand":
            # Only counter representations are interpreted here.
            command = re.match(r"\s*(?:\{\\the([A-Za-z]+)\}|\\the([A-Za-z]+))\s*(?=\{)", rest)
            if command is None:
                layout = re.match(r"\s*(?:\{\\(?:contents|bib|ref|figure|table)name\}|"
                                  r"\\(?:contents|bib|ref|figure|table)name)\s*(?=\{)", rest)
                if layout:
                    _, rest = argument(rest[layout.end():])
                    return before, core.RawText("", parent), rest
                return before, core.RawText(match[0], parent), rest
            value, rest = argument(rest[command.end():])
            return before, CounterCommand(parent, name, (command[1] or command[2], value)), rest
        _, rest = optional(rest)
        args = []
        for _ in range(_LAYOUT.get(name, _COUNTER_COMMANDS.get(name, 0))):
            if not rest.lstrip().startswith("{"):
                return before, core.RawText(match[0], parent), source[match.end():]
            value, rest = argument(rest)
            args.append(value)
        if name in _COUNTER_COMMANDS:
            return before, CounterCommand(parent, name, args), rest
        document = parent.search_class(core.Document)
        if name in {"title", "subtitle", "author"}:
            document.title_metadata.setdefault(name, args[0])
        elif name == "bibliographystyle":
            document.bibliography_style = args[0].strip().lower()
        elif name == "nocite":
            keys = [key.strip() for key in args[0].split(",") if key.strip()]
            if "*" in keys:
                document.bibliography_show_all = True
            else:
                document.bibliography_extra_keys.extend(keys)
        return before, core.RawText("", parent), rest


def _format_counter(value, style):
    if style in {"Alph", "alph", "Roman", "roman"} and value == 0:
        return ""
    if style in {"Alph", "alph"} and 1 <= value <= 26:
        return chr((ord("A") if style == "Alph" else ord("a")) + value - 1)
    if style in {"Roman", "roman"} and 0 < value < 4000:
        result = []
        for number, letters in (
            (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"),
            (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
            (5, "V"), (4, "IV"), (1, "I"),
        ):
            count, value = divmod(value, number)
            result.append(letters * count)
        numeral = "".join(result)
        return numeral if style == "Roman" else numeral.lower()
    return str(value)


class BookCounters:
    """Interpret common section/theorem counters before MyST is split."""

    def __init__(self, preamble, document, theorems, appendix_counter_formats=None):
        self.values = defaultdict(int)
        # \let\c@equation\c@thm shares the count register, but not
        # the printed format or the list of dependent counters.
        self.registers = {}
        for alias, target in re.findall(r"\\let\s*\\c@([A-Za-z]+)\s*=?\s*\\c@([A-Za-z]+)", preamble):
            self.registers[alias] = self.registers.get(target, target)
        document_class = re.search(r"\\documentclass(?:\s*\[[^]]*\])?\s*\{([^{}]+)\}", preamble)
        class_name = document_class[1].strip() if document_class else ""
        self.standard_chapter_counters = class_name in {"book", "report"}
        if class_name in {"book", "report", "article"}:
            has_chapters = class_name != "article"
        else:
            has_chapters = any(
                isinstance(node, core.SectionLike) and node.command_name.startswith(r"\chapter")
                for node in document.all_childs()
            )
        self.has_chapters = has_chapters
        self.values["secnumdepth"] = 2 if has_chapters else 3
        self.within = {
            "subsection": "section", "subsubsection": "subsection",
            "paragraph": "subsubsection", "subparagraph": "paragraph",
        }
        if self.values["secnumdepth"] == 2:
            self.within.update(section="chapter", equation="chapter", figure="chapter", table="chapter")
        for theorem in theorems:
            if theorem.counter == theorem.theorem_env_name and theorem.enum_parent_class:
                self.within[theorem.counter] = theorem.enum_parent_class
        self.extra_resets = defaultdict(set)
        self.representations = {"part": r"\Roman{part}"}
        self.mainmatter = True
        self.matter = ""
        self.appendix_counter_formats = appendix_counter_formats or {}
        self.elsarticle = class_name == "elsarticle"
        self.heading_formats = {}
        self.para_counter = re.search(
            r"\\(?:newcommand|renewcommand)\*?\s*(?:\{\\para\}|\\para)(?![A-Za-z])"
            r"(?:(?!\\(?:newcommand|renewcommand)|\n\n).)*?\\refstepcounter\{([A-Za-z]+)\}",
            preamble, re.DOTALL,
        )
        preamble = re.sub(r"\\def\s*(?=\\theequation\s*\{)", lambda _: r"\renewcommand", preamble)
        preamble_pattern = re.compile(
            r"\\(?:numberwithin|counterwithin\*?|@addtoreset|setcounter)\s*\{|"
            r"\\renewcommand\*?\s*(?:\{\\the[A-Za-z]+\}|\\the[A-Za-z]+)\s*\{"
        )
        searcher = BookCommandSearcher()
        # A redefinition nested in a heading wrapper takes effect when the
        # heading is used, not when its wrapper is declared.
        wrappers = {m.end(): m[1] for m in re.finditer(
            r"\\renewcommand\*?\s*\{\\(section|subsection|subsubsection)\}\s*\{\s*"
            r"(?=\\renewcommand\*?\s*\{?\\theequation\b)", preamble
        )}
        for match in preamble_pattern.finditer(preamble):
            _, command, _ = searcher.split_and_create(preamble[match.start():], document)
            if isinstance(command, CounterCommand):
                if match.start() in wrappers:
                    self.heading_formats[wrappers[match.start()]] = command
                else:
                    self.apply(command)

    def apply(self, node):
        name, args = node.command, node.arguments
        if name == "matinmatter":
            name = "mainmatter"
        if name in ("frontmatter", "mainmatter", "backmatter"):
            self.mainmatter = name == "mainmatter"
            self.matter = name
        elif name == "appendix":
            self.matter = name
            counter = "chapter" if self.has_chapters else "section"
            self.values[self.registers.get(counter, counter)] = 0
            self.values["section" if counter == "chapter" else "subsection"] = 0
            self.representations[counter] = rf"\Alph{{{counter}}}"
            if self.elsarticle:
                self.within["equation"] = "section"
                self.representations["equation"] = r"\thesection.\arabic{equation}"
            self.representations.update(self.appendix_counter_formats)
        elif name == "@addtoreset":
            self.extra_resets[args[1]].add(args[0])
        elif name in ("numberwithin", "counterwithin"):
            if args[0] != args[1]:
                previous = self.within.get(args[0])
                if previous:
                    self.extra_resets[previous].add(args[0])
                self.within[args[0]] = args[1]
                self.representations[args[0]] = rf"\the{args[1]}.\arabic{{{args[0]}}}"
        elif name == "renewcommand":
            self.representations[args[0]] = args[1]
        elif name in ("setcounter", "addtocounter") and re.fullmatch(r"[+-]?\d+", args[1].strip()):
            register = self.registers.get(args[0], args[0])
            if name == "setcounter":
                self.values[register] = int(args[1])
            else:
                self.values[register] += int(args[1])
        elif name in ("stepcounter", "refstepcounter"):
            self.step(args[0])

    def step(self, counter):
        self.values[self.registers.get(counter, counter)] += 1
        pending = [counter]
        seen = {counter}
        while pending:
            parent = pending.pop()
            children = {child for child, within in self.within.items() if within == parent}
            for child in children | self.extra_resets[parent]:
                if child not in seen:
                    self.values[self.registers.get(child, child)] = 0
                    pending.append(child)
                    seen.add(child)
        return self.print_number(counter)

    def print_number(self, counter, seen=frozenset()):
        value = self.values[self.registers.get(counter, counter)]
        if counter in seen:
            return str(value)
        seen = seen | {counter}
        if counter in self.representations:
            return _PRINT_COUNTER.sub(
                lambda m: self.print_number(m[3], seen) if m[3]
                else _format_counter(self.values[self.registers.get(m[2], m[2])], m[1]),
                self.representations[counter],
            ).strip()
        parent = self.within.get(counter)
        if (self.standard_chapter_counters and counter in {"equation", "figure", "table"}
                and parent == "chapter" and self.values["chapter"] <= 0):
            return str(value)
        prefix = f"{self.print_number(parent, seen)}." if parent else ""
        return prefix + str(value)

    def number_document(self, document, pdf_labels=None):
        labels = core.labels_for(document)
        pdf_numbers = {target: number for key, number in (pdf_labels or {}).items()
                       for target in labels.targets.get(key, ())}

        from ..audit import active
        audit = active.get()

        def printed_number(number, targets):
            result = None
            for target in targets:
                if not target:
                    continue
                if audit and number:
                    audit.compare(target.rsplit("_", 1)[0], number, pdf_numbers.get(target))
                if result is None and target in pdf_numbers:
                    result = pdf_numbers[target]
            return number if result is None else result

        def float_targets(owner):
            return [label.target for label in owner.all_childs()
                    if isinstance(label, figures.FloatLabel) and label.owner is owner]

        # A main caption can come before or after its subfigures. Resolve
        # their references once the parent has received its printed number.
        panels = defaultdict(list)

        def number_panels(owner):
            for index, (panel, caption) in enumerate(panels.pop(owner), 1):
                letter = _format_counter(index, "alph")
                caption.kind, caption.number = panel.kind, letter
                suffix = f"({letter})" if panel.legacy_subfigure else letter
                targets = float_targets(panel)
                reference = printed_number(owner.number + suffix, targets)
                for target in targets:
                    labels.names[target] = reference

        def statement_number(counter, statement):
            targets = list(statement.body_labels)
            targets.extend(child.target for child in statement.children or ()
                           if isinstance(child, text.ProofLabel))
            return printed_number(self.step(counter), targets)

        current = ""
        subequations_labels = []
        enumeration_values = []
        htmlonly_depth = 0
        htmlonly_warned = False

        def visit(node):
            nonlocal current, htmlonly_depth, htmlonly_warned
            if isinstance(node, HtmlOnlyBoundary):
                if node.begin:
                    htmlonly_depth += 1
                elif htmlonly_depth:
                    htmlonly_depth -= 1
                else:
                    from .extended import report
                    report(document, "htmlonly", "Unmatched end; content was preserved")
                return
            if htmlonly_depth:
                if not htmlonly_warned and isinstance(node, (
                    CounterCommand, core.SectionLike, figures.CaptionElement,
                    text.TheoremElement, text.ParaElement, equations.DefaultEquation,
                    equations.SubequationsBoundary, DiagramMath, figures.FloatLabel,
                    text.ProofLabel, enumitem.Enumeration,
                )):
                    from .extended import report
                    report(document, "htmlonly", "Content was preserved; its LaTeX counter effects and numbering were omitted")
                    htmlonly_warned = True
                for child in node.children or ():
                    visit(child)
                return
            saved = current
            scoped = isinstance(node, (figures.FloatElement, text.TheoremElement, text.Proof,
                                       enumitem.Enumeration, enumitem.Itemize,
                                       equations.DefaultEquation, DiagramMath)) or (
                isinstance(node, tables.Table) and node.longtable)
            if isinstance(node, enumitem.Enumeration):
                enumeration_values.append("")
            if isinstance(node, equations.SubequationsBoundary):
                if node.begin:
                    subequations_labels.append(current)
                node.apply_counters(self)
                if node.begin:
                    current = self.print_number("parentequation")
                elif subequations_labels:
                    current = subequations_labels.pop()
            elif isinstance(node, CounterCommand):
                self.apply(node)
                if node.command == "refstepcounter":
                    current = self.print_number(node.arguments[0])
            elif isinstance(node, tables.Table) and node.longtable:
                current = printed_number(self.step("table"), float_targets(node))
            elif isinstance(node, figures.CaptionElement) and not node.starred:
                owner = node.search_on_func(lambda item: isinstance(item, figures.FloatElement)
                                            or isinstance(item, tables.Table) and item.longtable)
                if isinstance(owner, figures.FloatElement) and owner.kind in {"figure", "table", "algorithm"}:
                    current = owner.number = printed_number(self.step(owner.kind), float_targets(owner))
                    node.kind, node.number = owner.kind, current
                elif isinstance(owner, figures.FloatElement) and owner.kind in {"subfigure", "subtable"}:
                    outer = owner.parent.search_class(figures.FloatElement)
                    if outer is not None and owner.kind == "sub" + outer.kind:
                        panels[outer].append((owner, node))
                elif isinstance(owner, tables.Table):
                    node.kind, node.number = "table", current
            elif isinstance(node, figures.FloatLabel):
                labels.names[node.target] = current
            elif isinstance(node, core.SectionLike):
                node.matter = self.matter
                if node.is_numbered():
                    counter = node.command_name[1:]
                    if counter in self.heading_formats:
                        self.apply(self.heading_formats[counter])
                    if (self.mainmatter or counter != "chapter") and _SECTION_LEVEL[counter] <= self.values["secnumdepth"]:
                        current = node.number = printed_number(self.step(counter), node.section_labels)
                for target in node.section_labels:
                    labels.names[target] = current
            elif isinstance(node, text.ParaElement) and self.para_counter:
                current = node.number = statement_number(self.para_counter[1], node)
            elif isinstance(node, text.TheoremElement) and node.counter:
                current = node.number = statement_number(node.counter, node)
            elif isinstance(node, enumitem.EnumerationItem):
                if node.index is not None:
                    owner = node.search_class(enumitem.Enumeration)
                    depth = len(enumeration_values) - 1
                    style = ("arabic", "alph", "roman", "Alph")[min(depth, 3)]
                    value = _format_counter(node.index, style)
                    enumeration_values[depth] = value
                    if owner.ref_pattern is not None:
                        current = enumitem.parse_label_pattern(owner.ref_pattern, node.index)
                    elif owner.custom_label:
                        current = node.enum_item.strip()
                    else:
                        prefix = enumeration_values[0] if depth else ""
                        if depth >= 2:
                            prefix += f"({enumeration_values[1]})"
                        if depth >= 3:
                            prefix += enumeration_values[2]
                        current = prefix + value
                if node.label:
                    current = printed_number(current, (node.label,))
                    labels.names[node.label] = current
            elif isinstance(node, equations.DefaultEquation) and (node.numberable or node.manual_step):
                node.apply_numbers(lambda: self.step("equation"), printed_number, document.equation_refs)
            elif isinstance(node, DiagramMath):
                node.apply_numbers(lambda: self.step("equation"), printed_number, document.equation_refs)
            elif isinstance(node, text.ProofLabel):
                labels.names[node.target] = current
            for child in node.children or ():
                visit(child)
            if node in panels and node.number:
                number_panels(node)
            if isinstance(node, enumitem.Enumeration):
                enumeration_values.pop()
            if scoped:
                current = saved

        visit(document)
        if audit and pdf_labels is not None:
            audit.numbering["unchecked"] = sorted(set(pdf_labels) - audit.numbering["compared"].keys())
        labels.names.update(pdf_numbers)
        if htmlonly_depth:
            from .extended import report
            report(document, "htmlonly", "Unmatched begin; content was preserved and subsequent LaTeX counter effects were omitted")
