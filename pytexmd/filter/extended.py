"""Text, code, link, note, citation and diagram conversion helpers."""

import re
import html
import warnings
from dataclasses import dataclass
from uuid import uuid4

from . import core
from .splitting import begin_end_split, outer_list_items, split_on_first_brace


class ConversionWarning(UserWarning):
    """A construct could not be represented faithfully in the output."""


@dataclass(frozen=True)
class Diagnostic:
    construct: str
    message: str


def report(document, construct, message):
    from ..audit import record
    record(construct, message)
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


def linearize_multicols(source):
    """Discard print columns while retaining their optional heading and body."""
    pattern = re.compile(r"\\begin\{multicols\*?\}")
    output = []
    while match := pattern.search(source):
        math = next((item for item in CommandSearcher.math_pattern.finditer(source)
                     if item.start() <= match.start() < item.end()), None)
        if math:
            output.append(source[:math.end()])
            source = source[math.end():]
            continue
        name = match.group()[7:-1]
        end = rf"\end{{{name}}}"
        depth = 1
        for token in re.finditer(re.escape(match.group()) + "|" + re.escape(end), source[match.end():]):
            depth += 1 if token.group() == match.group() else -1
            if not depth:
                break
        if depth:
            break
        try:
            pre, content, post = begin_end_split(source, match.group(), end)
            _, content = argument(content)
            heading, content = optional(content)
            if content.lstrip().startswith("["):
                _, content = optional(content)
        except ValueError:
            break
        output.append(pre + "\n" + heading + "\n" + linearize_multicols(content) + "\n")
        source = post
    return "".join(output) + source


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


class LiteralStore(dict):
    """Protected text with the original TeX needed to compose drawings."""

    def __init__(self):
        super().__init__()
        self.drawings = {}
        self.setups = {}
        self.libraries = ""


_TAYLOR_ARROW = re.compile(r"\\([rd])To((?:\s*[_^](?:\{[^{}]*\}|\\[A-Za-z]+|[^{}\\\s]))*)")
_TAYLOR_LABEL = re.compile(r"([_^])(\{[^{}]*\}|\\[A-Za-z]+|[^{}\\\s])")


def _legacy_square_diagram(content):
    """Translate the straight-arrow square form of Taylor's diagram syntax."""
    from .tables import split_top_level

    rows = [list(map(str.strip, split_top_level(row, "&")))
            for row in split_top_level(content, r"\\") if row.strip()]
    if len(rows) != 3 or any(len(row) != 3 for row in rows) or rows[1][1]:
        return None

    def arrows(cell, direction):
        if cell == "=":
            return rf"\ar@{{=}}[{direction}]"
        matches = list(_TAYLOR_ARROW.finditer(cell))
        if _TAYLOR_ARROW.sub("", cell).strip() or any(match[1] != direction for match in matches):
            return None
        rendered = []
        for index, match in enumerate(matches):
            offset = ("@<0.6ex>" if index == 0 else "@<-0.6ex>") if len(matches) == 2 else ""
            labels = "".join(marker + "{" + value.strip("{}") + "}" for marker, value in _TAYLOR_LABEL.findall(match[2]))
            rendered.append(rf"\ar{offset}[{direction}]{labels}")
        return " ".join(rendered)

    top, vertical, bottom = rows
    right_top, right_bottom = arrows(top[1], "r"), arrows(bottom[1], "r")
    down_left, down_right = arrows(vertical[0], "d"), arrows(vertical[2], "d")
    if None in (right_top, right_bottom, down_left, down_right):
        return None
    return (r"\xymatrix{" + f"{top[0]} {right_top} {down_left} & {top[2]} {down_right}"
            + r" \\ " + f"{bottom[0]} {right_bottom} & {bottom[2]}" + "}")


def _picture_wrapper(content):
    """Expand a picture's crop only where literal coordinates prove overflow.

    Unknown expressions are left to the original TeX picture box. The extra
    dimension on an overflowing side accommodates labels and stroke ink whose
    extents cannot be determined from coordinates alone.
    """
    number = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
    pair = rf"\(\s*({number})\s*,\s*({number})\s*\)"
    header = re.match(rf"\s*{pair}\s*(?:{pair})?", content)
    bounds = None
    if header:
        width, height = map(float, header.group(1, 2))
        x, y = (map(float, header.group(3, 4)) if header.group(3) is not None else (0., 0.))
        if width > 0 and height > 0:
            points = []
            body = re.sub(r"(?m)(?<!\\)%[^\n]*", "", content[header.end():])
            for match in re.finditer(rf"\\put\s*{pair}", body):
                points.append(tuple(map(float, match.group(1, 2))))
            for match in re.finditer(rf"\\multiput\s*{pair}\s*{pair}\s*\{{\s*(\d+)\s*\}}", body):
                px, py, dx, dy = map(float, match.group(1, 2, 3, 4))
                count = int(match.group(5))
                if count:
                    points.extend(((px, py), (px + (count - 1) * dx, py + (count - 1) * dy)))
            for match in re.finditer(rf"\\qbezier\s*(?:\[\s*\d+\s*\]\s*)?{pair}\s*{pair}\s*{pair}", body):
                values = list(map(float, match.groups()))
                p0, p1, p2 = list(zip(values[::2], values[1::2]))
                points.extend((p0, p2))
                for axis in (0, 1):
                    denominator = p0[axis] - 2 * p1[axis] + p2[axis]
                    if denominator:
                        t = (p0[axis] - p1[axis]) / denominator
                        if 0 < t < 1:
                            points.append(tuple((1 - t) ** 2 * p0[i] + 2 * (1 - t) * t * p1[i] + t ** 2 * p2[i] for i in (0, 1)))
            if points:
                left = min(0., min(px for px, _ in points) - x)
                right = max(width, max(px for px, _ in points) - x)
                bottom = min(0., min(py for _, py in points) - y)
                top = max(height, max(py for _, py in points) - y)
                if (left, right, bottom, top) != (0., width, 0., height):
                    bounds = (left - (width if left < 0 else width * .1),
                              bottom - (height if bottom < 0 else height * .1),
                              right + (width if right > width else width * .1),
                              top + (height if top > height else height * .1))
    picture = r"\begin{picture}" + content + r"\end{picture}"
    if bounds is None:
        return r"\begin{tikzpicture}\node[inner sep=0pt]{" + picture + r"};\end{tikzpicture}"
    left, bottom, right, top = bounds
    return (r"\begin{tikzpicture}\node[anchor=south west,inner sep=0pt] at (0,0){" + picture
            + rf"}};\path ({left:g}\unitlength,{bottom:g}\unitlength) rectangle "
              rf"({right:g}\unitlength,{top:g}\unitlength);\end{{tikzpicture}}")


def protect_literals(source, render=True):
    """Hide code and drawings before comment stripping and macro expansion.

    Return opaque tokens and their already-rendered MyST replacements.
    """
    protected = LiteralStore()
    prefix = "PYTEXMDLITERAL" + uuid4().hex.upper()
    pattern = re.compile(
        r"(?m)(?<!\\)%[^\n]*|\\begin\{(comment|verbatim\*?|Verbatim\*?|lstlisting|minted|filecontents\*?|tikzpicture|tikzcd|tikzfadingfrompicture|forest|picture|diagram)\}"
        r"|\\verb\*?(?![A-Za-z])|\\(?:tikz|xymatrix)(?![A-Za-z])|\\texttt(?![A-Za-z])"
        r"|\\(?:href|url)(?![A-Za-z])"
        + (r"|\\(?:pgfmathdeclarefunction|tdplotsetmaincoords|pagecolor)(?![A-Za-z])" if render else ""))
    drawings = {}
    pgf_functions = {}
    drawing_declarations = {}
    data_files = {}
    output = []
    while match := pattern.search(source):
        output.append(source[:match.start()])
        if match.group().startswith("%"):
            output.append(match.group())
            source = source[match.end():]
            continue
        # A declaration such as \providecommand{\href}[2]{#2} names the
        # command here. Its argument list belongs to the macro parser.
        if not match.group(1) and re.search(
            r"\\(?:newcommandx?|renewcommandx?|providecommandx?|DeclareRobustCommand|def)\*?\s*\{?\s*$",
            source[:match.start()],
        ):
            output.append(match.group())
            source = source[match.end():]
            continue
        # Text/code commands occurring inside mathematics belong to MathJax.
        math = next((math for math in CommandSearcher.math_pattern.finditer(source)
                     if math.start() <= match.start() < math.end()), None)
        if math is not None and not match.group(1) and match.group() not in (r"\tikz", r"\xymatrix"):
            output.append(source[match.start():math.end()])
            source = source[math.end():]
            continue
        original = source[match.start():]
        rest = source[match.end():]
        env = match.group(1)
        converted_source = None
        if env == "comment" and r"\end{comment}" in rest:
            # Skip before scanning macros, labels, or graphics. Literal
            # examples in verbatim blocks have already been protected.
            source = rest.split(r"\end{comment}", 1)[1]
            continue
        if env:
            options = ""
            language = ""
            data_filename = None
            if env.startswith("filecontents"):
                _, rest = optional(rest)
                data_filename, rest = argument(rest)
            elif env in ("minted", "lstlisting", "Verbatim", "Verbatim*"):
                options, rest = optional(rest)
                if env == "minted":
                    language, rest = argument(rest)
                else:
                    language_match = re.search(r"\blanguage\s*=\s*\{?([\w+-]+)", options)
                    language = language_match.group(1).lower() if language_match else ""
            end = rf"\end{{{env}}}"
            if end not in rest:
                raise ValueError(f"Missing {end}")
            if env == "forest":
                markers = re.compile(r"(?m)(?<!\\)%[^\n]*|\\(begin|end)\{forest\}")
                depth = 1
                for marker in markers.finditer(rest):
                    if marker.group(1):
                        depth += 1 if marker.group(1) == "begin" else -1
                        if depth == 0:
                            content, source = rest[:marker.start()], rest[marker.end():]
                            break
                else:
                    raise ValueError(f"Missing {end}")
            else:
                content, source = rest.split(end, 1)
            if env.startswith("filecontents"):
                rendered = original[:len(original) - len(source)]
            elif env == "diagram":
                converted_source = _legacy_square_diagram(content)
                if converted_source is None:
                    output.append(original[:len(original) - len(source)])
                    continue
                rendered = ("\n\n```{tikz}\n\n"
                            + r"\begin{tikzpicture}\node[inner sep=0pt]{$" + converted_source
                            + r"$};\end{tikzpicture}" + "\n```\n\n")
            elif env.startswith("tikz") or env in {"picture", "forest"}:
                if env == "picture":
                    content = _picture_wrapper(content)
                else:
                    content = rf"\begin{{{env}}}" + content + rf"\end{{{env}}}"
                rendered = "\n\n```{tikz}\n\n" + content + "\n```\n\n"
            else:
                rendered = code_block(content, language)
        elif match.group() in (r"\pgfmathdeclarefunction", r"\tdplotsetmaincoords", r"\pagecolor"):
            try:
                if match.group() == r"\pagecolor":
                    _, rest = optional(rest)
                for _ in range(3 if match.group() == r"\pgfmathdeclarefunction"
                               else 2 if match.group() == r"\tdplotsetmaincoords" else 1):
                    _, rest = argument(rest)
            except ValueError:
                output.append(match.group())
                source = source[match.end():]
                continue
            source = rest
            rendered = original[:len(original) - len(source)]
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
            if re.search(r"#[1-9]", content):
                output.append(match.group() + "{" + content + "}")
                continue
            token = prefix + str(len(protected)) + "END"
            protected[token] = content
            output.append(match.group() + "{" + token + "}")
            continue
        elif match.group() == r"\texttt":
            content, source = argument(rest)
            rendered = code_span(content)
        elif match.group() == r"\xymatrix":
            rest = rest.lstrip()
            options = ""
            if rest.startswith("@"):
                option_end = rest.find("{")
                if option_end >= 0:
                    options, rest = rest[:option_end].strip(), rest[option_end:]
            content, source = argument(rest)
            rendered = ("\n\n```{tikz}\n\n"
                        + r"\begin{tikzpicture}\node[inner sep=0pt]{$\xymatrix" + options + "{" + content
                        + r"}$};\end{tikzpicture}" + "\n```\n\n")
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
        if match.group() == r"\pgfmathdeclarefunction":
            pgf_functions[token] = rendered
        elif match.group() in (r"\tdplotsetmaincoords", r"\pagecolor"):
            drawing_declarations[token] = rendered
        if env and env.startswith("filecontents"):
            data_files[token] = (data_filename, rendered)
        if (env and (env.startswith("tikz") or env in {"picture", "diagram", "forest"})) or match.group() in (r"\tikz", r"\xymatrix"):
            drawings[token] = converted_source or original[:len(original) - len(source)]
        output.append(token)
    output.append(source)
    tokenized = "".join(output)
    protected.drawings = drawings
    if render:
        libraries = []
        styles = [*pgf_functions.values(), *drawing_declarations.values()]
        forest_styles, xy_styles, commands = [], [], {}
        if drawings:
            for token in (*pgf_functions, *drawing_declarations, *data_files):
                protected[token] = ""
        # Read configuration only outside code, comments, and drawing bodies.
        clean = re.sub(r"(?m)(?<!\\)%[^\n]*", "", tokenized)
        declarations = {"newcommand", "renewcommand", "providecommand", "def"}
        def collect_setup(match):
            rest = clean[match.end():].lstrip()
            if match.group(1) == "xyoption":
                value, rest = argument(rest)
                xy_styles.append(r"\xyoption{" + value + "}")
                return
            if re.fullmatch(r"Use[A-Za-z]*Twocells", match.group(1)):
                xy_styles.append(match.group())
                return
            if match.group(1) == "tikzstyle":
                name, rest = argument(rest)
                rest = rest.lstrip()
                if not rest.startswith("=") or not rest[1:].lstrip().startswith("["):
                    return
                value, rest = argument(rest[1:], "[", "]")
                styles.append(r"\tikzstyle{" + name + "}=[" + value + "]")
                return
            if match.group(1) in declarations:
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
            elif match.group(1) in declarations:
                if match.group(1) == "def":
                    # TeX's parameter text is everything before the balanced
                    # replacement body, not a newcommand-style argument count.
                    opening = re.search(r"(?<!\\)\{", rest)
                    if opening is None:
                        return
                    _, rest = argument(rest[opening.start():])
                else:
                    _, rest = optional(rest)
                    _, rest = optional(rest)
                    _, rest = argument(rest)
                if "@" not in value:
                    definition = clean[match.start():len(clean) - len(rest)]
                    if match.group(1) == "renewcommand":
                        definition = r"\providecommand{" + value + "}{}" + "\n" + definition
                    commands[value] = definition
            elif match.group(1) == "forestset":
                forest_styles.append(r"\forestset{" + value + "}")
            elif match.group(1) != "pgfkeys" or re.match(r"\s*/pgf/number format(?:/|\s*[,=]|\s*$)", value):
                styles.append("\\" + match.group(1) + "{" + value + "}")
        for match in re.finditer(r"\\(usetikzlibrary|tikzset|tikzstyle|pgfplotsset|pgfkeys|forestset|newcommand|renewcommand|providecommand|def|xyoption|Use[A-Za-z]*Twocells)(?![A-Za-z])", clean):
            try:
                collect_setup(match)
            except ValueError:
                continue
        libs = "\n:libs: " + ", ".join(dict.fromkeys(libraries)) if libraries else ""
        protected.libraries = libs
        command_token = re.compile(r"\\[A-Za-z@]+")
        for token, original in drawings.items():
            embedded_data = [raw for filename, raw in data_files.values() if filename in original]
            drawing_styles = (embedded_data + styles
                              + (xy_styles if r"\xymatrix" in original else [])
                              + (forest_styles if r"\begin{forest}" in original else []))
            pending = command_token.findall(original + "\n".join(drawing_styles))
            needed = set()
            while pending:
                macro = pending.pop()
                if macro in commands and macro not in needed:
                    needed.add(macro)
                    pending.extend(command_token.findall(commands[macro]))
            definitions = [*(value for name, value in commands.items() if name in needed), *drawing_styles]
            restored = []
            for definition in definitions:
                for key, raw in drawings.items():
                    definition = definition.replace(key, raw)
                restored.append(definition)
            protected.setups[token] = restored
            setup = "\n".join(restored)
            if "```{tikz}" in protected[token]:
                protected[token] = protected[token].replace("```{tikz}\n\n", "```{tikz}" + libs + "\n\n" + setup + "\n", 1)
            else:
                setup = (r"\usetikzlibrary{" + ",".join(libraries) + "}" if libraries else "") + setup
                protected[token] = protected[token].replace("{tikz}`", "{tikz}`" + setup, 1)
    return tokenized, protected


class DiagramMath(core.RawText):
    def __init__(self, content, parent, targets, numberable, explicit_tag="", tag_starred=False):
        super().__init__(content, parent)
        self.targets = targets
        self.numberable = numberable
        self.explicit_tag = explicit_tag
        self.tag_starred = tag_starred
        self.number = explicit_tag
        self.rows = []

    def apply_numbers(self, step, printed_number, referenced=None):
        def selected(targets):
            return referenced is None or any(t.rsplit("_", 1)[0] in referenced for t in targets)

        labels = core.labels_for(self).names
        if self.rows:
            for index, (targets, numbered, tag, starred) in enumerate(self.rows):
                number = tag or (printed_number(step(), targets) if numbered and selected(targets) else "")
                if number:
                    for target in targets:
                        labels[target] = number
                mark = number if starred else f"({number})"
                decoration = rf"\qquad\text{{{mark}}}" if number else ""
                self.text = self.text.replace(f"PYTEXMDDIAGRAMROWN{index}END", decoration, 1)
        elif self.numberable and not self.explicit_tag and selected(self.targets):
            self.number = printed_number(step(), self.targets)
            for target in self.targets:
                labels[target] = self.number

    def to_string(self):
        if self.number:
            caption = self.number if self.tag_starred else f"({self.number})"
            return self.text.replace("```{tikz}", f"```{{tikz}} {caption}", 1)
        return re.sub(r"PYTEXMDDIAGRAMROWN\d+END", "", self.text) if self.rows else self.text


class DiagramMathSearcher(core.Searcher):
    """Unwrap a standalone protected diagram from a display-math wrapper."""
    pattern = re.compile(
        r"(?s)\\begin\{(?P<env>(?:equation|align|gather|multline)\*?|displaymath)\}"
        r"(?P<body>.*?)\\end\{(?P=env)\}"
        r"|(?<!\\)\\\[(?P<bracket>.*?)(?<!\\)\\\]"
        r"|(?<!\\)\\\((?P<paren>.*?)(?<!\\)\\\)"
        r"|(?<!\\)\$\$(?P<display>.*?)(?<!\\)\$\$"
        r"|(?<![\\$])\$(?!\$)(?P<inline>[^$]*?)(?<!\\)\$(?!\$)"
    )
    token_pattern = re.compile(r"PYTEXMDLITERAL[A-Z0-9]+END")
    label_pattern = re.compile(r"\\label\s*\{([^{}]*)\}")

    def __init__(self, literals):
        self.literals = literals

    def match(self, string):
        if not self.literals.drawings or "PYTEXMDLITERAL" not in string:
            return None
        for match in self.pattern.finditer(string):
            body = next(match[name] for name in ("body", "bracket", "paren", "display", "inline") if match[name] is not None)
            tokens = [token for token in self.token_pattern.findall(body) if token in self.literals.drawings]
            if tokens:
                return match, body, tokens
        return None

    def position(self, string):
        result = self.match(string)
        return result[0].start() if result else -1

    def split_and_create(self, string, parent):
        from .equations import _equation_rows, _handwritten_tag

        match, body, tokens = self.match(string)
        env = (match["env"] or "").rstrip("*")
        auto_number = parent.search_class(core.Document).latex_numbering and match["env"] in {
            "equation", "align", "gather", "multline",
        }
        source_rows = _equation_rows(body) if env in {"align", "gather"} else [(body, "")]
        multirow = len(source_rows) > 1 and auto_number
        rows = []
        targets = []
        parts = []
        if not multirow:
            source_rows = [(body, "")]
        for index, (raw, separator) in enumerate(source_rows):
            latex = self.label_pattern.sub("", raw).strip()
            tag = _handwritten_tag(latex)
            starred = bool(re.search(r"\\tag\*", latex))
            numbered = auto_number and bool(latex) and not re.search(r"\\(?:nonumber|notag)\b", latex)
            target_type = core.LabelType.EQ if numbered or tag else core.LabelType.FLOAT
            row_targets = [
                core.label_call(label.strip(), target_type, tag or ("diagram" if not numbered else ""), owner=parent)
                for label in self.label_pattern.findall(raw)
            ]
            targets.extend(row_targets)
            rows.append((row_targets, numbered, tag, starred))
            latex = re.sub(r"\\(?:nonumber|notag)\b|\\tag\*?\s*\{[^{}]*\}", "", latex).strip()
            if multirow:
                latex += f"PYTEXMDDIAGRAMROWN{index}END"
            parts.append(latex + separator)
        latex = "".join(parts)
        if latex in tokens:
            rendered = self.literals[latex]
        else:
            for token in tokens:
                latex = latex.replace(token, self.literals.drawings[token])
            if env in {"align", "gather", "multline"} or r"\\" in self.token_pattern.sub("", body):
                inner = "aligned" if env == "align" or "&" in self.token_pattern.sub("", body) else "gathered"
                latex = rf"\begin{{{inner}}}" + latex + rf"\end{{{inner}}}"
            setup = "\n".join(dict.fromkeys(
                definition for token in tokens for definition in self.literals.setups[token]
            ))
            rendered = ("\n\n```{tikz}" + self.literals.libraries + "\n\n" + setup + "\n"
                        + r"\begin{tikzpicture}\node[inner sep=0pt]{$\displaystyle " + latex
                        + r"$};\end{tikzpicture}" + "\n```\n\n")
        anchors = "".join(f"\n({target})=\n" for target in targets)
        _, numbered, tag, starred = rows[0]
        diagram = DiagramMath(anchors + rendered, parent, targets, numbered,
                              "" if multirow else tag, starred)
        if multirow:
            diagram.rows = rows
        return string[:match.start()], diagram, string[match.end():]


_FIXED_NODE = re.compile(
    r"\\(?:node|coordinate)\s*\(([\w+-]+)\)\s*at\s*"
    r"\(\s*[-+.\d]+\s*,\s*[-+.\d]+\s*\)\s*(?:\[[^\];]*\]\s*)?(?:\{\s*\}\s*)?;"
)


def _shared_tikz_nodes(picture, rendered, previous):
    """Keep fixed named nodes that sibling pictures use as edge endpoints."""
    begin = r"\begin{tikzpicture}"
    if not picture.startswith(begin) or r"\begin{scope}" in picture:
        return rendered
    try:
        options, body = optional(picture[len(begin):])
    except ValueError:
        return rendered
    nodes = {match[1]: match[0] for match in _FIXED_NODE.finditer(body)}
    local = set(re.findall(r"\\(?:node|coordinate)\s*(?:\[[^\]]*\]\s*)?\(([\w+-]+)\)", body))
    endpoints = set()
    for path in re.findall(r"\\draw\b[^;]*;", body):
        endpoints.update(re.findall(r"\(([\w+-]+)\)", path))
    # TikZ normally retains nodes from earlier pictures. Sphinx invokes TeX
    # separately for each one. Carry only explicit positions in the same frame.
    inherited = [previous[name][1] for name in sorted(endpoints - local)
                 if name in previous and previous[name][0] == options]
    for name in local:
        previous.pop(name, None)
    previous.update({name: (options, definition) for name, definition in nodes.items()})
    if not inherited:
        return rendered
    header = picture[:len(picture) - len(body)]
    setup = "\n".join([r"\begin{scope}[overlay,opacity=0]", *inherited, r"\end{scope}"])
    return rendered.replace(picture, header + "\n" + setup + "\n" + body, 1)


class LiteralSearcher(core.Searcher):
    def __init__(self, literals):
        self.literals = literals
        self.figure_nodes = {}
        self.pattern = re.compile("|".join(re.escape(key) for key in literals) or r"(?!)")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        from .figures import FloatElement

        match = self.pattern.search(string)
        rendered = self.literals[match.group()]
        picture = self.literals.drawings.get(match.group(), "")
        if picture.startswith(r"\begin{tikzpicture}"):
            figure = parent.search_on_func(lambda node: isinstance(node, FloatElement) and node.kind == "figure")
            if figure is not None:
                rendered = _shared_tikz_nodes(picture, rendered, self.figure_nodes.setdefault(figure, {}))
        return string[:match.start()], core.RawText(rendered, parent), string[match.end():]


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
            label = core.lookup_label(self.labels[0], self)
            title = "".join(child.to_string() for child in self.children)
            if label is None:
                external = getattr(self.search_class(core.Document), "external_labels", {}).get(self.labels[0])
                if external and external[1]:
                    return f"[{title}](<{external[1]}>)"
                from ..audit import record
                record("reference", self.labels[0])
                print(f"WARNING: unresolved LaTeX reference: {self.labels[0]}")
                return title
            return f"[{title}](#{label})"
        if self.kind in ("autoref", "nameref"):
            from .figures import FloatElement, CaptionElement, FloatLabel
            document = self.search_class(core.Document)
            label = core.lookup_label(self.labels[0], self)
            owner = document.label_owners.get(label)
            if isinstance(owner, FloatElement):
                title = owner.kind.capitalize()
                if self.kind == "nameref":
                    captions = [node for node in owner.all_childs() if isinstance(node, CaptionElement)
                                and node.search_class(FloatElement) is owner]
                    if captions:
                        title = "".join(child.to_string() for child in captions[0].children
                                        if not isinstance(child, FloatLabel)).strip()
                elif document.latex_numbering:
                    number = core.labels_for(self).names.get(label, "")
                    if number and number != owner.kind:
                        title += " " + number
                return f"[{title}](#{label})"
            if self.kind == "nameref":
                for node in document.all_childs():
                    if isinstance(node, core.SectionLike) and label in node.section_labels:
                        return f"[{node.name}](#{label})"
        if self.kind == "eqref" and core.lookup_label(self.labels[0].strip(), self) is None:
            external = getattr(self.search_class(core.Document), "external_labels", {}).get(self.labels[0].strip())
            if external:
                number, url = external
                text = "(" + html.escape(number) + ")"
                return f"[{text}](<{url}>)" if url else text
        return ", ".join(core.ref_call(label.strip(), owner=self,
                                       equation_parentheses=self.kind == "eqref")
                         for label in self.labels)


class Citation(core.RawText):
    def __init__(self, parent, keys, role, prenote, postnote):
        super().__init__("", parent)
        self.keys = keys
        self.role = role
        self.prenote = prenote
        self.postnote = postnote

    def to_string(self):
        document = self.search_class(core.Document)
        available = document.available_citation_keys
        parts = []
        targets = []

        def append_known():
            if targets:
                parts.append(f"{{cite:{self.role}}}`{','.join(targets)}`")
                targets.clear()

        for index, key in enumerate(self.keys):
            pre = self.prenote if index == 0 else ""
            post = self.postnote if index == len(self.keys) - 1 else ""
            if available is None or key in available:
                targets.append(("{" + pre + "}" if pre else "") + key
                               + ("{" + post + "}" if post else ""))
                continue
            append_known()
            if key not in document.missing_citations:
                report(document, r"\cite", f"Bibliography entry unavailable: {key or '(empty citation)'}")
                document.missing_citations.add(key)
            label = ", ".join(part for part in (pre, key or "citation unavailable", post) if part)
            parts.append('<span class="citation-unavailable" title="Bibliography entry unavailable">['
                         + html.escape(label) + "]</span>")
        append_known()
        return "; ".join(parts)


def pair_footnotes(source):
    """Pair implicit marks and text before nested blocks expand out of order."""
    if r"\footnotemark" not in source or r"\footnotetext" not in source:
        return source
    counter = 0

    def number(match):
        nonlocal counter
        if match[2]:
            return match[0]
        if match[1] != "text":
            counter += 1
        return f"{match[0]}[{counter}]"

    return re.sub(r"\\footnote(mark|text)?(?![A-Za-z@])(\s*\[)?", number, source)


class CommandSearcher(core.Searcher):
    names = ("href", "url", "hyperref", "autoref", "nameref", "cref", "Cref", "ref",
             "footnote", "footnotemark", "footnotetext", "marginnote", "textsl", "underline", "textsc",
             "textsuperscript", "textsubscript", "textcolor", "colorbox", "color", "fbox",
             "citep", "citet", "citeasnoun", "parencite", "textcite", "cite", "citeauthor", "citeyear", "subfloat", "subfigure",
             "usetikzlibrary", "tikzset", "pgfplotsset", "forestset", "graphicspath",
             "ensuremath", "xspace", "columnbreak", "raggedright", "resizebox",
             "newcolumntype", "scriptsize", "hfill")
    pattern = re.compile(r"\\(" + "|".join(sorted(names, key=len, reverse=True)) + r")\*?(?![A-Za-z])")
    math_pattern = re.compile(
        r"(?s)(?<!\\)\$\$.*?(?<!\\)\$\$|(?<!\\)\$[^$]*?(?<!\\)\$"
        r"|(?<!\\)\\\(.*?(?<!\\)\\\)|(?<!\\)\\\[.*?(?<!\\)\\\]"
        r"|\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|displaymath|math)\}.*?\\end\{\1\}")

    def match(self, string):
        candidate = self.pattern.search(string)
        if candidate is None:
            return None
        for math in self.math_pattern.finditer(string):
            if candidate.start() < math.start():
                break
            if candidate.start() < math.end():
                candidate = self.pattern.search(string, math.end())
                if candidate is None:
                    return None
        return candidate

    def position(self, string):
        match = self.match(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.match(string)
        name, rest = match.group(1), string[match.end():]
        document = parent.search_class(core.Document)
        pre = string[:match.start()]
        if name == "newcolumntype":
            # TableSearcher has already recorded the declaration in source order.
            _, rest = argument(rest)
            _, rest = optional(rest)
            _, rest = argument(rest)
            return pre, core.RawText("", parent), rest
        if name in ("scriptsize", "hfill"):
            return pre, core.RawText(" " if name == "hfill" else "", parent), rest
        if name == "ensuremath":
            from .equations import InlineLatex, apply_latex_protection
            stripped = rest.lstrip()
            try:
                if stripped.startswith("{"):
                    content, rest = argument(rest)
                else:
                    token = re.match(r"\\(?:[A-Za-z@]+|[^\n])|[^\s{}]", stripped)
                    if not token:
                        raise ValueError("Missing math argument")
                    content, rest = token[0], stripped[token.end():]
            except ValueError:
                report(document, r"\ensuremath", "Missing or unclosed math argument")
                return pre, core.RawText(match[0], parent), rest
            if not content.strip():
                return pre, core.RawText("", parent), rest
            return pre, apply_latex_protection(InlineLatex(content, parent)), rest
        if name == "resizebox":
            # Keep the enclosed table or graphic responsive in the reader.
            _, rest = argument(rest)
            _, rest = argument(rest)
            content, rest = argument(rest)
            return pre, Wrapped(content, parent), rest
        if name == "xspace":
            # xspace inserts a word boundary, but not before punctuation or
            # whitespace already present in the source.
            space = " " if rest and (rest[0].isalnum() or rest[0] == "\\") else ""
            return pre, core.RawText(space, parent), rest
        if name == "columnbreak":
            try:
                _, rest = optional(rest)
            except ValueError:
                report(document, r"\columnbreak", "Unclosed column-break option")
            return pre, core.RawText("", parent), rest
        if name == "raggedright":
            return pre, core.RawText("", parent), rest
        if name == "marginnote":
            _, rest = optional(rest)
            content, rest = argument(rest)
            _, rest = optional(rest)
            return pre, Wrapped(content, parent), rest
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
        if name in ("cite", "citep", "citet", "citeasnoun", "parencite", "textcite", "citeauthor", "citeyear"):
            notes = []
            while rest.lstrip().startswith("[") and len(notes) < 2:
                note, rest = optional(rest)
                notes.append(note)
            from .preprocessor import _arguments
            values, rest = _arguments(rest, 1, None)
            if not values:
                report(document, match[0], "Missing citation key")
                return pre, core.RawText(match[0], parent), rest
            keys = values[0]
            keys = [key.strip() for key in keys.split(",")]
            role = {"citet": "t", "citeasnoun": "t", "textcite": "t", "citeauthor": "author", "citeyear": "year"}.get(name, "p")
            # Citation affixes use the installed sphinxcontrib-bibtex target syntax.
            prenote = citation_affix(notes[0]) if len(notes) == 2 else ""
            postnote = citation_affix(notes[-1]) if notes else ""
            return pre, Citation(parent, keys, role, prenote, postnote), rest
        if name == "hyperref":
            label, rest = argument(rest, "[", "]")
            title, rest = argument(rest)
            return pre, Reference(parent, [label], title), rest
        if name in ("autoref", "nameref", "ref", "cref", "Cref"):
            labels, rest = argument(rest)
            # cleveref permits \cref{{one,two},{three}}. Commas in a
            # braced key, or in a normal \ref, belong to the key itself.
            from .tables import split_top_level
            parts = split_top_level(labels, ",") if name in ("cref", "Cref") else [labels]
            keys = [re.sub(r"^\{([^{}]*)\}$", r"\1", part.strip()) for part in parts]
            return pre, Reference(parent, keys, kind=name), rest
        if name in ("subfloat", "subfigure"):
            from .figures import FloatElement
            caption, rest = optional(rest)
            if rest.lstrip().startswith("["):
                caption, rest = optional(rest)
            content, rest = argument(rest)
            if caption:
                content += r"\caption{" + caption + "}"
            return pre, FloatElement(content, parent, "subfigure", legacy_subfigure=name == "subfigure"), rest
        model = ""
        if name in ("textcolor", "colorbox", "color"):
            model, rest = optional(rest)
        if name in ("underline", "textsl", "textsc", "textsuperscript", "textsubscript") and not rest.lstrip().startswith("{"):
            # TeX accepts a single unbraced token as a mandatory argument.
            from .preprocessor import _arguments
            values, rest = _arguments(rest, 1, None)
            if not values:
                report(document, match[0], "Missing text argument")
                return pre, core.RawText(match[0], parent), rest
            value = values[0]
        else:
            value, rest = argument(rest)
        if name in ("usetikzlibrary", "tikzset", "pgfplotsset", "forestset", "graphicspath"):
            return pre, core.RawText("", parent), rest
        if name in ("href", "url"):
            value = document.literals.get(value, value)
            if value.startswith("{") and value.endswith("}"):
                inner, tail = argument(value)
                if not tail:
                    value = inner
            title = value
            if name == "href":
                title, rest = argument(rest)
            if re.match(r"(?i)^doi:10\.\d{4,9}/", value):
                value = "https://doi.org/" + value[4:]
            elif name == "url" and re.match(r"(?i)^(?:www\.|(?:[a-z0-9-]+\.)+(?:com|org|net|edu|gov|io|[a-z]{2})(?:[/?#:]|$))", value):
                value = "https://" + value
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
                # A foreground reset before a block must not start an HTML
                # paragraph that hides the following MyST directive.
                if color.lower() == "black" and rest.lstrip().startswith(r"\begin{"):
                    return pre, core.RawText("", parent), rest
                # A declaration applies to the remainder of the current group.
                depth = 0
                end = len(rest)
                reset_end = None
                math_ranges = iter(self.math_pattern.finditer(rest))
                math = next(math_ranges, None)
                for index, char in enumerate(rest):
                    while math and index >= math.end():
                        math = next(math_ranges, None)
                    if math and math.start() <= index:
                        continue
                    backslashes = 0
                    if char in "\\{}":
                        previous = index - 1
                        while previous >= 0 and rest[previous] == "\\":
                            backslashes += 1
                            previous -= 1
                    escaped = backslashes % 2 == 1
                    # A black reset immediately before a paragraph restores the
                    # surrounding foreground, rather than wrapping a block in spans.
                    if depth == 0 and color.lower() != "black" and char == "\\" and not escaped:
                        reset = re.match(r"\\color\s*\{\s*black\s*\}(?=\s*\\para(?![A-Za-z]))", rest[index:])
                        if reset:
                            end = index
                            reset_end = index + reset.end()
                            break
                    if char == "{" and not escaped:
                        depth += 1
                    elif char == "}" and not escaped:
                        if depth == 0:
                            end = index
                            break
                        depth -= 1
                value, rest = rest[:end], rest[reset_end if reset_end is not None else end:]
            else:
                value, rest = argument(rest)
            return pre, Wrapped(value, parent, f'<span style="{property_name}: {color}">', "</span>"), rest
        wrappers = {"textsl": ("<em>", "</em>"), "underline": ("<u>", "</u>"), "textsc": ('<span style="font-variant: small-caps">', "</span>"),
                    "fbox": ('<span style="border: 1px solid; padding: 0.1em">', "</span>"),
                    "textsuperscript": ("<sup>", "</sup>"), "textsubscript": ("<sub>", "</sub>")}
        before, after = wrappers[name]
        return pre, Wrapped(value, parent, before, after), rest


class SubfloatSearcher(CommandSearcher):
    """Parse legacy subfigure groups before extracting their graphics."""
    pattern = re.compile(r"\\(subfloat|subfigure)(?![A-Za-z])")


class EnvironmentSearcher(core.Searcher):
    pattern = re.compile(r"\\begin\{(abstract|description|quote|quotation|displayquote|center|flushleft|flushright|preview|mdframed|minipage|scriptsize|small|algorithmic)\}")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        name = match.group(1)
        pre, content, post = begin_end_split(string, rf"\begin{{{name}}}", rf"\end{{{name}}}")
        if name == "preview":
            return pre, Wrapped(content, parent), post
        if name == "minipage":
            original = content
            try:
                for _ in range(3):
                    _, content = optional(content)
                _, content = argument(content)
            except ValueError:
                report(parent.search_class(core.Document), match.group(), "Invalid minipage arguments were preserved")
                content = original
            return pre, Wrapped(content, parent), post
        if name == "algorithmic":
            _, content = optional(content)
            content = re.sub(r"\\(?:FOR|For)\b", r"\n\n**for** ", content)
            content = re.sub(r"\\(?:ENDFOR|EndFor)\b", "\n\n**end for**\n\n", content)
            content = re.sub(r"\\(?:STATE|State)\b", "\n\n", content)
            return pre, Block(content, parent, "container pytexmd-algorithmic"), post
        if name in ("scriptsize", "small"):
            return pre, Wrapped(content, parent), post
        if name == "mdframed":
            _, content = optional(content)
        if name == "description":
            try:
                _, content = optional(content)
            except ValueError:
                report(parent.search_class(core.Document), match.group(), "Unclosed description option was preserved")
            return pre, Description(content, parent), post
        if name in ("quote", "quotation", "displayquote"):
            return pre, Quote(content, parent), post
        if name == "abstract":
            return pre, Block(content, parent, "admonition Abstract"), post
        return pre, Block(content, parent, "container pytexmd-" + name), post


class Quote(Wrapped):
    def to_string(self):
        return "\n\n" + "\n".join("> " + line for line in super().to_string().strip().splitlines()) + "\n\n"


class Description(Wrapped):
    def __init__(self, content, parent):
        # Preserve nested environments so their items are handled by their own filters.
        pieces = []
        last = 0
        for match in outer_list_items(content):
            pieces.append(content[last:match.start()])
            try:
                title, tail = optional(content[match.end():])
            except ValueError:
                pieces.append(content[match.start():match.end()])
                last = match.end()
                continue
            consumed = len(content[match.end():]) - len(tail)
            pieces.append("\n\n**" + title + "**\n\n")
            last = match.end() + consumed
        pieces.append(content[last:])
        super().__init__("".join(pieces), parent, "\n\n", "\n\n")


class OrphanEnvironmentEndSearcher(core.Searcher):
    def __init__(self, names):
        self.pattern = re.compile(r"\\end\{(" + "|".join(re.escape(name) for name in names) + r")\}")

    def position(self, source):
        match = self.pattern.search(source)
        return match.start() if match else -1

    def split_and_create(self, source, parent):
        match = self.pattern.search(source)
        report(parent.search_class(core.Document), match[0],
               "Unmatched environment ending in the LaTeX source was omitted")
        return source[:match.start()], core.RawText("", parent), source[match.end():]


class OrphanItemSearcher(core.Searcher):
    def position(self, source):
        from .enumitem import ItemizeItem
        return ItemizeItem.position(source)

    def split_and_create(self, source, parent):
        from .enumitem import ItemizeItem
        report(parent.search_class(core.Document), r"\item",
               "List item outside a list environment was preserved as a bullet")
        return ItemizeItem.split_and_create(source, parent)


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
    from .tables import ThreePartTableSearcher, TableNoteMarkerSearcher
    return [CommandSearcher(), EnvironmentSearcher(), ThreePartTableSearcher(), TableNoteMarkerSearcher()]
