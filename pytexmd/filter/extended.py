"""Text, code, link, note, citation and diagram conversion helpers."""

import re
import warnings
from dataclasses import dataclass
from uuid import uuid4

from . import core
from .splitting import begin_end_split, split_on_first_brace


class ConversionWarning(UserWarning):
    """A construct could not be represented faithfully in the output."""


@dataclass(frozen=True)
class Diagnostic:
    construct: str
    message: str


def report(document, construct, message):
    document.diagnostics.append(Diagnostic(construct, message))
    warnings.warn(f"{construct}: {message}", ConversionWarning, stacklevel=2)


def argument(text, opening="{", closing="}"):
    """Read a balanced argument, respecting escaped delimiters."""
    text = text.lstrip()
    if not text.startswith(opening):
        raise ValueError(f"Expected {opening!r} argument near {text[:40]!r}")
    depth = 0
    braces = 0
    escaped = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if opening == "[":
            if char == "{":
                braces += 1
            elif char == "}":
                braces -= 1
            if braces:
                continue
        if char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return text[1:index], text[index + 1:]
    raise ValueError(f"Unclosed {opening!r} argument")


def optional(text):
    if text.lstrip().startswith("["):
        return argument(text, "[", "]")
    return "", text


def citation_affix(text):
    """Render LaTeX notes without nested braces in bibtex role targets.

    Sphinx citation affixes are plain text and their grammar forbids braces
    inside the outer affix group, including braces used by TeX mathematics.
    """
    text = re.sub(r"\\([SP])(?![A-Za-z])", lambda match: {"S": "§", "P": "¶"}[match.group(1)], text)
    text = re.sub(r"\\(?:text|textrm|textnormal|textbf|textit|emph|mathrm)\s*\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\\[,;: ]", " ", text).replace(r"\!", "")
    text = text.replace("~", " ").replace("$", "")
    # Remaining groups cannot occur in a citation target; parentheses retain
    # their grouping without accidentally becoming additional citation keys.
    return text.replace("{", "(").replace("}", ")").replace("`", "'")


def code_span(content):
    longest = max((len(m.group()) for m in re.finditer(r"`+", content)), default=0)
    fence = "`" * (longest + 1)
    padding = " " if content.startswith("`") or content.endswith("`") else ""
    return fence + padding + content + padding + fence


def code_block(content, language=""):
    longest = max((len(m.group()) for m in re.finditer(r"`+", content)), default=2)
    fence = "`" * max(3, longest + 1)
    language = re.sub(r"[^\w+-]", "", language)
    return f"\n\n{fence}{language}\n{content.strip(chr(10) + chr(13))}\n{fence}\n\n"


def protect_literals(source, render=True):
    """Hide code and drawings before comment stripping and macro expansion.

    Return opaque tokens and their already-rendered MyST replacements.
    """
    protected = {}
    prefix = "PYTEXMDLITERAL" + uuid4().hex.upper()
    pattern = re.compile(
        r"(?m)(?<!\\)%[^\n]*|\\begin\{(verbatim\*?|lstlisting|minted|tikzpicture|tikzcd|tikzfadingfrompicture)\}"
        r"|\\verb\*?(?![A-Za-z])|\\tikz(?![A-Za-z])|\\texttt(?![A-Za-z])"
        r"|\\(?:href|url)(?![A-Za-z])")
    drawings = []
    output = []
    while match := pattern.search(source):
        output.append(source[:match.start()])
        if match.group().startswith("%"):
            output.append(match.group())
            source = source[match.end():]
            continue
        # Text/code commands occurring inside mathematics belong to MathJax.
        math = next((math for math in CommandSearcher.math_pattern.finditer(source)
                     if math.start() <= match.start() < math.end()), None)
        if math is not None and not match.group(1) and match.group() != r"\tikz":
            output.append(source[match.start():math.end()])
            source = source[math.end():]
            continue
        original = source[match.start():]
        rest = source[match.end():]
        env = match.group(1)
        if env:
            options = ""
            language = ""
            if env in ("minted", "lstlisting"):
                options, rest = optional(rest)
                if env == "minted":
                    language, rest = argument(rest)
                else:
                    language_match = re.search(r"\blanguage\s*=\s*\{?([\w+-]+)", options)
                    language = language_match.group(1).lower() if language_match else ""
            end = rf"\end{{{env}}}"
            if end not in rest:
                raise ValueError(f"Missing {end}")
            content, source = rest.split(end, 1)
            if env.startswith("tikz"):
                content = rf"\begin{{{env}}}" + content + rf"\end{{{env}}}"
                rendered = "\n\n```{tikz}\n\n" + content + "\n```\n\n"
            else:
                rendered = code_block(content, language)
        elif match.group().startswith(r"\verb"):
            if not rest or rest[0].isspace():
                raise ValueError("\\verb requires a non-whitespace delimiter")
            delimiter = rest[0]
            end = rest.find(delimiter, 1)
            if end == -1:
                raise ValueError("Unterminated \\verb")
            rendered, source = code_span(rest[1:end]), rest[end + 1:]
        elif match.group() in (r"\href", r"\url"):
            content, source = argument(rest)
            token = prefix + str(len(protected)) + "END"
            protected[token] = content
            output.append(match.group() + "{" + token + "}")
            continue
        elif match.group() == r"\texttt":
            content, source = argument(rest)
            rendered = code_span(content)
        else:
            options, rest = optional(rest)
            if rest.lstrip().startswith("{"):
                content, source = argument(rest)
            else:
                end = rest.find(";")
                if end == -1:
                    raise ValueError("Inline TikZ requires a group or terminating semicolon")
                content, source = rest[:end + 1], rest[end + 1:]
            drawing = r"\tikz" + ("[" + options + "]" if options else "") + "{" + content + "}"
            rendered = "{tikz}`" + drawing + "`"
        token = prefix + str(len(protected)) + "END"
        protected[token] = rendered if render else original[:len(original) - len(source)]
        if (env and env.startswith("tikz")) or match.group() == r"\tikz":
            drawings.append(token)
        output.append(token)
    output.append(source)
    tokenized = "".join(output)
    if render:
        libraries, styles = [], []
        # Read configuration only outside code, comments, and drawing bodies.
        clean = re.sub(r"(?m)(?<!\\)%[^\n]*", "", tokenized)
        for match in re.finditer(r"\\(usetikzlibrary|tikzset|pgfplotsset|newcommand)(?![A-Za-z])", clean):
            rest = clean[match.end():].lstrip()
            if match.group(1) == "newcommand":
                rest = rest.removeprefix("*").lstrip()
                command = re.match(r"\\(?:[A-Za-z@]+|.)", rest)
                if command:
                    value, rest = command.group(), rest[command.end():]
                else:
                    value, rest = argument(rest)
            else:
                value, rest = argument(rest)
            if match.group(1) == "usetikzlibrary":
                libraries.extend(x.strip() for x in value.split(","))
            elif match.group(1) == "newcommand":
                _, rest = optional(rest)
                _, rest = optional(rest)
                _, rest = argument(rest)
                styles.append(clean[match.start():len(clean) - len(rest)])
            else:
                styles.append("\\" + match.group(1) + "{" + value + "}")
        libs = "\n:libs: " + ", ".join(dict.fromkeys(libraries)) if libraries else ""
        for token in drawings:
            if "```{tikz}" in protected[token]:
                protected[token] = protected[token].replace("```{tikz}\n\n", "```{tikz}" + libs + "\n\n" + "\n".join(styles) + "\n", 1)
            else:
                setup = (r"\usetikzlibrary{" + ",".join(libraries) + "}" if libraries else "") + "".join(styles)
                protected[token] = protected[token].replace("{tikz}`", "{tikz}`" + setup, 1)
    return tokenized, protected


class DiagramMathSearcher(core.Searcher):
    """Unwrap a standalone protected diagram from a display-math wrapper."""
    pattern = re.compile(r"(?s)\\begin\{(?P<env>equation\*?|align\*?|displaymath)\}(?P<body>.*?)\\end\{(?P=env)\}"
                         r"|\\\[(?P<bracket>.*?)\\\]|\$\$(?P<dollar>.*?)\$\$")

    def __init__(self, literals):
        self.literals = literals

    def match(self, string):
        for match in self.pattern.finditer(string):
            body = next(value for value in (match.group("body"), match.group("bracket"), match.group("dollar")) if value is not None)
            token = re.sub(r"\\label\{[^}]+\}", "", body).strip()
            if token in self.literals and "{tikz}" in self.literals[token]:
                return match, body, token
        return None

    def position(self, string):
        result = self.match(string)
        return result[0].start() if result else -1

    def split_and_create(self, string, parent):
        match, body, token = self.match(string)
        targets = ""
        for label in re.findall(r"\\label\{([^}]+)\}", body):
            targets += "\n(" + core.label_call(label, core.LabelType.FLOAT, "diagram") + ")=\n"
        return string[:match.start()], core.RawText(targets + self.literals[token], parent), string[match.end():]


class LiteralSearcher(core.Searcher):
    def __init__(self, literals):
        self.literals = literals
        self.pattern = re.compile("|".join(re.escape(key) for key in literals) or r"(?!)")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        return string[:match.start()], core.RawText(self.literals[match.group()], parent), string[match.end():]


class Wrapped(core.Element):
    def __init__(self, content, parent, before="", after=""):
        super().__init__(content, parent)
        self.before, self.after = before, after

    def to_string(self):
        return self.before + "".join(child.to_string() for child in self.children) + self.after


class Link(Wrapped):
    def __init__(self, content, parent, destination):
        super().__init__(content, parent)
        self.destination = destination

    def to_string(self):
        content = super().to_string()
        if "```{image}" in content:
            return re.sub(r"(```\{image\}[^\n]*\n)",
                          lambda match: match.group() + ":target: " + self.destination + "\n", content)
        return f"[{content}](<{self.destination}>)"


class Block(Wrapped):
    def __init__(self, content, parent, directive):
        super().__init__(content, parent)
        self.directive = directive

    def _after_finish_up(self):
        fence = ":" * max(3, self._max_child_colon_count + 1)
        name, _, options = self.directive.partition(" ")
        self.before, self.after = f"\n\n{fence}{{{name}}} {options}\n\n", f"\n\n{fence}\n\n"
        if self.parent is not None:
            self.parent._propagate_colon_count(len(fence))


class Reference(core.Element):
    def __init__(self, parent, labels, title="", kind="ref"):
        super().__init__(title, parent)
        self.labels, self.title, self.kind = labels, title, kind

    def to_string(self):
        if self.title:
            label = next((key for key in reversed(core.USED_LABELS)
                          if key.rsplit("_", 1)[0] == self.labels[0]), self.labels[0] + "_0")
            title = "".join(child.to_string() for child in self.children)
            return f"[{title}](#{label})"
        if self.kind in ("autoref", "nameref"):
            from .figures import FloatElement, CaptionElement
            document = self.search_class(core.Document)
            label = next((key for key in reversed(core.USED_LABELS)
                          if key.rsplit("_", 1)[0] == self.labels[0]), "")
            owner = document.label_owners.get(label)
            if isinstance(owner, FloatElement):
                title = owner.kind.capitalize()
                if self.kind == "nameref":
                    captions = [node for node in owner.all_childs() if isinstance(node, CaptionElement)
                                and node.search_class(FloatElement) is owner]
                    if captions:
                        title = captions[0].to_string().strip()
                return f"[{title}](#{label})"
            if self.kind == "nameref":
                for node in document.all_childs():
                    if isinstance(node, core.SectionLike) and node.label == label:
                        return f"[{node.name}](#{label})"
        return ", ".join(core.ref_call(label.strip()) for label in self.labels)


class CommandSearcher(core.Searcher):
    names = ("href", "url", "hyperref", "autoref", "nameref", "cref", "Cref", "ref",
             "footnote", "footnotemark", "footnotetext", "underline", "textsc",
             "textsuperscript", "textsubscript", "textcolor", "colorbox", "color",
             "citep", "citet", "parencite", "textcite", "cite", "subfloat", "subfigure",
             "usetikzlibrary", "tikzset", "pgfplotsset", "graphicspath")
    pattern = re.compile(r"\\(" + "|".join(sorted(names, key=len, reverse=True)) + r")\*?(?![A-Za-z])")
    math_pattern = re.compile(
        r"(?s)(?<!\\)\$\$.*?(?<!\\)\$\$|(?<!\\)\$[^$]*?(?<!\\)\$"
        r"|\\\(.*?\\\)|\\\[.*?\\\]"
        r"|\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|displaymath|math)\}.*?\\end\{\1\}")

    def match(self, string):
        spans = [(match.start(), match.end()) for match in self.math_pattern.finditer(string)]
        return next((match for match in self.pattern.finditer(string)
                     if not any(start <= match.start() < end for start, end in spans)), None)

    def position(self, string):
        match = self.match(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.match(string)
        name, rest = match.group(1), string[match.end():]
        document = parent.search_class(core.Document)
        pre = string[:match.start()]
        if name in ("footnote", "footnotemark", "footnotetext"):
            number, rest = optional(rest)
            if number:
                note = number
            elif name == "footnotetext":
                note = str(document.footnote_counter)
            else:
                document.footnote_counter += 1
                note = str(document.footnote_counter)
            note = "pytexmd-note-" + re.sub(r"[^\w-]", "-", note)
            marker = "" if name == "footnotetext" else f"[^{note}]"
            if name != "footnotemark":
                content, rest = argument(rest)
                definition = Wrapped(content, document)
                document.footnotes.append((note, definition))
            return pre, core.RawText(marker, parent), rest
        if name in ("cite", "citep", "citet", "parencite", "textcite"):
            notes = []
            while rest.lstrip().startswith("[") and len(notes) < 2:
                note, rest = optional(rest)
                notes.append(note)
            keys, rest = argument(rest)
            keys = ",".join(key.strip() for key in keys.split(","))
            role = "t" if name in ("citet", "textcite") else "p"
            # Citation affixes use the installed sphinxcontrib-bibtex target syntax.
            prenote = citation_affix(notes[0]) if len(notes) == 2 else ""
            postnote = citation_affix(notes[-1]) if notes else ""
            targets = keys.split(",")
            if prenote:
                targets[0] = "{" + prenote + "}" + targets[0]
            if postnote:
                targets[-1] += "{" + postnote + "}"
            return pre, core.RawText(f"{{cite:{role}}}`{','.join(targets)}`", parent), rest
        if name == "hyperref":
            label, rest = argument(rest, "[", "]")
            title, rest = argument(rest)
            return pre, Reference(parent, [label], title), rest
        if name in ("autoref", "nameref", "ref", "cref", "Cref"):
            labels, rest = argument(rest)
            return pre, Reference(parent, labels.split(","), kind=name), rest
        if name in ("subfloat", "subfigure"):
            from .figures import FloatElement
            caption, rest = optional(rest)
            if rest.lstrip().startswith("["):
                caption, rest = optional(rest)
            content, rest = argument(rest)
            if caption:
                content += r"\caption{" + caption + "}"
            return pre, FloatElement(content, parent, "subfigure"), rest
        model = ""
        if name in ("textcolor", "colorbox", "color"):
            model, rest = optional(rest)
        value, rest = argument(rest)
        if name in ("usetikzlibrary", "tikzset", "pgfplotsset", "graphicspath"):
            return pre, core.RawText("", parent), rest
        if name in ("href", "url"):
            value = document.literals.get(value, value)
            title = value
            if name == "href":
                title, rest = argument(rest)
            destination = value.replace(" ", "%20").replace("<", "%3C").replace(">", "%3E")
            return pre, Link(title, parent, destination), rest
        if name in ("textcolor", "colorbox", "color"):
            color = value
            if model == "HTML":
                color = "#" + value
            elif model in ("rgb", "RGB"):
                try:
                    channels = [float(channel.strip()) for channel in value.split(",")]
                    if len(channels) != 3:
                        raise ValueError("Three color channels required")
                    scale = 255 if model == "rgb" else 1
                    channels = [max(0, min(255, round(channel * scale))) for channel in channels]
                    color = "#" + "".join(f"{channel:02x}" for channel in channels)
                except ValueError:
                    color = "inherit"
                    report(document, "\\" + name, "Invalid RGB color")
            elif model and model != "named":
                report(document, "\\" + name, f"Unsupported color model: {model}")
                color = "inherit"
            if not re.fullmatch(r"[A-Za-z]+|#[0-9a-fA-F]{3,8}", color):
                report(document, "\\" + name, "Unsupported color specification; using inherited color")
                color = "inherit"
            property_name = "background-color" if name == "colorbox" else "color"
            if name == "color":
                # A declaration applies to the remainder of the current group.
                depth = 0
                end = len(rest)
                for index, char in enumerate(rest):
                    if char == "{":
                        depth += 1
                    elif char == "}":
                        if depth == 0:
                            end = index
                            break
                        depth -= 1
                value, rest = rest[:end], rest[end:]
            else:
                value, rest = argument(rest)
            return pre, Wrapped(value, parent, f'<span style="{property_name}: {color}">', "</span>"), rest
        wrappers = {"underline": ("<u>", "</u>"), "textsc": ('<span style="font-variant: small-caps">', "</span>"),
                    "textsuperscript": ("<sup>", "</sup>"), "textsubscript": ("<sub>", "</sub>")}
        before, after = wrappers[name]
        return pre, Wrapped(value, parent, before, after), rest


class SubfloatSearcher(CommandSearcher):
    """Parse legacy subfigure groups before extracting their graphics."""
    pattern = re.compile(r"\\(subfloat|subfigure)(?![A-Za-z])")


class EnvironmentSearcher(core.Searcher):
    pattern = re.compile(r"\\begin\{(description|quote|quotation|center|flushleft|flushright)\}")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        name = match.group(1)
        pre, content, post = begin_end_split(string, rf"\begin{{{name}}}", rf"\end{{{name}}}")
        if name == "description":
            _, content = optional(content)
            return pre, Description(content, parent), post
        if name in ("quote", "quotation"):
            return pre, Quote(content, parent), post
        return pre, Block(content, parent, "container pytexmd-" + name), post


class Quote(Wrapped):
    def to_string(self):
        return "\n\n" + "\n".join("> " + line for line in super().to_string().strip().splitlines()) + "\n\n"


class Description(Wrapped):
    def __init__(self, content, parent):
        # Preserve nested environments so their items are handled by their own filters.
        depth = 0
        pieces = []
        last = 0
        for match in re.finditer(r"\\begin\{[^}]+\}|\\end\{[^}]+\}|\\item(?![A-Za-z])", content):
            if match.group().startswith(r"\begin"):
                depth += 1
            elif match.group().startswith(r"\end"):
                depth -= 1
            elif depth == 0:
                pieces.append(content[last:match.start()])
                title, tail = optional(content[match.end():])
                consumed = len(content[match.end():]) - len(tail)
                pieces.append("\n\n**" + title + "**\n\n")
                last = match.end() + consumed
        pieces.append(content[last:])
        super().__init__("".join(pieces), parent, "\n\n", "\n\n")


def diagnose(document):
    """Report only unprocessed source nodes; drawings and math are opaque."""
    seen = set()
    elements = document.all_childs()
    for _, note in document.footnotes:
        elements.extend(note.all_childs())
    for element in elements:
        for match in re.finditer(r"\\(?:begin|end)\{[^}]+\}|\\[A-Za-z]+\*?", element._modifiable_content):
            construct = match.group()
            if construct not in seen:
                report(document, construct, "Unsupported LaTeX construct was not converted")
                seen.add(construct)


def get_all_filters():
    return [CommandSearcher(), EnvironmentSearcher()]
