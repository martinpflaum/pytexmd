__all__ = ["do_commands","do_newenvironment"]

import re
import warnings

from .extended import CommandSearcher, ConversionWarning, argument, optional
from .splitting import first_char_brace,split_on_first_brace,split_on_next,begin_end_split,position_of
from ..config import DEFAULT_MATHJAX_MACROS


_CONTROL_SEQUENCE = re.compile(r"\\(?:[A-Za-z@]+|[^\n])")
_MACRO_DECLARATION = re.compile(r"\\(newcommandx?|renewcommandx?|providecommandx?|DeclareMathOperator|def)\*?(?![A-Za-z])")
_ENV_DECLARATION = re.compile(r"\\(?:newenvironment|renewenvironment)\*?(?![A-Za-z])")
_PARAMETER = re.compile(r"#([1-9])")
_CONVERTER_COMMANDS = {r"\para", r"\tightlist"}
_STRUCTURAL_REDEFINITIONS = {
    r"\part", r"\chapter", r"\section", r"\subsection", r"\subsubsection",
    r"\paragraph", r"\subparagraph", r"\contentsname", r"\bibname", r"\refname",
}
_LITERAL_IFX = re.compile(
    r"\\ifx\s*([A-Za-z0-9])\s*([A-Za-z0-9])\s*((?:(?!\\if|\\else|\\fi).)*)"
    r"\\else\s*((?:(?!\\if|\\else|\\fi).)*)\\fi", re.DOTALL,
)
_CONDITIONAL_TOKEN = re.compile(r"\\(?:if[A-Za-z]*|else|fi)(?![A-Za-z])")
_MODE_TOKEN = re.compile(r"\\(?:ifhmode|text|textrm|textsf|textsc|textnormal|mbox)(?![A-Za-z])")
_FOOTNOTE_MARK = re.compile(r"\\footnotemark(?![A-Za-z])")
_FOOTNOTE_TEXT = re.compile(r"\\footnotetext(?![A-Za-z])")
_TABULAR = re.compile(r"\\begin\{(tabular\*?|tabularx|longtable)\}")


def _replace_ifhmode(source, hmode):
    """Resolve ``\\ifhmode`` while retaining nested text-mode semantics."""
    output = []
    cursor = 0
    while match := _MODE_TOKEN.search(source, cursor):
        if match[0] != r"\ifhmode":
            try:
                content, rest = argument(source[match.end():])
            except ValueError:
                output.append(source[cursor:match.end()])
                cursor = match.end()
                continue
            output.append(source[cursor:match.start()])
            output.append(match[0] + "{" + _replace_ifhmode(content, True) + "}")
            cursor = len(source) - len(rest)
            continue

        depth = 0
        otherwise = None
        ending = None
        for token in _CONDITIONAL_TOKEN.finditer(source, match.end()):
            if token[0] == r"\iff":
                continue
            if token[0].startswith(r"\if"):
                depth += 1
            elif token[0] == r"\else":
                if depth == 0 and otherwise is None:
                    otherwise = token
            elif depth == 0:
                ending = token
                break
            else:
                depth -= 1
        if ending is None:
            break
        branch_end = otherwise.start() if otherwise is not None else ending.start()
        if hmode:
            selected = source[match.end():branch_end]
        else:
            selected = source[otherwise.end():ending.start()] if otherwise is not None else ""
        output.append(source[cursor:match.start()])
        output.append(_replace_ifhmode(selected, hmode))
        cursor = ending.end()
    output.append(source[cursor:])
    return "".join(output)


def _replace_math_conditionals(source):
    """Evaluate horizontal-mode tests in the math arguments of ensuremath."""
    output = []
    cursor = 0
    pattern = re.compile(r"\\ensuremath(?![A-Za-z])")
    while match := pattern.search(source, cursor):
        try:
            content, rest = argument(source[match.end():])
        except ValueError:
            output.append(source[cursor:match.end()])
            cursor = match.end()
            continue
        output.append(source[cursor:match.start()])
        output.append(match[0] + "{" + _replace_ifhmode(content, False) + "}")
        cursor = len(source) - len(rest)
    output.append(source[cursor:])
    return "".join(output)


def _xargs_default_value(value):
    """Remove the grouping braces discarded by xkeyval default parsing."""
    value = value.strip()
    for _ in range(3):
        if not value.startswith("{"):
            break
        inner, rest = argument(value)
        if rest:
            break
        value = inner
    return value


def _xargs_defaults(spec, count):
    """Parse xargs' comma-separated numbered optional-argument defaults."""
    entries = []
    start = 0
    depth = 0
    escaped = False
    for index, char in enumerate(spec):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                raise ValueError("unbalanced xargs defaults")
        elif char == "," and depth == 0:
            entries.append(spec[start:index])
            start = index + 1
    if depth:
        raise ValueError("unbalanced xargs defaults")
    entries.append(spec[start:])

    defaults = {}
    default_flag = None
    for entry in entries:
        if not entry.strip():
            continue
        key, separator, value = entry.partition("=")
        key = key.strip()
        value = _xargs_default_value(value) if separator else ""
        if key == "usedefault":
            default_flag = value
            continue
        if not re.fullmatch(r"[1-9]", key) or int(key) > count:
            raise ValueError("unsupported xargs default")
        defaults[int(key)] = value
    return defaults, default_flag


def _arguments(rest, count, default, default_flag=None):
    values = []
    defaults = default if isinstance(default, dict) else {1: default} if default is not None else {}
    for position in range(1, count + 1):
        if position in defaults:
            if rest.lstrip().startswith("["):
                value, rest = optional(rest)
                if default_flag is not None and value == default_flag:
                    value = defaults[position]
            else:
                value = defaults[position]
            values.append(value)
            continue
        rest = rest.lstrip()
        if rest.startswith("{"):
            value, rest = argument(rest)
        elif rest:
            control = _CONTROL_SEQUENCE.match(rest)
            end = control.end() if control else 1
            value, rest = rest[:end], rest[end:]
        else:
            return None, rest
        values.append(value)
    return values, rest


def _replace_parameters(template, arguments):
    result = []
    cursor = 0

    def append(value):
        if not value:
            return
        # Definition bodies are tokenized before parameters are substituted.
        # Do not accidentally create a new control word when serializing the
        # join between a control word and a substituted argument (or its tail).
        if result and re.search(r"\\[A-Za-z@]+$", result[-1]) and re.match(r"[A-Za-z@]", value):
            result.append(" ")
        result.append(value)

    for match in _PARAMETER.finditer(template):
        append(template[cursor:match.start()])
        index = int(match[1])
        append(arguments[index - 1] if index <= len(arguments) else match[0])
        cursor = match.end()
    append(template[cursor:])
    return "".join(result)


def _expand_until_stable(source, expand, kind):
    seen = set()
    initial_size = len(source)
    for _ in range(32):
        seen.add(source)
        expanded = expand(source)
        if expanded == source:
            return source
        if expanded in seen or len(expanded) > max(initial_size * 8, 262144):
            break
        source = expanded
    warnings.warn(f"Stopped expanding recursive LaTeX {kind}", ConversionWarning, stacklevel=2)
    return source


def expand_column_types(source):
    """Expand simple column aliases in subsequent tabular specifications."""
    pattern = re.compile(r"\\newcolumntype\b|\\begin\{(tabular\*?|tabularx|longtable)\}")
    aliases = {}
    output = []
    cursor = 0

    class ExpansionLimit(Exception):
        pass

    def expand_spec(spec, seen, depth, budget):
        if depth > 32:
            raise ExpansionLimit
        result = []

        def append(value):
            budget[0] -= len(value)
            if budget[0] < 0:
                raise ExpansionLimit
            result.append(value)

        while spec:
            budget[1] -= 1
            if budget[1] < 0:
                raise ExpansionLimit
            char, spec = spec[0], spec[1:]
            if char in "@!><pmb":
                try:
                    value, spec = argument(spec)
                except ValueError:
                    append(char + spec)
                    break
                append(char + "{" + value + "}")
            elif char == "*":
                try:
                    number = re.match(r"\s*(\d+)", spec)
                    if number:
                        count, spec = number.group(1), spec[number.end():]
                    else:
                        count, spec = argument(spec)
                    repeated, spec = argument(spec)
                except ValueError:
                    append(char + spec)
                    break
                append("*{" + count + "}{")
                result.append(expand_spec(repeated, seen, depth + 1, budget))
                append("}")
            elif char in aliases and char not in seen:
                result.append(expand_spec(aliases[char], seen | {char}, depth + 1, budget))
            else:
                append(char)
        return "".join(result)

    while match := pattern.search(source, cursor):
        output.append(source[cursor:match.start()])
        rest = source[match.end():]
        try:
            if not match.group(1):
                name, tail = argument(rest)
                if tail.lstrip().startswith("["):
                    aliases.pop(name, None)
                    output.append(match.group())
                    cursor = match.end()
                    continue
                definition, tail = argument(tail)
                if len(name) != 1 or not name.isalpha():
                    raise ValueError("unsupported column type")
                aliases[name] = definition
            else:
                _, tail = optional(rest)
                if match.group(1) in ("tabular*", "tabularx"):
                    _, tail = argument(tail)
                _, tail = optional(tail)
                spec_start = len(source) - len(tail)
                spec, tail = argument(tail)
                try:
                    limit = max(len(spec) * 8, 262144)
                    expanded = expand_spec(spec, frozenset(), 0, [limit, limit * 2])
                except ExpansionLimit:
                    warnings.warn("Stopped expanding LaTeX column types: expansion limit exceeded",
                                  ConversionWarning, stacklevel=2)
                    output.append(source[match.start():len(source) - len(tail)])
                else:
                    output.append(source[match.start():spec_start] + "{" + expanded + "}")
            cursor = len(source) - len(tail)
        except ValueError:
            output.append(match.group())
            cursor = match.end()
    output.append(source[cursor:])
    return "".join(output)


def _tabular_column(source, stop):
    """Return the top-level cell index at ``stop`` in tabular content."""
    column = 0
    index = 0
    braces = environments = 0
    math = ""
    while index < stop:
        token = source[index:]
        environment = re.match(r"\\(begin|end)\{[^}]+\}", token)
        if environment:
            environments += 1 if environment[1] == "begin" else -1
            index = environment.end()
            continue
        if token.startswith((r"\(", r"\[")):
            math = token[:2]
            index += 2
            continue
        if token.startswith((r"\)", r"\]")):
            math = ""
            index += 2
            continue
        if source[index] == "$":
            math = "" if math else "$"
        if not braces and not environments and not math:
            if token.startswith(r"\\"):
                column = 0
                index += 2
                try:
                    _, rest = optional(source[index:])
                    index = len(source) - len(rest)
                except ValueError:
                    pass
                continue
            if source[index] == "&":
                column += 1
                index += 1
                continue
        if source[index] == "\\":
            index += 2
            continue
        if source[index] == "{":
            braces += 1
        elif source[index] == "}":
            braces = max(0, braces - 1)
        index += 1
    return column


def _math_footnote_locations(source):
    """Find footnote marks that table/math conversion would hide in math."""
    locations = {}
    for math in CommandSearcher.math_pattern.finditer(source):
        token = math[0]
        if token.startswith("$$"):
            closing = opening = "$$"
        elif token.startswith("$"):
            closing = opening = "$"
        elif token.startswith(r"\("):
            closing, opening = r"\)", r"\("
        elif token.startswith(r"\["):
            closing, opening = r"\]", r"\["
        else:
            continue
        for mark in _FOOTNOTE_MARK.finditer(source, math.start(), math.end()):
            locations[mark.start()] = (closing, opening)

    from .tables import columns

    cursor = 0
    while match := _TABULAR.search(source, cursor):
        closing = rf"\end{{{match[1]}}}"
        _, content, post = begin_end_split(source[match.start():], match[0], closing)
        cursor = len(source) - len(post)
        rest = content
        try:
            _, rest = optional(rest)
            if match[1] in ("tabular*", "tabularx"):
                _, rest = argument(rest)
            _, rest = optional(rest)
            specification, body = argument(rest)
            alignments = columns(specification, with_math=True)
        except ValueError:
            continue
        # Column spans can change the source-to-column mapping. Leave these
        # tables for the regular converter instead of guessing at math mode.
        if re.search(r"\\(?:multicolumn|multirow)(?![A-Za-z])", body):
            continue
        body_start = len(content) - len(body)
        for mark in _FOOTNOTE_MARK.finditer(body):
            column = _tabular_column(body, mark.start())
            if column < len(alignments) and alignments[column][2]:
                absolute = match.end() + body_start + mark.start()
                locations.setdefault(absolute, ("$", "$"))
    return locations


def _restore_math_footnotes(source):
    """Move math-adjacent footnote marks into text and pair their bodies."""
    locations = _math_footnote_locations(source)
    if not locations:
        return source

    texts = []
    used_labels = set()
    for match in _FOOTNOTE_TEXT.finditer(source):
        try:
            label, rest = optional(source[match.end():])
        except ValueError:
            continue
        texts.append({"match": match, "end": len(source) - len(rest),
                      "label": label, "assigned": False})
        if label:
            used_labels.add(label)
    for match in _FOOTNOTE_MARK.finditer(source):
        try:
            label, _ = optional(source[match.end():])
        except ValueError:
            continue
        if label:
            used_labels.add(label)

    serial = 1

    def new_label():
        nonlocal serial
        while f"math-{serial}" in used_labels:
            serial += 1
        label = f"math-{serial}"
        used_labels.add(label)
        serial += 1
        return label

    replacements = []
    for start in sorted(locations):
        match = _FOOTNOTE_MARK.match(source, start)
        try:
            label, rest = optional(source[match.end():])
        except ValueError:
            continue
        end = len(source) - len(rest)
        if rest != source[match.end():] and label:
            command = source[start:end]
        else:
            if not label:
                label = new_label()
            command = match[0] + "[" + label + "]"
        closing, opening = locations[start]
        replacements.append((start, end, closing + command + opening + r"\vphantom{0}"))

        for text in texts:
            if text["assigned"] or text["label"] or text["match"].start() <= start:
                continue
            text["assigned"] = True
            replacement = text["match"][0] + "[" + label + "]"
            replacements.append((text["match"].start(), text["end"], replacement))
            break

    for start, end, replacement in sorted(replacements, reverse=True):
        source = source[:start] + replacement + source[end:]
    return source


def execute_on_pattern(string: str, arg_num: int, command_name: str, command_pattern: str) -> str:
    """
    Expands a LaTeX command pattern in the string.

    Args:
        string (str): The input string.
        arg_num (int): Number of arguments for the command.
        command_name (str): The command name to match.
        command_pattern (str): The pattern to replace.

    Returns:
        str: The string with expanded command patterns.

    Example:
        >>> s = r"\\foo{a}{b}"
        >>> execute_on_pattern(s, 2, "\\foo", "#1+#2")
        'a+b'
    """
    out = ""
    while(True):
        pattern_instance = command_pattern
        pre,post = split_on_next(string,command_name)
        if string == pre:    
            out += pre
            break
        for k in range(arg_num):
            
            content = ""
            if first_char_brace(post):  
                content,post = split_on_first_brace(post)
            elif first_char_brace(post,"["):
                content,post = split_on_first_brace(post,"[","]")
            pattern_instance = pattern_instance.replace("#"+str(k+1),content)

        string = post
        out += pre + pattern_instance

    return out


_BRANCH_TOKEN = re.compile(r"\\newif\s*\\if([A-Za-z@]+)|\\(?:[A-Za-z@]+|[^\n])|[{}]")


def _literal_branches(source, switches=None, *, resolve_switches=False):
    """Select literal and directly assigned TeX switches in source order."""
    # TeX compares the digit token with the following space token.
    source = re.sub(r"\\if[0-9](?=\s)", lambda _: r"\iffalse", source)
    if not resolve_switches and r"\iffalse" not in source and r"\iftrue" not in source:
        return source
    if switches is None:
        switches = {}
    stack = []
    groups = []
    output = []
    cursor = 0
    for token in _BRANCH_TOKEN.finditer(source):
        command = token[0]
        if resolve_switches and not stack:
            if command in ("{", r"\begingroup"):
                groups.append(switches.copy())
            elif command in ("}", r"\endgroup") and groups:
                switches.clear()
                switches.update(groups.pop())
        if token[1]:
            if resolve_switches and not stack:
                switches[token[1]] = False
                output.append(source[cursor:token.start()])
                cursor = token.end()
            continue
        # Recurse into the selected branch before applying assignments there.
        if switches and not stack and command.endswith(("true", "false")):
            enabled = command.endswith("true")
            name = command[1:-4] if enabled else command[1:-5]
            if name in switches:
                switches[name] = enabled
                output.append(source[cursor:token.start()])
                cursor = token.end()
                continue
        if command in (r"\iffalse", r"\iftrue") or (command.startswith(r"\if") and command[3:] in switches):
            stack.append((token, None))
        elif stack and command.startswith(r"\if") and command not in (r"\iff", r"\ifthenelse"):
            stack.append((None, None))
        elif stack and command == r"\else":
            stack[-1] = (stack[-1][0], token)
        elif stack and command == r"\fi":
            opening, alternate = stack.pop()
            if stack or opening is None:
                continue
            output.append(source[cursor:opening.start()])
            if opening[0] == r"\iftrue" or switches.get(opening[0][3:], False):
                branch = source[opening.end():alternate.start() if alternate else token.start()]
            else:
                branch = source[alternate.end():token.start()] if alternate else ""
            output.append(_literal_branches(branch, switches, resolve_switches=resolve_switches))
            cursor = token.end()
    output.append(source[cursor:])
    return "".join(output)


def _delimited_argument(source, delimiter):
    """Read a single delimited TeX argument, respecting grouped contents."""
    depth = 0
    for token in re.finditer(r"\\(?:[A-Za-z@]+|.)|\$\$|[{}]", source):
        if token[0] == delimiter and depth == 0:
            return [source[:token.start()].lstrip()], source[token.end():]
        if token[0] == "{":
            depth += 1
        elif token[0] == "}":
            depth -= 1
            if depth < 0:
                break
    return None, source


def do_commands(string: str, mathjax_macros=None) -> str:
    """
    Processes all LaTeX \\newcommand definitions and applies them.

    Args:
        string (str): The input string.

    Returns:
        str: The string with commands expanded.

    Example:
        >>> s = r"\\newcommand{\\foo}[2]{#1+#2} \\foo{a}{b}"
        >>> do_commands(s)
        'a+b'
    """
    commands = {}
    supplied_macros = mathjax_macros or {}
    output = []
    cursor = 0
    while match := _MACRO_DECLARATION.search(string, cursor):
        output.append(string[cursor:match.start()])
        rest = string[match.end():].lstrip()
        try:
            control = _CONTROL_SEQUENCE.match(rest)
            if control:
                name, rest = control[0], rest[control.end():]
            else:
                if match[1] == "def":
                    raise ValueError("unsupported def")
                name, rest = argument(rest)
            count, rest = (None, rest) if match[1] == "def" else optional(rest)
            count = int(count or 0)
            delimiter = None
            if match[1] == "def" and (params := re.match(r"\s*((?:#[1-9])+)(?=\{)", rest)):
                count = len(params[1]) // 2
                if params[1] != "#1#2#3#4#5#6#7#8#9"[:2 * count]:
                    raise ValueError("non-sequential macro parameters")
                rest = rest[params.end():]
            if match[1] == "def" and (display := re.match(r"\s*#1\$\$#2\$\$(?=\{)", rest)):
                count, delimiter = 2, "$$"
                rest = rest[display.end():]
            if match[1] == "def" and (end_token := re.match(r"\s*#1(\\[A-Za-z@]+)\s*(?=\{)", rest)):
                count, delimiter = 1, end_token[1]
                rest = rest[end_token.end():]
            default = None
            default_flag = None
            if match[1] != "def" and rest.lstrip().startswith("["):
                default, rest = optional(rest)
                if match[1].endswith("commandx"):
                    default, default_flag = _xargs_defaults(default, count)
            body, rest = argument(rest)
        except ValueError:
            output.append(match[0])
            cursor = match.end()
            continue
        if match[1] == "def" and (
            name in (r"\labelenumi", r"\labelenumii", r"\labelenumiii", r"\labelenumiv")
            or re.search(r"\\(?:if[a-zA-Z]*|else|fi)\b", body)
        ):
            output.append(string[match.start():len(string) - len(rest)])
            cursor = len(string) - len(rest)
            continue
        if match[1] in ("renewcommand", "renewcommandx", "def") and (
            name in _STRUCTURAL_REDEFINITIONS or name.startswith(r"\the") and name != r"\theta"
        ):
            output.append(string[match.start():len(string) - len(rest)])
            cursor = len(string) - len(rest)
            continue
        if match[1] == "DeclareMathOperator":
            body = r"\operatorname" + ("*" if match[0].endswith("*") else "") + "{" + body + "}"
        prefer_mathjax = name[1:] in supplied_macros or (
            mathjax_macros is None and name[1:] in DEFAULT_MATHJAX_MACROS
            and re.search(r"PYTEXMDLITERAL|_PLACEHOLDER|\\(?:raisebox|if[a-z]*|LLcornersymbol)\b", body)
        )
        if prefer_mathjax:
            commands.pop(name, None)
        elif name not in _CONVERTER_COMMANDS and _CONTROL_SEQUENCE.fullmatch(name):
            definition = (count, default, body, default_flag, delimiter)
            if match[1] in ("providecommand", "providecommandx"):
                # Bibliography generators provide print-only fallbacks for
                # commands that already have native HTML renderers.
                if name not in (r"\href", r"\url", r"\texttt"):
                    commands.setdefault(name, definition)
            else:
                commands[name] = definition
        cursor = len(string) - len(rest)
    output.append(string[cursor:])
    string = "".join(output)
    if not commands:
        return string

    def expand(source):
        output = []
        cursor = 0
        while match := _CONTROL_SEQUENCE.search(source, cursor):
            definition = commands.get(match[0])
            if definition is None:
                output.append(source[cursor:match.end()])
                cursor = match.end()
                continue
            count, default, body, default_flag, delimiter = definition
            output.append(source[cursor:match.start()])
            if delimiter:
                args, rest = [], source[match.end():]
                for _ in range(count):
                    part, rest = _delimited_argument(rest, delimiter)
                    if part is None:
                        args = None
                        break
                    args.extend(part)
            else:
                args, rest = _arguments(source[match.end():], count, default, default_flag)
            if args is None:
                output.append(match[0])
                cursor = match.end()
                continue
            replacement = _replace_parameters(body, args)
            replacement = _LITERAL_IFX.sub(
                lambda conditional: conditional[3] if conditional[1] == conditional[2] else conditional[4],
                replacement,
            )
            # TeX expands tokens without merging a control word with a following
            # letter. Keep that boundary when serializing expansion back to text.
            if re.search(r"\\[A-Za-z@]+$", replacement) and re.match(r"[A-Za-z@]", rest):
                replacement += " "
            output.append(replacement)
            cursor = len(source) - len(rest)
        output.append(source[cursor:])
        return "".join(output)

    return _expand_until_stable(string, expand, "commands")


def execute_enviroment_on_pattern(string: str, environment_name: str, arg_num: int, begin: str, end: str) -> str:
    """
    Expands a LaTeX environment pattern in the string.

    Args:
        string (str): The input string.
        environment_name (str): The environment name to match.
        arg_num (int): Number of arguments for the environment.
        begin (str): Begin pattern.
        end (str): End pattern.

    Returns:
        str: The string with expanded environment patterns.

    Example:
        >>> s = r"\\begin{foo}{a}{b}content\\end{foo}"
        >>> execute_enviroment_on_pattern(s, "foo", 2, "<b>#1 #2>", "</b>")
        '<b>a b>content</b>'
    """
    out = ""
    while(True):
        begin_instance = begin
        end_instance = end
        if not "\\begin{"+environment_name+"}" in string:    
            out += string
            break

        pre,content,post = begin_end_split(string,"\\begin{"+environment_name+"}","\\end{"+environment_name+"}")
        for k in range(arg_num):
            argument = ""
            if first_char_brace(content):  
                argument,content = split_on_first_brace(content)
            elif first_char_brace(content,"["):
                argument,content = split_on_first_brace(content,"[","]")
            end_instance = end_instance.replace("#"+str(k+1),argument)
            begin_instance = begin_instance.replace("#"+str(k+1),argument)
        string = post
        out += pre + begin_instance + content +  end_instance

    return out


def do_newenvironment(string: str) -> str:
    """
    Processes all LaTeX \\newenvironment definitions and applies them.

    Args:
        string (str): The input string.

    Returns:
        str: The string with environments expanded.

    Example:
        >>> s = r"\\newenvironment{foo}[2]{<b>#1 #2>}{</b>} \\begin{foo}{a}{b}content\\end{foo}"
        >>> do_newenvironment(s)
        '<b>a b>content</b>'
    """
    environments = {}
    output = []
    cursor = 0
    while match := _ENV_DECLARATION.search(string, cursor):
        output.append(string[cursor:match.start()])
        rest = string[match.end():]
        try:
            name, rest = argument(rest)
            count, rest = optional(rest)
            default = None
            if rest.lstrip().startswith("["):
                default, rest = optional(rest)
            begin, rest = argument(rest)
            end, rest = argument(rest)
            environments[name] = (int(count or 0), default, begin, end)
        except ValueError:
            output.append(match[0])
            cursor = match.end()
            continue
        cursor = len(string) - len(rest)
    output.append(string[cursor:])
    string = "".join(output)

    def expand(source):
        for name, (count, default, begin, end) in environments.items():
            opening, closing = rf"\begin{{{name}}}", rf"\end{{{name}}}"
            output = []
            while opening in source:
                before, body, rest = begin_end_split(source, opening, closing)
                args, body = _arguments(body, count, default)
                if args is None:
                    break
                output.extend((before, _replace_parameters(begin, args), body, _replace_parameters(end, args)))
                source = rest
            source = "".join(output) + source
        return source

    return _expand_until_stable(string, expand, "environments") if environments else string



def clean_junk_safe(latex_content:str)->str:
    """
    Cleans up LaTeX content by removing unnecessary characters and formatting issues.

    Args:
        latex_content (str): The LaTeX content to be cleaned.
    
    Returns:
        str: The cleaned LaTeX content.

    Example:
        >>> clean_junk_safe("foo    bar\\n\\n\\n")
        'foo bar\\n\\n'
    """
    while "\\"*4 in latex_content:
        latex_content = latex_content.replace("\\"*4, "")
    while "\t" in latex_content:
        latex_content = latex_content.replace("\t"," ")
    while "  " in latex_content:
        latex_content = latex_content.replace("  "," ")
    while " \n" in latex_content:
        latex_content = latex_content.replace(" \n","\n")
    while "\n " in latex_content:
        latex_content = latex_content.replace("\n ","\n")
    while "\n\n\n" in latex_content:
        latex_content = latex_content.replace("\n\n\n","\n\n")
    
    XXDOUBLENEWLINEXX = "XXDOUBLENEWLINEXX"
    latex_content = latex_content.replace("\n\n",XXDOUBLENEWLINEXX)
    XXNEWLINECOMMANDXX = "XXNEWLINECOMMANDXX"
    latex_content = latex_content.replace("\n\\",XXNEWLINECOMMANDXX)
    XXBRACENEWLINEXX = "XXBRACENEWLINEXX"
    latex_content = latex_content.replace("}\n",XXBRACENEWLINEXX)
    XXBRACKETNEWLINEXX = "XXBRACKETNEWLINEXX"
    latex_content = latex_content.replace("]\n",XXBRACKETNEWLINEXX)
    XXKLAMMERNEWLINEXX = "XXKLAMMERNEWLINEXX"
    latex_content = latex_content.replace(")\n",XXKLAMMERNEWLINEXX)
    
    latex_content = latex_content.replace("\n"," ")

    latex_content = latex_content.replace(XXDOUBLENEWLINEXX,"\n\n")
    latex_content = latex_content.replace(XXNEWLINECOMMANDXX,"\n\\")
    latex_content = latex_content.replace(XXBRACENEWLINEXX,"}\n")
    latex_content = latex_content.replace(XXBRACKETNEWLINEXX,"]\n")
    latex_content = latex_content.replace(XXKLAMMERNEWLINEXX,")\n")
    return latex_content


def run_preprocessor(string: str, mathjax_macros=None) -> str:
    """
    Runs the full preprocessor pipeline on the input string.

    Args:
        string (str): The input string.

    Returns:
        str: The processed string.

    Example:
        >>> s = r"\\newcommand{\\foo}[1]{#1!} \\foo{bar}"
        >>> run_preprocessor(s)
        'bar!'
    """
    # cleveref permits a type override: \label[theorem]{key}.
    string = re.sub(r"\\label\s*\[[^]\n]*\]\s*(?=\{)", lambda match: r"\label", string)
    string = re.sub(r"\\(begin|end)\s+\{\s*([A-Za-z*]+)\s*\}",
                    lambda match: "\\" + match[1] + "{" + match[2] + "}", string)
    string = _literal_branches(string)
    string = clean_junk_safe(string)
    string = do_commands(string, mathjax_macros)
    string = re.sub(r"\\def\s*(?=\\theequation\s*\{)", lambda _: r"\renewcommand", string)
    string = do_newenvironment(string)
    # Standard article classes also use \appendix as an environment.
    string = re.sub(r"\\begin\{append(?:ix|ices)\}", lambda _: r"\appendix ", string)
    string = re.sub(r"\\end\{append(?:ix|ices)\}", "", string)
    # Read user switches after expansion. A switch in a macro body takes
    # effect at the call site, never when the macro is defined.
    if r"\newif" in string:
        string = _literal_branches(string, resolve_switches=True)
    string = _replace_math_conditionals(string)
    # The main pipeline also expands column types after this function. Doing
    # it here lets footnote repair identify automatic math cells; the second
    # expansion is idempotent.
    string = expand_column_types(string)
    string = _restore_math_footnotes(string)
    # Legacy short forms left undefined in some monograph chapters.
    string = re.sub(r"\\(subsec|labell)(?![A-Za-z])",
                    lambda match: {"subsec": r"\subsection*", "labell": r"\label"}[match[1]], string)
    return string
