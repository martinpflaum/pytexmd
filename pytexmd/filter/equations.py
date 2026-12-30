#%%
"""Equation filter classes and utilities for pytexmd.

This module provides classes and functions for parsing and processing LaTeX equations,
environments, and math for Markdown/MyST conversion.
"""

__all__ = [
    "apply_latex_protection",
    "TexArray",
    "BeginEquationEnumElement",
    "BeginEquationEnumSearcher",
    "InlineLatex",
    "LatexText",
    "Cases",
    "DoubleDolarLatex",
    "BeginEquationElement",
    "BeginAlignStar",
    "BeginAlignSearcher",
    "get_all_filters",
    "MultiEquationElement",
]

#%%
#from drawtex import contains_drawtex,get_drawtex_searchers
from .splitting import *
from .core import *
from .core import labels_for
from typing import List,Tuple,Union
from ..config import LATEX_REPLACEMENTS
import re as _re


def referenced_equations(preamble, source):
    """Return None for ordinary numbering or the labels selected by the package."""
    autonum = _re.search(r"\\usepackage(?:\[[^\]]*\])?\s*\{[^{}]*\bautonum\b", preamble)
    only_refs = False
    for settings in _re.findall(r"\\mathtoolsset\s*\{([^{}]*)\}", preamble):
        for option in settings.split(","):
            key, _, value = option.partition("=")
            if key.strip() == "showonlyrefs":
                only_refs = value.strip() != "false"
    if not (autonum or only_refs):
        return None
    commands = "eqref|eqrefnocheck|ref|cref|Cref|autoref" if autonum else "eqref|refeq"
    wanted = set()
    body = source.partition(r"\begin{document}")[2].partition(r"\end{document}")[0]
    for cmd, keys in _re.findall(r"\\(" + commands + r")\*?\s*\{([^{}]+)\}", body):
        wanted.update(k.strip() for k in (keys.split(",") if cmd in ("cref", "Cref") else [keys]))
    for keys in _re.findall(r"\\noeqref\s*\{([^{}]*)\}", body):
        wanted.update(k.strip() for k in keys.split(","))
    return wanted


_MANUAL_STEP = _re.compile(
    r"\\(?:(?:ref)?stepcounter\s*\{equation\}|addtocounter\s*\{equation\}\s*\{1\})"
    r"\s*\\tag\s*\{\s*\\theequation\s*\}"
)


def _handwritten_tag(content: str) -> str:
    r"""Return the value of a simple LaTeX ``\tag`` or ``\tag*`` command."""
    match = _re.search(r"\\tag\*?\s*(?=\{)", content)
    if not match:
        return ""
    from .extended import argument
    try:
        return argument(content[match.end():])[0].strip()
    except ValueError:
        return ""


def _display_content(children):
    content = "".join(child.to_string() for child in children)
    # Plain TeX's right-hand equation number is not a MathJax command.
    content = _re.sub(r"\\eqno\s*\(([^()\n]+)\)\s*$", r"\\tag{\1}", content)
    return "\n".join(line for line in content.splitlines() if line.strip()).strip()


def _equation_rows(content):
    """Return top-level rows paired with their original row separators."""
    from .extended import optional
    from .tables import split_top_level

    # amsmath ends an unfinished row before intertext. Preserve an explicit
    # break (including optional spacing) when the author supplied one.
    content = _re.sub(r"(?<=[^\\\s])(\s*)(?=\\(?:short)?intertext\b)",
                      lambda m: r"\\" + m[1] if not _re.search(
                          r"\\\\\s*\[[^]]*\]$", content[:m.start()]) else m[1], content)
    parts = split_top_level(content, r"\\")
    rows = []
    position = 0
    for index, row in enumerate(parts):
        position += len(row)
        separator = ""
        if index < len(parts) - 1:
            start = position
            position += 2
            _, tail = optional(content[position:])
            position = len(content) - len(tail)
            separator = content[start:position]
        rows.append((row, separator))
    return rows


_REPEATED_FONT = _re.compile(r"(\\(?:mathbb|mathcal|mathfrak|mathrm|mathbf))\s+(?=\1\s*\{)")


class SubequationsBoundary(RawText):
    def __init__(self, parent, begin, labels=()):
        super().__init__("", parent)
        self.begin = begin
        self.targets = [label_call(label, LabelType.EQ, owner=self) for label in labels]

    def to_string(self):
        return "".join(f"\n\n({target})=\n" for target in self.targets)

    def apply_counters(self, counters):
        if self.begin:
            parent_number = counters.step("equation")
            for target in self.targets:
                labels_for(self).names[target] = parent_number
            stack = counters.__dict__.setdefault("subequations_stack", [])
            stack.append((counters.representations.get("equation"),
                          counters.representations.get("parentequation")))
            counters.values["parentequation"] = counters.values["equation"]
            counters.representations["parentequation"] = parent_number
            counters.values["equation"] = 0
            counters.representations["equation"] = parent_number + r"\alph{equation}"
        elif counters.__dict__.get("subequations_stack"):
            counters.values["equation"] = counters.values["parentequation"]
            equation, parent = counters.subequations_stack.pop()
            for name, value in (("equation", equation), ("parentequation", parent)):
                if value is None:
                    counters.representations.pop(name, None)
                else:
                    counters.representations[name] = value


class SubequationsSearcher:
    pattern = _re.compile(r"\\(begin|end)\s*\{subequations\}")
    label = _re.compile(r"\s*\\label\s*\{([^{}]+)\}")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        begin = match[1] == "begin"
        rest = string[match.end():]
        labels = []
        if begin:
            while label := self.label.match(rest):
                labels.append(label[1])
                rest = rest[label.end():]
        return string[:match.start()], SubequationsBoundary(parent, begin, labels), rest


class EquationLabel(Element):
    def __init__(self,modifiable_content: str, parent: Element):
        super().__init__("",parent)
        self.label = label_call(
            modifiable_content, LabelType.EQ, rename=parent.handwritten_tag, owner=parent,
        )
        if self.label == "":
            self.label = "equation_label_error"
        parent.add_label(self.label)

    def to_string(self) -> str:
        return ""#"\\label{" + self.label + "}"
    
    @staticmethod
    def position(string: str) -> int:
        return position_of(string,"\\label")
    
    @staticmethod
    def split_and_create(string: str, parent: Element) -> Tuple[str, 'EquationLabel', str]:
        pre,modifiable_content = split_on_next(string,"\\label",save_split=False)
        content,post = split_on_first_brace(modifiable_content,"{","}")
        out = EquationLabel(content,parent)
        return pre,out,post

def apply_latex_protection(string: Element) -> Element:
    """Expands and protects LaTeX environments and commands in the given element.

    Args:
        string (Element): The element to process.

    Returns:
        Element: The processed element.
    """
    for node in string.all_childs():
        node._modifiable_content = _re.sub(
            r"(?<!\\)\\[ \t]+", lambda match: r"\,", node._modifiable_content,
        )
        node._modifiable_content = _re.sub(
            r"\\vspace\*?\s*\{[^{}]*\}", "", node._modifiable_content,
        )
        node._modifiable_content = _re.sub(
            r"\\lhook\s*(?:\\!|\\joinrel)?\s*\\longrightarrow",
            lambda match: r"\hookrightarrow", node._modifiable_content,
        )
        node._modifiable_content = _re.sub(
            r"\\longleftarrow\s*(?:\\!|\\joinrel)?\s*\\rhook",
            lambda match: r"\hookleftarrow", node._modifiable_content,
        )
    multiline = ["split", "multline","align","breqn","equation"]
    
    #expandon = [JunkSearch("\\begin{" + elem + "}",save_split=False) for elem in multiline]
    #expandon += [JunkSearch("\\end{" + elem + "}",save_split=False) for elem in multiline]
    expandon = []
    for old_val,new_val in LATEX_REPLACEMENTS:
        expandon.append(ReplaceSearcher(old_val,new_val,save_split=False))
    #expandon += [Cases,LatexText]#,ReplaceSearcher(r"\mathbbm",r"\mathbb"),ReplaceSearcher(r"\widebar",r"\overline")]
    expandon += [GuardianSearcher("\\",save_split=False),GuardianSearcher("$",save_split=False),GuardianSearcher("{",save_split=False),GuardianSearcher("}",save_split=False)]
    string.expand(expandon) #lol -- was das für ein fehler
    # Keep later prose filters (smart quotes, accents, font declarations) out
    # of mathematics, including plain tokens such as double primes and tildes.
    string._finish_up()
    return string


class InlineLatex(Element):
    """Represents inline LaTeX math ($...$).

    Example:
        >>> inline = InlineLatex("x^2", None)
        >>> isinstance(inline.to_string(), str)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element):
        """
        Args:
            modifiable_content (str): Content inside $...$.
            parent (Element): Parent element.
        """
        super().__init__(modifiable_content,parent)

    @staticmethod
    def position(string: str) -> int:
        if position_of(string,"$",save_split=False) == position_of(string,"$$",save_split=False):
            return -1
        else:
            return position_of(string,"$",save_split=False)
        
    @staticmethod
    def split_and_create(string: str, parent: Element) -> Tuple[str, 'InlineLatex', str]:
        """Split string and create InlineLatex element.

        Args:
            string (str): Input string.
            parent (Element): Parent element.

        Returns:
            Tuple[str, InlineLatex, str]: Pre-content, InlineLatex, post-content.
        """
        begin = string.index("$")
        depth = 0
        first_dollar = None
        for token in _re.finditer(r"\\[{}$]|[{}$]", string[begin + 1:]):
            if token[0] == "{":
                depth += 1
            elif token[0] == "}":
                depth = max(0, depth - 1)
            elif token[0] == "$":
                end = begin + 1 + token.start()
                if not depth:
                    break
                if first_dollar is None:
                    first_dollar = end
        else:
            if first_dollar is None:
                return string[:begin], RawText(r"\$", parent), string[begin + 1:]
            end = first_dollar
        out = InlineLatex(string[begin + 1:end], parent)
        return string[:begin], apply_latex_protection(out), string[end + 1:]

    def to_string(self) -> str:
        content = " ".join("".join(child.to_string() for child in self.children).split())
        content = _REPEATED_FONT.sub("", content)
        return f"${content}$"
class ParenthesizedMath(InlineLatex):
    """Convert LaTeX's explicit inline-math delimiters to MyST dollars."""

    @staticmethod
    def position(string):
        begin = string.find(r"\(")
        return begin if begin >= 0 and string.find(r"\)", begin + 2) >= 0 else -1

    @staticmethod
    def split_and_create(string, parent):
        before, content, after = begin_end_split(string, r"\(", r"\)")
        return before, apply_latex_protection(ParenthesizedMath(content, parent)), after


class DoubleDolarLatex(Element):
    """Represents display math ($$...$$).

    Example:
        >>> dbl = DoubleDolarLatex("x^2", None)
        >>> isinstance(dbl, DoubleDolarLatex)
        True
    """
    prio_elem = True
    def __init__(self, modifiable_content: str, parent: Element):
        """
        Args:
            modifiable_content (str): Content inside $$...$$.
            parent (Element): Parent element.
        """
        super().__init__(modifiable_content,parent)
        self.label = ""
        self.enumerated = False
        self.handwritten_tag = _handwritten_tag(modifiable_content)

    def add_label(self,label: str):
        if self.label != "":
            print("this label is going to be overwritten:", self.label, "new:", label)
        self.label = label.strip()

    def to_string(self) -> str:
        pre = "\n"
        if self.label != "":
            pre += "(" + self.label + ")=\n"
        pre += ":::{math}\n"

        out = _display_content(self.children)
        """        if not self.enumerated:
            if "\\notag" not in out:
                pre += "\\notag\n"
        """
        pre += out.strip()
        pre += "\n:::\n"
        return pre
    
    def _after_finish_up(self) -> None:
        if self.parent is not None:
            self.parent._propagate_colon_count(3)

    @staticmethod
    def position(string: str) -> int:
        return position_of(string,"$$",save_split=False)
        
    @staticmethod
    def split_and_create(string: str, parent: Element) -> Tuple[str, 'Undefined', str]:
        pre,modifiable_content = split_on_next(string,"$$",save_split=False)
        content,post = split_on_next(modifiable_content,"$$",save_split=False)  
        out = DoubleDolarLatex(content,parent)
        #out = Undefined("\n$$\n" + content.rstrip().lstrip() + "\n$$\n",parent)
        out.expand([EquationLabel])
        out = apply_latex_protection(out)
        out.expand([GuardianSearcher("\\\\")])
        #out.expand([ReplaceSearch("\\\\","</span><br><br><span class='display'>"),JunkSearch("&")])
        return pre,out,post


EQUATIONS_MAPPER = {r"\[":r"\begin{equation*}",r"\]":r"\end{equation*}"}

class DefaultEquation(Element):
    """Searcher for non-enumerated align-like environments.

    Example:
        >>> searcher = BeginAlignStar("\\begin{align*}", "\\end{align*}")
        >>> isinstance(searcher, BeginAlignStar)
        True
    """
    def __init__(self,modifiable_content: str, parent: Element, begin: str, end: str):
        """
        Args:
            begin (str): Begin delimiter.
            end (str): End delimiter.
        """
        super().__init__(modifiable_content,parent)
        if begin in EQUATIONS_MAPPER:
            begin = EQUATIONS_MAPPER[begin]
        if end in EQUATIONS_MAPPER:
            end = EQUATIONS_MAPPER[end]
        self.begin = begin
        self.end = end
        self.environment = _re.fullmatch(r"\\begin\{([^{}]+)\}", begin)
        self.environment = self.environment[1] if self.environment else ""
        self.equation_source = modifiable_content
        self.manual_step = bool(_MANUAL_STEP.search(modifiable_content))
        self.tags = None
        self.numberable = self.environment.rstrip("*") in {
            "equation", "align", "alignat", "flalign", "gather", "multline", "eqnarray",
        } and not self.environment.endswith("*")
        self.row_environment = self.environment.rstrip("*") in {
            "align", "alignat", "flalign", "gather", "eqnarray",
        }

        self.label = ""
        self.handwritten_tag = _handwritten_tag(modifiable_content)
        if "*" in self.begin:
            self.enumerated = False
        else:
            self.enumerated = True

    def add_label(self,label: str):
        if self.label != "":
            print("this label is going to be overwritten:", self.label, "new:", label)
        self.label = label.strip()

    def apply_numbers(self, step, printed_number, referenced=None):
        rows = (_equation_rows(self.equation_source)
                if self.row_environment else [(self.equation_source, "")])
        labels = iter(node.label for node in self.all_childs() if isinstance(node, EquationLabel))
        tags = []
        for row, _ in rows:
            manual = _MANUAL_STEP.search(row)
            explicit = "" if manual else _handwritten_tag(row)
            suppressed = _re.search(r"\\(?:nonumber|notag)\b", row)
            keys = _re.findall(r"\\label\s*\{([^{}]*)\}", row)
            selected = referenced is None or any(key.strip() in referenced for key in keys)
            # AMS align and gather also step on blank rows, including a
            # trailing row after a final explicit line break.
            automatic = self.numberable and selected and not suppressed and not _re.search(r"\\tag\*?\s*\{", row)
            tag = explicit or (step() if manual or automatic else "")
            targets = [next(labels, None) for _ in keys]
            if tag and not explicit:
                tag = printed_number(tag, targets)
            tags.append(tag if not explicit else "")
            for label in targets:
                if label and tag:
                    labels_for(self).names[label] = tag
        self.tags = tags

    def to_string(self) -> str:
        pre = "\n"
        labels = [node.label for node in self.all_childs() if isinstance(node, EquationLabel)]
        if not labels and self.label:
            labels = [self.label]
        for label in labels:
            pre += f"({label})=\n"
        out = _display_content(self.children)
        if self.tags is not None:
            if self.manual_step:
                out = _MANUAL_STEP.sub("", out)
            rows = _equation_rows(out) if self.row_environment else [(out, "")]
            out = " ".join(
                _re.sub(r"\\(?:nonumber|notag)\b", "", row).strip()
                + (rf"\tag{{{self.tags[index]}}}"
                   if index < len(self.tags) and self.tags[index] else "")
                + (" " + separator if separator else "")
                for index, (row, separator) in enumerate(rows)
            )
        if self.row_environment or self.environment.rstrip("*") == "multline":
            env = self.environment.rstrip("*")
            env = "align" if env == "eqnarray" else env
            return pre + f":::{{math}}\n:nowrap:\n\n\\begin{{{env}*}}\n{out}\n\\end{{{env}*}}\n:::\n"
        if r"\\" in out:
            return pre + f":::{{math}}\n:nowrap:\n\n\\[\n{out}\n\\]\n:::\n"
        return pre + f":::{{math}}\n{out}\n:::\n"

    def _after_finish_up(self) -> None:
        if self.parent is not None:
            self.parent._propagate_colon_count(3)


# TikZ-family environments that should be emitted as {tikz} directives rather
# than {math} blocks.  The environment content is preserved as-is; for envs
# other than tikzpicture the caller is responsible for loading the required
# LaTeX package (e.g. tikz-cd via tikz_latex_preamble in conf.py).
_TIKZ_ENVS = [
    "tikzpicture",
    "tikzcd",
    "tikzfadingfrompicture",
]

def _extract_tikz_only(content: str):
    """Return ``(tikz_content, label, env_name)`` if *content* consists solely
    of a recognised TikZ-family environment plus an optional ``\\label``,
    otherwise ``None``.

    For ``tikzpicture`` the inner content (without the begin/end tags) is
    returned.  For every other environment the full ``\\begin{env}...\\end{env}``
    block is returned so that sphinxcontrib-tikz receives a self-contained
    snippet.
    """
    work = content

    # Pull out \label{...} if present
    raw_label = ""
    label_match = _re.search(r"\\label\s*\{([^}]*)\}", work)
    if label_match:
        raw_label = label_match.group(1).strip()
        work = work[:label_match.start()] + work[label_match.end():]

    for env_name in _TIKZ_ENVS:
        begin_tok = "\\begin{" + env_name + "}"
        end_tok   = "\\end{"   + env_name + "}"
        begin_pos = work.find(begin_tok)
        end_pos   = work.find(end_tok)
        if begin_pos == -1 or end_pos == -1:
            continue

        remaining = work[:begin_pos] + work[end_pos + len(end_tok):]
        if remaining.strip():
            continue  # real math content exists alongside the figure

        if env_name == "tikzpicture":
            # Strip the wrapper tags; sphinxcontrib-tikz adds them back
            tikz_content = work[begin_pos + len(begin_tok):end_pos]
        else:
            # Keep the full environment so sphinxcontrib-tikz gets a valid snippet
            tikz_content = work[begin_pos:end_pos + len(end_tok)]

        return tikz_content, raw_label, env_name

    return None


class MultiEquationElement(Element):
    """Container for multiple equation blocks produced by splitting a multi-label
    align environment.  Each child is a separate :class:`DefaultEquation`.
    """

    def __init__(self, parent: Element):
        super().__init__("", parent)
        self.children = []

    def to_string(self) -> str:
        return "".join(child.to_string() for child in self.children)

    def _after_finish_up(self) -> None:
        if self.parent is not None:
            self.parent._propagate_colon_count(3)


class DefaultEquationSearcher():
    """Searcher for enumerated align-like environments.

    Example:
        >>> searcher = BeginAlignSearcher("\\begin{align}", "\\end{align}")
        >>> isinstance(searcher, BeginAlignSearcher)
        True
    """
    def __init__(self, begin: str, end: str):
        """
        Args:
            begin (str): Begin delimiter.
            end (str): End delimiter.
        """
        super().__init__()
        self.begin,self.end = begin,end
        self.explicit_math = _re.compile(r"(?<!\\)\\\[(.*?)((?<!\\)\\\])", _re.DOTALL) if begin == r"\[" else None

    def position(self, string: str) -> int:
        """Find position of begin delimiter.

        Args:
            string (str): Input string.

        Returns:
            int: Position index.
        """
        if self.explicit_math:
            match = self.explicit_math.search(string)
            return match.start() if match else -1
        return position_of(string,self.begin)
        
    def split_and_create(self, string: str, parent: Element) -> Tuple[str, DefaultEquation, str]:
        """Split string and create element for align environment.

        Args:
            string (str): Input string.
            parent (Element): Parent element.

        Returns:
            Tuple[str, BeginEquationEnumElement, str]: Pre-content, element, post-content.
        """
        if self.explicit_math:
            match = self.explicit_math.search(string)
            pre, content, post = string[:match.start()], match[1], string[match.end():]
        else:
            pre,content,post = begin_end_split(string,self.begin,self.end)

        # Tikz-only: if the content is just a tikzpicture + optional \label,
        # emit a {tikz} directive instead of a {math} block.
        tikz_result = _extract_tikz_only(content)
        if tikz_result is not None:
            from .text import TikzElement, _ALL_TIKZ_LIBS
            tikz_content, raw_label, _env_name = tikz_result
            registered_label = ""
            if raw_label:
                registered_label = label_call(raw_label, LabelType.REF, owner=parent)
            return pre, TikzElement(parent, tikz_content, "", _ALL_TIKZ_LIBS, label=registered_label), post

        # Fast path: zero or one \label → no splitting needed
        if content.count("\\label") <= 1 or parent.search_class(Document).latex_numbering:
            out = DefaultEquation(content,parent,self.begin,self.end)
            out.expand([EquationLabel])
            if parent.search_class(Document).latex_numbering and out.row_environment and not out.numberable:
                labels = iter(node.label for node in out.all_childs() if isinstance(node, EquationLabel))
                for row, _ in _equation_rows(content):
                    for _ in _re.finditer(r"\\label\s*\{", row):
                        label = next(labels, None)
                        if label:
                            labels_for(out).names[label] = _handwritten_tag(row)
            out = apply_latex_protection(out)
            return pre,out,post

        # Multiple labels: split rows on \\ (LaTeX row separator) and group
        # each run of rows up-to-and-including the labeled row into its own block.
        rows = _equation_rows(content)
        blocks: list = []
        current: list = []
        for row, separator in rows:
            current.append((row, separator))
            # A spaced row break must remain between rows in the same block.
            if "\\label" in row and not separator[2:].strip():
                blocks.append(current)
                current = []
        if current:  # trailing unlabeled rows
            blocks.append(current)

        container = MultiEquationElement(parent)
        for block_rows in blocks:
            block_content = "\\begin{aligned} " + "".join(
                row + (separator if index < len(block_rows) - 1 or separator[2:].strip() else "")
                for index, (row, separator) in enumerate(block_rows)
            ) + " \\end{aligned}"
            sub_eq = DefaultEquation(block_content.strip(), container, self.begin, self.end)
            sub_eq.expand([EquationLabel])
            sub_eq = apply_latex_protection(sub_eq)
            container.children.append(sub_eq)

        return pre, container, post
       
def get_all_filters(*, latex_numbering=False) -> list:
    """Returns all equation-related filter classes/searchers.

    Returns:
        list: List of filter classes/searchers.

    Example:
        >>> filters = get_all_filters()
        >>> isinstance(filters, list)
        True
    """
    #The derivatives are 
    multiline = ["split", "multline","align","breqn","equation","displaymath","gather","flalign","alignat","eqnarray","math"]
    multiline_enum = [DefaultEquationSearcher("\\begin{"+ elem+"}","\\end{"+ elem+"}") for elem in multiline]
    multiline_no_enum = [DefaultEquationSearcher("\\begin{"+ elem+"*}","\\end{"+ elem+"*}") for elem in multiline]
    out = [DoubleDolarLatex, InlineLatex, ParenthesizedMath, DefaultEquationSearcher("\\[","\\]")]
    if latex_numbering:
        out.append(SubequationsSearcher())
    out.extend(multiline_enum)
    out.extend(multiline_no_enum)
    return out
    

















class LatexText(Element):
    """Represents LaTeX text command.

    Example:
        >>> text = LatexText("hello", None)
        >>> isinstance(text.to_string(), str)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element):
        """
        Args:
            modifiable_content (str): Content inside \\text{}.
            parent (Element): Parent element.
        """
        super().__init__(modifiable_content,parent)
        
    @staticmethod
    def position(string: str) -> int:
        match = _re.search(r"\\text(?![A-Za-z])", string)
        return match.start() if match else -1

    @staticmethod
    def split_and_create(string: str, parent: Element) -> Tuple[str, 'LatexText', str]:
        match = _re.search(r"\\text(?![A-Za-z])", string)
        pre, post = string[:match.start()], string[match.end():]
        content,post = split_on_first_brace(post)
        out = LatexText(content,parent)
        out.expand([GuardianSearcher("$"),GuardianSearcher("\\\\"),GuardianSearcher("\\text")])
        return pre,out,post

    def to_string(self) -> str:
        out = "\\text{"
        for child in self.children:
            out += child.to_string()
        out += "}"

        return out

class Cases(Element):
    """Represents LaTeX cases environment.

    Example:
        >>> cases = Cases("x & y \\\\ z & w", None)
        >>> isinstance(cases.to_string(), str)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element):
        """
        Args:
            modifiable_content (str): Content inside cases.
            parent (Element): Parent element.
        """
        super().__init__(modifiable_content,parent)
        
    @staticmethod
    def position(string: str) -> int:
        return position_of(string,"\\begin{cases}")
        
    @staticmethod
    def split_and_create(string: str, parent: Element) -> Tuple[str, 'Cases', str]:
        pre,content,post = begin_end_split(string,"\\begin{cases}","\\end{cases}")
        out = Cases(content,parent)
        out.expand([LatexText])
        out.expand([GuardianSearcher("\\\\"),GuardianSearcher("\\&"),GuardianSearcher("&")])
        
        return pre,out,post

    def to_string(self) -> str:
        out = "\\begin{cases}"
        for child in self.children:
            out += child.to_string()

        out += "\\end{cases}"
        return out
