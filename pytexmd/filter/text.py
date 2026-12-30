"""Section and theorem filter classes and utilities for pytexmd.

This module provides classes and functions for parsing and processing LaTeX sections,
theorems, references, and formatting for Markdown/MyST conversion.
"""

__all__ = [
    "Ref",
    "EqRef",
    "Proof",
    "Textbf",
    "Emph",
    "ParaElement",
    "ParaSearcher",
    "Cite",
    "get_all_filters",
    "get_number_within_equation",
    "get_theoremSearchers",
    "Textit",
    "ProofLabel",
    "TikzElement",
    "TikzSearcher",
    "InlineTikz",
]
import re
from typing import List, Tuple
from .core import *
from .splitting import *

THEOREM_TYPES = {
    "algorithm": "Algorithm",
    "axiom": "Axiom",
    "conjecture": "Conjecture",
    "corollary": "Corollary",
    "criteria": "Criteria",
    "definition": "Definition",
    "example": "Example",
    "lemma": "Lemma",
    "observation": "Observation",
    "property": "Property",
    "proposition": "Proposition",
    "proof": "Proof",
    "remark": "Remark",
    "theorem": "Theorem",
}

"""
proof_theorem_types = [
    ("theorem", "Theorem"),
    ("definition", "Definition"),
    ("remark", "Remark"),
    ("claim", "Claim"),  # <-- custom type
]
"""
for key in list(THEOREM_TYPES.keys()):
    THEOREM_TYPES[key + "s"] = THEOREM_TYPES[key]


def _render_admonition(title: str, css_class: str, body: str, fence: str, targets=()) -> str:
    """Render a non-collapsible MyST custom admonition."""
    body = body.lstrip("\n")
    name_option = ""
    if body.startswith(":name:"):
        name_option, _, body = body.partition("\n")
        body = body.lstrip("\n")
    options = f":class: pytexmd-admonition {css_class}\n"
    if name_option:
        options += name_option + "\n"
    anchors = "".join(f"({target})=\n" for target in targets)
    return (
        f"\n{anchors}{fence}{{admonition}} {title}\n"
        f"{options}\n{body.rstrip() or '<!-- -->'}\n{fence}\n"
    )


def _render_emphasis(children, marker):
    content = "".join(child.to_string() for child in children)
    # Keep display directives and their labels outside inline formatting.
    # Otherwise the closing marker can also swallow the next directive.
    blocks = re.split(r"(?m)(^(?:\([^\n]+\)=\n)*:{3,}\{math\}[^\n]*\n[\s\S]*?^:{3,}[ \t]*$)", content)
    if len(blocks) > 1:
        return "".join(part if i % 2 else _emphasize_text(part, marker)
                       for i, part in enumerate(blocks))
    return _emphasize_text(content, marker)


def _emphasize_text(content, marker):
    stripped = content.strip()
    if not stripped:
        return content
    before = content[:len(content) - len(content.lstrip())]
    after = content[len(content.rstrip()):]
    if stripped[-1] in ":;,.!?":
        tag = "strong" if marker == "**" else "em"
        return before + f"<{tag}>" + stripped + f"</{tag}>" + after
    return before + marker + stripped + marker + after


class ProofLabel(Element):
    """Element for MyST label.

    Args:
        modifiable_content (str): Content to process.
        parent (Element): Parent element.
        label_ref (str): Label reference.

    Example:
        >>> label = ProofLabel("content", None, "mylabel")
        >>> isinstance(label, ProofLabel)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element, label_ref: str):
        super().__init__(modifiable_content, parent)

        self.label_ref = label_ref.strip()
        self.target = label_call(self.label_ref, LabelType.SECTION_LIKE, owner=parent)

    @staticmethod
    def position(string: str) -> int:
        return position_of(string,"\\label")

    @staticmethod
    def split_and_create(string: str, parent: Element) -> Tuple[str, 'ProofLabel', str]:
        pre,post = split_on_next(string,"\\label")
        label_ref,post = split_on_first_brace(post)
        return pre,ProofLabel("",parent,label_ref),post

    def to_string(self) -> str:
        return "\n:name: " + self.target + "\n"

class Cref(Element):
    """Element for LaTeX \\cref and \\Cref references (cleveref package)."""

    def __init__(self, modifiable_content: str, parent: Element, label_ref: str):
        super().__init__(modifiable_content, parent)
        self.label_ref = label_ref

    @staticmethod
    def position(input: str) -> int:
        pos_lower = position_of(input, "\\cref")
        pos_upper = position_of(input, "\\Cref")
        if pos_lower == -1:
            return pos_upper
        if pos_upper == -1:
            return pos_lower
        return min(pos_lower, pos_upper)

    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, 'Cref', str]:
        pos_lower = position_of(input, "\\cref")
        pos_upper = position_of(input, "\\Cref")
        if pos_upper != -1 and (pos_lower == -1 or pos_upper < pos_lower):
            pre, post = split_on_next(input, "\\Cref")
        else:
            pre, post = split_on_next(input, "\\cref")
        label_ref, post = split_on_first_brace(post)
        return pre, Cref("", parent, label_ref), post

    def to_string(self) -> str:
        return ref_call(self.label_ref, owner=self)


class Ref(Element):
    """Element for LaTeX \\ref reference.

    Example:
        >>> ref = Ref("content", None, "mylabel")
        >>> isinstance(ref, Ref)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element, label_ref: str):
        super().__init__(modifiable_content, parent)
        
        self.label_ref = label_ref

    @staticmethod
    def position(input: str) -> int:
        return position_of(input,"\\ref")

    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, 'Ref', str]:
        pre,post = split_on_next(input,"\\ref")
        label_ref,post = split_on_first_brace(post)
        return pre,Ref("",parent,label_ref),post

    def to_string(self) -> str:
        return ref_call(self.label_ref, owner=self)

class EqRef(Element):
    """Element for LaTeX \\eqref reference.

    Example:
        >>> eqref = EqRef("content", None, "eq1")
        >>> isinstance(eqref, EqRef)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element, label_ref: str):
        super().__init__(modifiable_content, parent)
        
        self.label_ref = ref_call(label_ref)
    @staticmethod
    def position(input: str) -> int:
        return position_of(input,"\\eqref")

    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, 'Ref', str]:
        pre,post = split_on_next(input,"\\eqref")
        label_ref,post = split_on_first_brace(post)
        from .extended import Reference
        return pre, Reference(parent, [label_ref], kind="eqref"), post

    def to_string(self) -> str:
        return "[](#"+self.label_ref+")"

class Proof(Element):
    """Element for LaTeX proof environment.

    Example:
        >>> proof = Proof("content", None)
        >>> isinstance(proof, Proof)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element):
        modifiable_content = modifiable_content.lstrip()
        
        """self.name = "Proof"
        if not split_rename(modifiable_content) is None:
            self.name,modifiable_content = split_rename(modifiable_content) 
        self.name += "."
        """
        super().__init__(modifiable_content,parent)
        
    @staticmethod
    def position(input: str) -> int:
        if "\\begin{proof}" in input:
            return position_of(input,"\\begin{proof}")
        else:
            return -1
        
    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, 'Proof', str]:
        pre,content,post = begin_end_split(input,"\\begin{proof}","\\end{proof}")
        content = content.strip()
        if content == "":
            return pre,Undefined("",parent),post
        
        out = Proof("",parent)
        out.children = []
        if content.startswith("["):
            # Extract title from the content
            title, content = split_on_first_brace(content,"[", "]")
            out.children.append(Undefined(title.strip(),out))
        else:
            out.children.append(Undefined("",out))

        content = content.strip()

        if content.startswith("\\label"):
            label_ref,content = split_on_first_brace(content[len("\\label"):])
            content = content.strip()
            label = ProofLabel("",out,label_ref.strip())
            out.children.append(label)
        
        out.children.append(Undefined("\n"+content,out))
        
        
        return pre,out,post

    def to_string(self) -> str:
        colons = ":" * max(3, self._max_child_colon_count + 1)
        out = ""
        for child in self.children:
            out += child.to_string()
        title, _, body = out.rstrip().partition("\n")
        full_title = "Proof" + (" " + title.strip() if title.strip() else "")
        return _render_admonition(full_title, "proof", body, colons)

    def _after_finish_up(self) -> None:
        own_count = max(3, self._max_child_colon_count + 1)
        if self.parent is not None:
            self.parent._propagate_colon_count(own_count)

    
class Textbf(Element):
    """Element for LaTeX \\textbf command.

    Example:
        >>> bold = Textbf("content", None)
        >>> isinstance(bold, Textbf)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element):
        super().__init__(modifiable_content,parent)

    @staticmethod
    def position(input: str) -> int:
        return position_of(input,"\\textbf")

    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, 'Textbf', str]:
        pre,post = split_on_next(input,"\\textbf")
        name,post = split_on_first_brace(post)
        return pre,Textbf(name,parent),post

    def to_string(self) -> str:
        return _render_emphasis(self.children, "**")

class Cite(Element):
    """Element for LaTeX \\cite command.

    Example:
        >>> cite = Cite("content", None, ["ref1", "ref2"])
        >>> isinstance(cite, Cite)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element, citations: list[str], rename:str):
        super().__init__(modifiable_content,parent)
        self.citations = citations
        self.rename = rename
    
    @staticmethod
    def position(input: str) -> int:
        return position_of(input,"\\cite")

    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, 'Cite', str]:
        pre,post = split_on_next(input,"\\cite")
        post = post.strip()
        if post.startswith("["):
            # Extract title from the content
            rename, post = split_on_first_brace(post,"[", "]")
            rename = rename.strip()
        else:
            rename = ""
        name,post = split_on_first_brace(post)
        tmp = ""
        for elem in name.split(" "):
            tmp += elem
        citations = tmp.split(",")
        return pre,Cite("",parent,citations,rename),post

    def to_string(self) -> str:
        keys = ",".join(elem.strip() for elem in self.citations)
        if self.rename:
            return f"{{cite}}`{self.rename.strip()} <{keys}>`"
        return f"{{cite}}`{keys}`"


class Emph(Element):
    """Element for LaTeX \\emph command.

    Example:
        >>> emph = Emph("content", None)
        >>> isinstance(emph, Emph)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element):
        super().__init__(modifiable_content,parent)

    @staticmethod
    def position(input: str) -> int:
        return position_of(input,"\\emph")

    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, 'Emph', str]:
        pre,post = split_on_next(input,"\\emph")
        name,post = split_on_first_brace(post)
        return pre,Emph(name,parent),post

    def to_string(self) -> str:
        return _render_emphasis(self.children, "*")
    

class Textit(Element):
    """Element for LaTeX \\textit command.

    Example:
        >>> textit = Textit("content", None)
        >>> isinstance(textit, Textit)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element):
        super().__init__(modifiable_content,parent)

    @staticmethod
    def position(input: str) -> int:
        return position_of(input,"\\textit")

    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, 'Emph', str]:
        pre,post = split_on_next(input,"\\textit")
        name,post = split_on_first_brace(post)
        return pre,Emph(name,parent),post

    def to_string(self) -> str:
        return _render_emphasis(self.children, "*")
    
    
class ParaElement(Element):
    """Element for LaTeX \\para command.

    Renders as a non-collapsible MyST custom admonition.

    Example:
        >>> para = ParaElement(None)
        >>> isinstance(para, ParaElement)
        True
    """
    def __init__(self, parent: Element):
        super().__init__("", parent)
        self.admonition_class = "paragraph"
        self.number = ""
        self.body_labels = []

    def to_string(self) -> str:
        """Convert to a MyST custom paragraph admonition.

        Uses as many colons as needed so that any nested directives (e.g.
        :::{math}) are properly fenced inside the outer directive.

        Returns:
            str: MyST paragraph block.
        """
        colons = ":" * max(3, self._max_child_colon_count + 1)
        out = ""
        for child in self.children:
            out += child.to_string()
        _, _, body = out.rstrip().partition("\n")
        if not out.strip():
            return self.number + "\n\n" if self.number else ""
        title = f"Paragraph {self.number}" if self.number else "Paragraph"
        return _render_admonition(title, self.admonition_class, body, colons, self.body_labels)

    def _after_finish_up(self) -> None:
        own_count = max(3, self._max_child_colon_count + 1)
        if self.parent is not None:
            self.parent._propagate_colon_count(own_count)


class ParaSearcher(Searcher):
    """Searcher for LaTeX \\para command.

    Finds \\para and creates ParaElement blocks, handled like TheoremElement types.
    Content is captured until the next \\para or any theorem environment.

    Args:
        extra_env_names (list[str] | None): Additional theorem environment names
            (e.g. from custom \\newtheorem declarations) that also stop content capture.

    Example:
        >>> searcher = ParaSearcher()
        >>> isinstance(searcher, ParaSearcher)
        True
    """

    def __init__(self, extra_env_names: list = None):
        super().__init__()
        self._stop_envs: list[str] = list(THEOREM_TYPES.keys())
        if extra_env_names:
            for name in extra_env_names:
                if name not in self._stop_envs:
                    self._stop_envs.append(name)

    def position(self, input: str) -> int:
        return position_of(input, "\\para")

    def split_and_create(self, input: str, parent: Element) -> Tuple[str, 'ParaElement', str]:
        pre, post = split_on_next(input, "\\para")

        # Find the earliest stop point: next \para or any theorem \begin{...}
        stop_pos = position_of(post, "\\para")
        for env_name in self._stop_envs:
            p = position_of(post, "\\begin{" + env_name + "}")
            if p != -1 and (stop_pos == -1 or p < stop_pos):
                stop_pos = p

        if stop_pos != -1:
            content = post[:stop_pos]
            remaining = post[stop_pos:]
        else:
            content = post
            remaining = ""

        content = content.strip()
        if content == "":
            return pre, ParaElement(parent), remaining

        out = ParaElement(parent)
        out.children = []
        out.children.append(Undefined("", out))  # empty title placeholder

        if content.startswith("\\label"):
            label_ref, content = split_on_first_brace(content[len("\\label"):])
            content = content.strip()
            label = ProofLabel("", out, label_ref.strip())
            out.children.append(label)

        out.children.append(Undefined("\n" + content, out))

        return pre, out, remaining


class TheoremElement(Element):
    """Element for LaTeX theorem environments.

    Example:
        >>> thm = TheoremElement("content", None, "Theorem", "theorem", ["section"])
        >>> isinstance(thm, TheoremElement)
        True
    """
    def __init__(self, parent: Element, display_name: str, theorem_env_name: str, enum_parent_class):
        super().__init__("",parent)
        self.display_name = display_name
        self.counter = None
        self.number = ""
        self.body_labels = []
        type_name = display_name.lower().replace(" ", "_")
        self.admonition_class = re.sub(r"[^a-z0-9_-]+", "-", type_name).strip("-")
        
    def to_string(self) -> str:
        """Convert to Markdown theorem block.

        Returns:
            str: Markdown theorem block.
        """
        colons = ":" * max(3, self._max_child_colon_count + 1)
        out = ""
        for child in self.children:
            out += child.to_string()
        title, _, content = out.rstrip().partition("\n")
        full_title = " ".join(part for part in (self.display_name, self.number, title.strip()) if part)
        return _render_admonition(full_title, self.admonition_class, content, colons, self.body_labels)

    def _after_finish_up(self) -> None:
        own_count = max(3, self._max_child_colon_count + 1)
        if self.parent is not None:
            self.parent._propagate_colon_count(own_count)


class TheoremSearcher(Searcher):
    """Searcher for LaTeX theorem environments.

    Example:
        >>> searcher = TheoremSearcher("theorem", ["section"], "Theorem")
        >>> isinstance(searcher, TheoremSearcher)
        True
    """
    def __init__(self, theorem_env_name: str, enum_parent_class, display_name: str):
        self.display_name = display_name
        self.theorem_env_name = theorem_env_name
        self.enum_parent_class = enum_parent_class
        self.counter = theorem_env_name
    
    def position(self, input: str) -> int:
        return position_of(input,"\\begin{" + self.theorem_env_name + "}")
            
    def split_and_create(self, input: str, parent: Element) -> Tuple[str, TheoremElement, str]:
        pre,content,post = begin_end_split(input,"\\begin{"+self.theorem_env_name+"}","\\end{"+self.theorem_env_name+"}")
        #strip only " "
        content = content.strip()
        out = TheoremElement(parent,self.display_name,self.theorem_env_name,self.enum_parent_class)
        out.counter = self.counter
        out.children = []
        if content.startswith("["):
            # Extract title from the content
            title, content = split_on_first_brace(content,"[", "]")
            out.children.append(Undefined(title.strip(),out))
        else:
            out.children.append(Undefined("",out))

        content = content.strip()

        if content.startswith("\\label"):
            label_ref,content = split_on_first_brace(content[len("\\label"):])
            content = content.strip()
            label = ProofLabel("",out,label_ref.strip())
            out.children.append(label)
        
        out.children.append(Undefined("\n"+content,out))
        
        
        return pre,out,post

def get_theoremSearchers(input: str) -> list:
    """Extract theorem searchers from LaTeX preamble.

    Args:
        input (str): LaTeX preamble string.

    Returns:
        list: List of TheoremSearcher instances.

    Example:
        >>> result = get_theoremSearchers(r"\\newtheorem{theorem}{Theorem}")
        >>> isinstance(result, list)
        True
    """
    from .extended import argument, optional
    from .tables import split_top_level

    used_environments = set(re.findall(r"\\begin\{([A-Za-z]+\*?)\}", input))
    declarations = {}
    pattern = re.compile(r"\\(newtheorem|declaretheorem)(?![A-Za-z@])")
    for match in pattern.finditer(input):
        post = input[match.end():].lstrip()
        if match[1] == "declaretheorem":
            try:
                options, post = optional(post)
                if not post.lstrip().startswith("{"):
                    continue
                names, post = argument(post)
                extra, post = optional(post)
            except ValueError:
                continue
            display = shared = within = ""
            starred = False
            for option in split_top_level(options + "," + extra, ","):
                key, _, value = option.partition("=")
                key, value = key.strip(), value.strip()
                if value.startswith("{"):
                    try:
                        value, remainder = argument(value)
                        if remainder.strip():
                            continue
                    except ValueError:
                        continue
                if key in ("name", "title", "heading"):
                    display = value
                elif key in ("numberwithin", "within", "parent"):
                    within, shared = value, ""
                elif key in ("numberlike", "sibling", "sharenumber"):
                    shared, within = value, ""
                elif key in ("unnumbered", "starred") or (key == "numbered" and value == "no"):
                    starred = True
                elif key == "numbered" and value in ("", "yes"):
                    starred = False
            for name in names.split(","):
                name = name.strip()
                if name:
                    declarations[name] = (display or name.capitalize(), shared, within, starred)
            continue
        starred = post.startswith("*")
        if starred:
            post = post[1:].lstrip()
        if not post.startswith("{"):
            continue
        try:
            name, post = argument(post)
            shared, post = optional(post)
            if not post.lstrip().startswith("{"):
                continue
            display, post = argument(post)
            within, post = optional(post)
        except ValueError:
            continue
        declarations[name] = (display, shared, within, starred)

    searchers = []
    for name, (display, shared, within, starred) in declarations.items():
        searcher = TheoremSearcher(name, within or None, display)
        counter = shared or name
        seen = {name}
        while counter in declarations and counter not in seen and declarations[counter][1]:
            seen.add(counter)
            counter = declarations[counter][1]
        searcher.counter = None if starred else counter
        searchers.append(searcher)
    names = {**THEOREM_TYPES, "exercise": "Exercise", "thm": "Theorem"}
    for name in sorted(used_environments - declarations.keys() - {"proof"}):
        if name == "algorithm" and re.search(r"\\usepackage(?:\[[^]]*\])?\{(?:[^{}]*,)?algorithm(?:,|\})", input):
            continue
        display = names.get(name.rstrip("*"))
        if display:
            searcher = TheoremSearcher(name, None, display)
            # An undeclared or starred environment has no verified counter.
            searcher.counter = None
            searchers.append(searcher)
    return searchers

def get_number_within_equation(input: str) -> str:
    """Extract equation numbering context from LaTeX string.

    Args:
        input (str): LaTeX string.

    Returns:
        str: Numbering context or "document".

    Example:
        >>> get_number_within_equation("abc\\numberwithin{equation}{section}")
        'section'
    """
    input = input.split("\\numberwithin{equation}")
    if len(input) == 1:
        return "document" 
    out,_ = split_on_first_brace(input[1])
    return out

# Basic TikZ libraries loaded globally via tikz_tikzlibraries in conf.py.
# "cd" is intentionally excluded — it is part of the tikz-cd *package*,
# not a TikZ library, and is loaded via tikz_latex_preamble instead.
_ALL_TIKZ_LIBS: list = [
    "arrows",
    "arrows.meta",
    "calc",
    "positioning",
    "matrix",
    "fit",
    "quotes",
]

class TikzElement(Element):
    """Element for LaTeX tikzpicture environment.

    Converts to a ``{tikz}`` MyST directive for use with sphinxcontrib-tikz.

    Example:
        >>> tikz = TikzElement(None, "\\draw (0,0) -- (1,1);", "", [])
        >>> isinstance(tikz, TikzElement)
        True
    """

    def __init__(self, parent: Element, content: str, caption: str, libs: list, label: str = ""):
        super().__init__("", parent)
        self._tikz_content = content
        self._caption = caption
        self._libs = libs
        self._label = label

    def to_string(self) -> str:
        # Emit a MyST target label above the directive when a label is set.
        # sphinxcontrib-tikz does not support the :name: option, so we use
        # the standard MyST (label)= syntax instead.
        out = ""
        if self._label:
            out += "\n(" + self._label + ")="
        fence = "```"
        directive = fence + "{tikz}"
        if self._caption:
            directive += " " + self._caption
        out += "\n" + directive + "\n"
        if self._libs:
            out += ":libs: " + ", ".join(self._libs) + "\n"
        out += "\n" + self._tikz_content.strip() + "\n"
        out += fence + "\n"
        return out


class TikzSearcher(Searcher):
    """Searcher for LaTeX tikzpicture environments.

    Finds ``\\begin{tikzpicture}...\\end{tikzpicture}`` blocks and converts
    them to ``{tikz}`` MyST directives (sphinxcontrib-tikz).

    Example:
        >>> searcher = TikzSearcher()
        >>> isinstance(searcher, TikzSearcher)
        True
    """

    def position(self, input: str) -> int:
        return position_of(input, "\\begin{tikzpicture}")

    def split_and_create(self, input: str, parent: Element) -> Tuple[str, Element, str]:
        pre, content, post = begin_end_split(
            input, "\\begin{tikzpicture}", "\\end{tikzpicture}"
        )

        caption = ""

        content = content.strip()
        if not content:
            return pre, Undefined("", parent), post

        return pre, TikzElement(parent, content, caption, _ALL_TIKZ_LIBS), post


class InlineTikz(Element):
    """Element for LaTeX ``\\tikz{...}`` inline command.

    Converts to an inline ``{tikz}`` role for sphinxcontrib-tikz.

    Example:
        >>> t = InlineTikz("", None)
        >>> isinstance(t, InlineTikz)
        True
    """

    def __init__(self, modifiable_content: str, parent: Element):
        super().__init__(modifiable_content, parent)

    @staticmethod
    def position(input: str) -> int:
        return position_of(input, "\\tikz")

    @staticmethod
    def split_and_create(input: str, parent: Element) -> Tuple[str, Element, str]:
        pre, post = split_on_next(input, "\\tikz")
        # \tikz may be followed by optional [options] then {content} or ; terminated
        post = post.lstrip()
        options = ""
        if post.startswith("["):
            options, post = split_on_first_brace(post, "[", "]")
        if post.lstrip().startswith("{"):
            content, post = split_on_first_brace(post.lstrip())
        else:
            # Semicolon-terminated single command: \tikz \draw ...;
            idx = post.find(";")
            if idx != -1:
                content = post[: idx + 1]
                post = post[idx + 1 :]
            else:
                content = post
                post = ""
        return pre, InlineTikz(content, parent), post

    def to_string(self) -> str:
        out = ""
        for child in self.children:
            out += child.to_string()
        # Emit as an inline tikz role
        return "{tikz}`" + out.strip() + "`"


def get_all_filters() -> list:
    """Returns all section-related filter classes/searchers.

    Returns:
        list: List of filter classes/searchers.

    Example:
        >>> filters = get_all_filters()
        >>> isinstance(filters, list)
        True
    """
    return [TikzSearcher(), Emph, Textbf, Textit, Ref, EqRef, Cite]
