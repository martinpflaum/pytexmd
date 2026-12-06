__all__ = ["do_commands","do_newenvironment"]

import re
import warnings

from .extended import ConversionWarning, argument, optional
from .splitting import first_char_brace,split_on_first_brace,split_on_next,begin_end_split,position_of
from ..config import DEFAULT_MATHJAX_MACROS


_CONTROL_SEQUENCE = re.compile(r"\\(?:[A-Za-z@]+|[^\n])")
_MACRO_DECLARATION = re.compile(r"\\(newcommand|renewcommand|providecommand|DeclareMathOperator)\*?(?![A-Za-z])")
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


def _arguments(rest, count, default):
    values = []
    if default is not None:
        if rest.lstrip().startswith("["):
            value, rest = optional(rest)
        else:
            value = default
        values.append(value)
    while len(values) < count:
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
    return _PARAMETER.sub(
        lambda match: arguments[int(match[1]) - 1] if int(match[1]) <= len(arguments) else match[0],
        template,
    )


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
                name, rest = argument(rest)
            count, rest = optional(rest)
            default = None
            if rest.lstrip().startswith("["):
                default, rest = optional(rest)
            body, rest = argument(rest)
            count = int(count or 0)
        except ValueError:
            output.append(match[0])
            cursor = match.end()
            continue
        if match[1] == "renewcommand" and (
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
            definition = (count, default, body)
            if match[1] == "providecommand":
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
            count, default, body = definition
            output.append(source[cursor:match.start()])
            args, rest = _arguments(source[match.end():], count, default)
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
    string = clean_junk_safe(string)
    string = do_commands(string, mathjax_macros)
    string = do_newenvironment(string)
    # Legacy short forms left undefined in some monograph chapters.
    string = re.sub(r"\\(subsec|labell)(?![A-Za-z])",
                    lambda match: {"subsec": r"\subsection*", "labell": r"\label"}[match[1]], string)
    return string
