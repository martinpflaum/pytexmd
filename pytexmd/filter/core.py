"""Core filter classes and utilities for pytexmd.

This module provides the main classes and functions for parsing and processing LaTeX content,
including tree elements, searchers, and helpers for Markdown/MyST conversion.
"""

__all__ = [
    "Element",
    "Document",
    "Undefined",
    "RawText",
    "JunkSearcher",
    "ReplaceSearcher",
    "GuardianSearcher",
    "OneArgumentJunkSearcher",
    "OneArgumentCommandSearcher",
    "find_nearest_classes",
    "has_value_equal",
    "get_number_within_equation",
    "Searcher",
    "BeginEndSearcher",
    "SectionLikeSearcher",
    "SectionLike",
    "label_call",
    "ref_call",
    "LabelType",
    "BackMatter",
]

from enum import Enum
import os
import re



class LabelType(Enum):
    FLOAT = "float"
    REF = "ref"
    NUMREF = "numref"
    SECTION_LIKE = "section_like"
    DOC = "doc"
    EQ = "eq"
    ENUMERATION_ITEM = "enumeration_item"

LABEL_TYPE_TO_STR_FUNCS = {
    LabelType.FLOAT: lambda label_name, rename: f"[{rename}](#{label_name})",
    LabelType.REF: lambda label_name,rename: "{ref}"+f"`{label_name}`",
    LabelType.NUMREF: lambda label_name,rename: "{numref}"+f"`{label_name}`",
    LabelType.SECTION_LIKE: lambda label_name, rename: (
        f"[{rename}](#{label_name})" if rename else f"{{ref}}`{label_name}`"
    ),
    LabelType.DOC: lambda label_name,rename: "{doc}"+f"`{label_name}`",
    LabelType.EQ: lambda label_name,rename: (
        f"[({rename})](#{label_name})" if rename else f"[equation](#{label_name})"
    ),
    LabelType.NUMREF: lambda label_name,rename: "{numref}"+f"`{label_name}`",
    LabelType.ENUMERATION_ITEM: lambda label_name, rename: (
        f"[{rename}](#{label_name})" if rename else f"{{ref}}`{label_name}`"
    ),
}
class LabelRegistry:
    def __init__(self):
        self.types = {}
        self.names = {}
        self.used = []
        self.targets = {}
        self.folded_targets = set()


_LEGACY_LABELS = LabelRegistry()
LABEL_TO_LABEL_TYPE = _LEGACY_LABELS.types
LABEL_TO_RENAME = _LEGACY_LABELS.names
USED_LABELS = _LEGACY_LABELS.used

SECTION_LIKE_COMMANDS = [
    "\\part",
    "\\chapter",
    "\\section",
    "\\subsection",
    "\\subsubsection",
    "\\paragraph",
    "\\subparagraph"
]

SECTION_LIKE_COMMANDS_TO_BEGIN = {
    "\\part": "# ",
    "\\chapter": "# ",
    "\\section": "## ",
    "\\subsection": "### ",
    "\\subsubsection": "#### ",
    "\\paragraph": "##### ",
    "\\subparagraph": "###### ",
    "\\part*": "```{rubric} ",
    "\\chapter*": "```{rubric} ",
    "\\section*": "```{rubric} ",
    "\\subsection*": "```{rubric} ",
    "\\subsubsection*": "```{rubric} ",
    "\\paragraph*": "```{rubric} ",
    "\\subparagraph*": "```{rubric} ",
}

SECTION_LIKE_COMMANDS_TO_END = {
    "\\part": "",
    "\\chapter": "",
    "\\section": "",
    "\\subsection": "",
    "\\subsubsection": "",
    "\\paragraph": "",
    "\\subparagraph": "",
    "\\part*": "\n```",
    "\\chapter*": "\n```",
    "\\section*": "\n```",
    "\\subsection*": "\n```",
    "\\subsubsection*": "\n```",
    "\\paragraph*": "\n```",
    "\\subparagraph*": "\n```",
}
SEC_DEF_SPLITTER = "XXSEC_DEF_SPLITTERXX"
SEC_PREFIX_BEGIN = "XXSEC_PREFIX_BEGINXX"
SEC_PREFIX_END = "XXSEC_PREFIX_ENDXX"
MATTER_CAPTIONS = {"frontmatter": "Front Matter", "mainmatter": "Main Matter",
                   "appendix": "Appendices", "backmatter": "Back Matter"}
MATTER_MARKER = r"<!-- pytexmd-matter:(\w+) -->"


def raw_label_func(label:str,idx:int)->str:
    if idx == 0:
        return label + "_0"
    else:
        return label + "_" + str(idx)
    
def labels_for(owner=None):
    document = owner.search_class(Document) if owner is not None else None
    return document.label_registry if document is not None and document.label_registry else _LEGACY_LABELS


def label_call(org: str, label_type: LabelType, rename: str = "", *, owner=None) -> str:
    labels = labels_for(owner)
    if not labels.types:
        labels.targets.clear()
        labels.folded_targets.clear()
    index = 0
    while raw_label_func(org, index).casefold() in labels.folded_targets:
        index += 1
    label = raw_label_func(org, index)
    labels.used.append(label)
    labels.types[label] = label_type
    labels.names[label] = rename
    labels.targets.setdefault(org, []).append(label)
    labels.folded_targets.add(label.casefold())
    return label


def lookup_label(org, owner=None):
    labels = labels_for(owner)
    for target in reversed(labels.targets.get(org, [])):
        if target in labels.types:
            return target
    index = 0
    while raw_label_func(org, index) in labels.types:
        index += 1
    return raw_label_func(org, index - 1) if index else None


def ref_call(org: str, *, owner=None, equation_parentheses=True) -> str:
    label = lookup_label(org, owner)
    if label is None:
        document = owner.search_class(Document) if owner is not None else None
        external = getattr(document, "external_labels", {}).get(org)
        if external:
            import html
            number, url = external
            text = html.escape(number)
            return f"[{text}](<{url}>)" if url else text
        from ..audit import record
        record("reference", org)
        print(f"WARNING: unresolved LaTeX reference: {org}")
        return f"[unresolved: {org}]"
    labels = labels_for(owner)
    if labels.types[label] == LabelType.EQ and not equation_parentheses and labels.names[label]:
        return f"[{labels.names[label]}](#{label})"
    return LABEL_TYPE_TO_STR_FUNCS[labels.types[label]](label, labels.names[label])
        
from typing import List, Optional, Tuple, Union, Callable,NamedTuple
from . import splitting
from .search import SearchPlan

call_num = 0

class SectionStructure():
    def __init__(self,name:str,content: str="",children:List["SectionStructure"]=[]):
        self.name = name
        self.content = content
        self.children = children


class Element():
    """Base class for LaTeX tree elements.

    Attributes:
        children (List[Element] | None): Child elements.
        _modifiable_content (str): Content to be processed.
        parent (Element | None): Parent element.

    Example:
        >>> elem = Element("some content", None)
        >>> elem._modifiable_content
        'some content'
    """

    def __init__(self, modifiable_content: str, parent: Optional["Element"]):
        """Initialize an Element.

        Args:
            modifiable_content (str): Content to be processed.
            parent (Optional[Element]): Parent element.

        Example:
            >>> e = Element("abc", None)
            >>> e.parent is None
            True
        """
        self.children:List[Element]|None = None
        self._modifiable_content:str = ""
        self.parent:Element|None = None
        self._modifiable_content = modifiable_content
        self.parent = parent
        self._max_child_colon_count: int = 0

    def hasattr(self, string: str) -> bool:
        """Check if the element has a given attribute.

        Args:
            string (str): Attribute name.

        Returns:
            bool: True if attribute exists, False otherwise.

        Example:
            >>> class Dummy(Element): pass
            >>> d = Dummy("x", None)
            >>> d.hasattr("_modifiable_content")
            True
        """
        try:
            object.__getattribute__(self,string)
            return True
        except AttributeError:
            return False

    def search_attribute_holder(self, string: str) -> Optional["Element"]:
        """Find the nearest ancestor with the given attribute.

        Args:
            string (str): Attribute name.

        Returns:
            Optional[Element]: Element holding the attribute, or None.

        Example:
            >>> class Dummy(Element): pass
            >>> d = Dummy("x", None)
            >>> d.search_attribute_holder("_modifiable_content") is d
            True
        """
        try:
            object.__getattribute__(self, string)
            return self
        except AttributeError:
            if self.parent is None:
                return None
            else:
                return self.parent.search_attribute_holder(string)

    def all_childs(self) -> List["Element"]:
        """Recursively collect all child elements.

        Returns:
            List[Element]: List of all child elements including self.

        Example:
            >>> e = Element("abc", None)
            >>> e.all_childs()[0] is e
            True
        """
        out = [self]
        if self.children is None:
            return out
        else:
            for child in self.children:
                out.extend(child.all_childs())
            return out

    def search_on_func(self, function: Callable[["Element"], bool]) -> Optional["Element"]:
        """Search ancestors using a predicate function.

        Args:
            function (Callable[[Element], bool]): Predicate function.

        Returns:
            Optional[Element]: First matching ancestor or None.

        Example:
            >>> e = Element("abc", None)
            >>> e.search_on_func(lambda x: True) is e
            True
        """
        if function(self):
            return self
        else:
            if self.parent is None:
                return None
            else:
                return self.parent.search_on_func(function)

    def search_class(self, searcher: type) -> Optional["Element"]:
        """Search ancestors for a specific class type.

        Args:
            searcher (type): Class type to search for.

        Returns:
            Optional[Element]: First matching ancestor or None.

        Example:
            >>> class Dummy(Element): pass
            >>> d = Dummy("x", None)
            >>> d.search_class(Dummy) is d
            True
        """
        if self.parent is None:
            if isinstance(self,searcher):
                return self
            else:
                return None
        else:
            if isinstance(self,searcher):
                return self
            else:
                return self.parent.search_class(searcher) 
    
    def search_up_on_func(self, function: Callable[["Element"], bool]) -> Optional["Element"]:
        """Search upwards in the tree for an element matching a predicate.

        Args:
            function (Callable[[Element], bool]): Predicate function.

        Returns:
            Optional[Element]: First matching element or None.

        Example:
            >>> class Dummy(Element): pass
            >>> d = Dummy("x", None)
            >>> d.search_up_on_func(lambda x: True) is d
            True
        """
        """
        if you are calling this function while the caller is not a child
        of his parent this will throw an error

        - during split_and_create the object will never be a child
        of his parent until it this function is finished!
        """
        if function(self):
            return self
        root = self.search_class(Document)
        all_childs = root.all_childs()
        split_on = -1
        for k,elem in enumerate(all_childs):
            if elem == self:
                split_on = k
                break
        #if split_on == -1:
        #    raise RuntimeError("FATAL ERROR couldn t find own class in roots all_childs " + str(self.__class__))
        all_childs = all_childs[:split_on]

        all_childs = all_childs[::-1]
        for elem in all_childs:
            if function(elem):
                return elem
        return None

    def __getattr__(self, name: str):
        """Get attribute from parent if not found in self.

        Args:
            name (str): Attribute name.

        Returns:
            Any: Attribute value or None.

        Example:
            >>> class Dummy(Element): pass
            >>> d = Dummy("x", None)
            >>> d.__getattr__("notfound") is None
            True
        """
        if self.parent is None:
            return None
            #raise AttributeError("No parent in the latex tree has the attribute " + name)
        else:
            return self.parent.__getattr__(name)

    def _propagate_colon_count(self, count: int) -> None:
        """Propagate a directive colon-depth upward through the tree.

        Called by child elements after _finish_up so every ancestor knows the
        maximum colon count used by any descendant directive.  Nodes that
        produce their own fenced directives (e.g. ParaElement) read
        ``_max_child_colon_count`` in ``to_string`` to decide how many colons
        to use for their own fence.

        Args:
            count (int): Colon count reported by the calling child.
        """
        if count > self._max_child_colon_count:
            self._max_child_colon_count = count
        if self.parent is not None:
            self.parent._propagate_colon_count(count)

    def _after_finish_up(self) -> None:
        """Hook called at the end of ``_finish_up`` once all children are done.

        Override in subclasses that produce fenced directives (``:::``) to
        report their colon count to their parent via
        ``self.parent._propagate_colon_count(n)``.
        """
        pass
    
    def _finish_up(self) -> None:
        """Finalize the element by wrapping modifiable content in RawText.

        Example:
            >>> e = Element("abc", None)
            >>> e._finish_up()
            >>> isinstance(e.children[0], RawText)
            True
        """
        if self._modifiable_content != "":
            if self.children is None:
                self.children = []
            self.children.append(RawText(self._modifiable_content,self))
            self._modifiable_content = ""

        if self.children is None:
            self.children = [RawText(self._modifiable_content,self)]
                #print(type(self))
                #raise RuntimeError("something went wrong children is not none but _modifiable_content != \"")
        else:
            for child in self.children:
                child._finish_up()
        self._after_finish_up()

    def expand(self, all_classes: Union[List["Element"], SearchPlan], *, cache_misses: bool = False) -> None:
        """Expand the element tree by processing children.

        Args:
            all_classes (List[Element]): List of element classes.
            cache_misses: Reuse failed searches within this pass only. Enable
                only when search positions depend solely on the input string.

        Example:
            >>> class Dummy(Element): pass
            >>> e = Element("abc", None)
            >>> e.expand([Dummy])
        """
        global call_num
        misses = set() if cache_misses else None
        while True:
            call_num = call_num + 1

            if call_num % 100==0:
                print(".",end='')
        
            if call_num % 2000==0:
                print("\nnumber of expand calls ",call_num," ")
                
            if not self._process_children(all_classes, misses):
                break


    def _process_children(self, all_classes: Union[List["Element"], SearchPlan], misses=None) -> bool:
        """Process children and update tree.

        Args:
            all_classes (List[Element]): List of element classes.

        Returns:
            bool: True if any child was updated, False otherwise.

        Example:
            >>> class Dummy(Element): pass
            >>> e = Element("abc", None)
            >>> e._process_children([Dummy])
            True
        """
        """
        #NOTE DO NOT OVERWRITE!!
        
        this function will return True if one child (or grant...grant child) has been updated
        """
        if self._modifiable_content != "":
            if misses is not None and self.children is None and self._modifiable_content in misses:
                return False
            if self.children is None:
                self.children = []

            cursor = (all_classes.cursor(self._modifiable_content)
                      if isinstance(all_classes, SearchPlan) else None)
            while self._modifiable_content != "":
                if cursor is None:
                    matches = find_nearest_classes(self._modifiable_content, all_classes)
                    selected = matches[0] if matches else None
                else:
                    selected = cursor.next_rule(self._modifiable_content)
                if selected is None:
                    if misses is not None:
                        misses.add(self._modifiable_content)
                    if self.children == []:
                        self.children = None
                        return False
                    element = Undefined(self._modifiable_content,self)
                    self.children.append(element)
                    self._modifiable_content = ""
                else:
                    undefined_string,element,self._modifiable_content = selected.split_and_create(self._modifiable_content,self)
                    
                    self.children.append(Undefined(undefined_string,self))
                    self.children.append(element)
            return True
        else:
            if self.children is None:
                return False
            out = False
            for child in self.children:
                if child._process_children(all_classes, misses):
                    out = True
            return out

    def to_string(self) -> str:
        """Output Markdown/MyST string.

        Returns:
            str: Markdown/MyST representation.

        Example:
            >>> class Dummy(Element):
            ...     def to_string(self): return "dummy"
            >>> Dummy("abc", None).to_string()
            'dummy'
        """
        raise NotImplementedError("no function to_string found")
    

class StructureMaker(Element):
    def __init__(self, modifiable_content, parent):
        super().__init__(modifiable_content, parent)

    def get_content(self)->str:
        out = ""
        for child in self.children:
            if not isinstance(child, StructureMaker):
                out += child.to_string()
            elif len(child.get_structures()) == 0:
                out += child.to_string()
                
        return out
    
    def get_structures(self) -> List[SectionStructure]:
        raise NotImplementedError("no function get_structures found")
    
def get_number_within_equation(string: str) -> str:
    """Extract equation numbering context from LaTeX string.

    Args:
        string (str): LaTeX string.

    Returns:
        str: Numbering context or "document".

    Example:
        >>> get_number_within_equation("abc\\numberwithin{equation}{section}")
        'section'
    """
    string = string.split("\\numberwithin{equation}")
    if len(string) == 1:
        return "document" 
    out,_ = splitting.split_on_first_brace(string[1])
    return out

def has_value_equal(instance: Element, attribute_name: str, value) -> bool:
    """Check if an element's attribute equals a value.

    Args:
        instance (Element): Element instance.
        attribute_name (str): Attribute name.
        value: Value to compare.

    Returns:
        bool: True if attribute equals value, False otherwise.

    Example:
        >>> class Dummy(Element): pass
        >>> d = Dummy("x", None)
        >>> d.section_number = 5
        >>> has_value_equal(d, "section_number", 5)
        True
    """
    if instance.hasattr(attribute_name):
        return (object.__getattribute__(instance,attribute_name)==value)
    else:
        return False

def find_nearest_classes(string: str, all_classes: List[Element]) -> List[Element]:
    """Find nearest matching element classes in a string.

    Args:
        string (str): Input string.
        all_classes (List[Element]): List of element classes.

    Returns:
        List[Element]: List of nearest matching classes.

    Example:
        >>> class Dummy:
        ...     @staticmethod
        ...     def position(s): return s.find("x")
        >>> find_nearest_classes("abcxdef", [Dummy])
        [Dummy]
    """
    min_distance = len(string) + 1
    out = []
    for elem in all_classes:
        dist = elem.position(string)
        if dist == -1:
            continue
        else:
            if dist == min_distance:
                out.append(elem)
            if dist <= min_distance:
                min_distance = dist
                out = [elem]
        
    if out != []:
        for elem in out:
            try:
                if hasattr(elem, 'prio_elem'):
                    return [elem]
            except AttributeError:
                pass
    return out


class Searcher():
    """Base class for searchers to find LaTeX constructs.

    Example:
        >>> class DummySearcher(Searcher):
        ...     def position(self, s): return s.find("x")
        ...     def split_and_create(self, s, p): return "", Element("x", p), ""
        >>> ds = DummySearcher()
        >>> ds.position("abcxdef")
        3
    """
    def __init__(self):
        super().__init__()
    
    def position(self, string: str) -> int:
        """Find position of construct in string.

        Args:
            string (str): Input string.
        
        Returns:
            int: Position index, or -1 if not found.
        """
        raise NotImplementedError("no function position found")
    
    def split_and_create(self, string: str, parent: Element) -> Tuple[str, Element, str]:
        """Split string and create element for construct.

        Args:
            string (str): Input string.
            parent (Element): Parent element.

        Returns:
            Tuple[str, Element, str]: Pre-content, created element, post-content.
        """
        raise NotImplementedError("no function split_and_create found")
    
class BeginEndSearcher(Searcher):
    """Searcher for LaTeX environments with \begin and \end.

    Attributes:
        name (str): Environment name.
        save_split (bool): Whether to save the split command.

    Example:
        >>> searcher = BeginEndSearcher("itemize")
        >>> searcher.name
        'itemize'
    """
    def __init__(self, command_name: str, element_type:type, save_split: bool = True):
        """
        Args:
            name (str): Environment name.
            save_split (bool, optional): Whether to save the split command. Defaults to True.
        """
        super().__init__()
        self.command_name = command_name
        self.save_split = save_split
        self.element_type = element_type
    
    def position(self, string: str) -> int:
        return splitting.position_of(string,"\\begin{"+self.command_name+ "}",self.save_split)
    
    def split_and_create(self, string: str, parent: Element) -> Tuple[str, Element, str]:
        pre,content,post = splitting.begin_end_split(string,"\\begin{"+self.command_name+"}","\\end{"+self.command_name+"}")
        out = self.element_type(content,parent)
        return pre,out,post


def make_myst_comment(string: str) -> str:
    return "\n<!-- " + string + " -->"

class SectionLike(StructureMaker):
    """Element for section-like LaTeX commands.

    """
    _leading_label = re.compile(r"\\label\s*\{([^{}]*)\}\s*")

    def __init__(self, modifiable_content:str, parent,command_name:str, name:str):
        # All labels immediately after a heading belong to that heading. A
        # leftover MyST anchor would attach to the next theorem or paragraph.
        content = modifiable_content.strip()
        self.section_labels = []
        offset = 0
        while match := self._leading_label.match(content, offset):
            target = label_call(match[1].strip(), LabelType.SECTION_LIKE, owner=parent)
            self.section_labels.append(target)
            offset = match.end()
        self.label = self.section_labels[0] if self.section_labels else None
        super().__init__(content[offset:], parent)
        self.name = name
        self.command_name = command_name
        self.current_number = 0
        self.number = ""
        self.nav_heading = False
        self.matter = ""

    def is_numbered(self):
        return not "*" in self.command_name

    def get_file_name(self):
        if self.is_numbered():
            return self.command_name.replace("\\","") + "_" + self.name.strip().replace(" ","_")
        else:
            return self.command_name.replace("\\","") + "_" + self.name.strip().replace(" ","_") + "_unnumbered"

    def get_begin_comment(self):
        return make_myst_comment(f"{SEC_PREFIX_BEGIN}{self.command_name}{self.name}")

    def get_end_comment(self):
        return make_myst_comment(f"{SEC_PREFIX_END}{self.command_name}{self.name}")
    
    def to_string(self) -> str:
        # A blank line ends any preceding Markdown HTML block before
        # the section markers, labels and heading.
        comment = "\n" + make_myst_comment(f"{SEC_DEF_SPLITTER}{self.command_name}{SEC_DEF_SPLITTER}{self.name}{SEC_DEF_SPLITTER}")
        begin_comment = self.get_begin_comment()
        end_comment = self.get_end_comment()

        pre = self.render_heading()
        out = ""
        for child in self.children:
            out += child.to_string()
        if self.nav_heading and self.name.casefold() == "table of contents" and not out.strip():
            return ""
        
        marker = make_myst_comment(f"pytexmd-matter:{self.matter}") if self.matter else ""
        out = comment + marker + begin_comment + pre + out.lstrip() + end_comment + "\n"
        
        return out
    
    def render_heading(self):
        prefix = f"{self.number} " if self.number else ""
        start = "\n"
        for target in self.section_labels:
            start += f"({target})=\n"
        command = self.command_name.rstrip("*") if self.nav_heading else self.command_name
        return (start + SECTION_LIKE_COMMANDS_TO_BEGIN[command] + prefix
                + self.name.strip() + SECTION_LIKE_COMMANDS_TO_END[command] + "\n\n")

    def get_content(self)->str:
        pre = self.render_heading()
    
        out = ""
        for child in self.children:
            if not isinstance(child, StructureMaker):
                out += child.to_string()
            elif len(child.get_structures()) == 0:
                out += child.to_string()
                
        out = pre + out.lstrip() +"\n"
        return out

    def get_structures(self)->List[SectionStructure]:
        out = []
        child_structures = []
        for child in self.children:
            if isinstance(child,StructureMaker):
                child_structures.extend(child.get_structures())
        
        out.append(SectionStructure(self.name,self.get_content(),child_structures))
        return out

  
class SectionLikeSearcher(Searcher):
    """Searcher for LaTeX commands.

    Attributes:
        name (str): Command name.
        save_split (bool): Whether to save the split command.
    """
    def __init__(self, command_name: str):
        """
        Args:
            name (str): Command name.
            save_split (bool, optional): Whether to save the split command. Defaults to True.
        """
        super().__init__()
        self.command_name = command_name
        self.pattern = re.compile(re.escape(command_name) + r"\s*(?=[{\[])")
        self.boundary = re.compile(re.escape(command_name.rstrip("*")) + r"\*?\s*(?=[{\[])")
        
    
    def position(self, string: str) -> int:
        match = self.pattern.search(string)
        return match.start() if match else -1
    
    def split_and_create(self,input: str, parent: Element) -> Tuple[str, Element, str]:
        match = self.pattern.search(input)
        pre, content = input[:match.start()], input[match.end():]
        # Discard optional short-title argument, e.g. \section[short]{long title}
        opt = splitting.split_rename(content)
        if opt is not None:
            _, content = opt
        name,content = splitting.split_on_first_brace(content)
        # A label inside a heading names the same section as one after it.
        embedded = re.findall(r"\\label\s*\{[^{}]*\}", name)
        if embedded:
            name = re.sub(r"\\label\s*\{[^{}]*\}", "", name).strip()
            content = "".join(embedded) + content
        boundary = self.boundary.search(content)
        split_at = boundary.start() if boundary else len(content)
        matter_boundary = re.search(r"(?<!\\)\\(?:frontmatter|mainmatter|matinmatter|appendix|backmatter)(?![A-Za-z])", content)
        if matter_boundary:
            split_at = min(split_at, matter_boundary.start())
        content, post = content[:split_at], content[split_at:]
        if name == "":
            return pre,Undefined(content,parent),post
        return pre,SectionLike(content,parent,self.command_name,name),post

def get_section_like_filters_top_lvl(handle_backmatter=True) -> List[Searcher]:
    out = []
    for command in SECTION_LIKE_COMMANDS:
        if command == "\\part" and handle_backmatter:
            out.append([SectionLikeSearcher(command),SectionLikeSearcher(command+"*"),BackMatter()])
        else:
            out.append([SectionLikeSearcher(command),SectionLikeSearcher(command+"*")])
        
    return out

class Document(StructureMaker):
    """Element representing a LaTeX document."""
    def __init__(self,modifiable_content: str, parent: Element):
        super().__init__(modifiable_content,parent)
        self.diagnostics = []
        self.footnote_counter = 0
        self.footnotes = []
        self.label_owners = {}
        self.title_metadata = {}
        self.label_registry = None
        self.bibliography_style = ""
        self.bibliography_show_all = False
        self.bibliography_extra_keys = []
        self.available_citation_keys = None
        self.missing_citations = set()
        self.enumeration_next_values = {}
        

    @staticmethod
    def position(string: str) -> int:
        if "\\begin{document}" in string:
            return splitting.position_of(string,"\\begin{document}")
        else:
            return -1
        
    @staticmethod
    def split_and_create(string: str, parent: Element) -> Tuple[str, 'Document', str]:
        pre,content,post = splitting.begin_end_split(string,"\\begin{document}","\\end{document}")
        return pre,Document(content,parent),post

    def footnote_definitions(self):
        definitions = {}
        for name, definition in self.footnotes:
            lines = definition.to_string().replace("BACKSLASHDOLLAR", r"\$").strip().splitlines() or [""]
            definitions[name] = (f"[^{name}]: " + lines[0]
                                 + "".join("\n    " + line for line in lines[1:]) + "\n")
        return definitions

    def to_string(self, include_footnotes=True) -> str:
        out = ""
        for child in self.children:
            out += child.to_string()
        if include_footnotes:
            for definition in self.footnote_definitions().values():
                out += "\n\n" + definition
        # Preserve the escape for MyST so literal prices cannot open math.
        return out.replace("BACKSLASHDOLLAR", r"\$")

    def get_structures(self)->List[SectionStructure]:
        out = []
        child_structures = []
        for child in self.children:
            if isinstance(child,StructureMaker):
                child_structures.extend(child.get_structures())
        
        out.append(SectionStructure("index",self.get_content(),child_structures))
        return out
    

            
class Undefined(StructureMaker):
    """Element for undefined LaTeX content."""
    def __init__(self,modifiable_content: str, parent: Element):
        super().__init__(modifiable_content,parent)

    

    def to_string(self) -> str:
        out = ""
        for child in self.children:
            out += child.to_string()
        return out
    
    def get_structures(self)->List[SectionStructure]:
        child_structures = []
        for child in self.children:
            if isinstance(child,StructureMaker):
                child_structures.extend(child.get_structures())
        return child_structures
        
class RawText(Element):
    """Element for raw text content."""
    def __init__(self,string: str, parent: Element):
        super().__init__("",parent)
        self.text = string

    def to_string(self) -> str:
        return self.text


class JunkSearcher(Searcher):
    """Searcher for junk LaTeX commands."""
    def __init__(self,junk_name: str, save_split: bool = True):
        self.junk_name = junk_name
        self.save_split = save_split

    def position(self, string: str) -> int:
        return splitting.position_of(string,self.junk_name,self.save_split)

    def split_and_create(self, string: str, parent: Element) -> Tuple[str, Undefined, str]:
        pre,post = splitting.split_on_next(string,self.junk_name,self.save_split)
        return pre,Undefined("",parent),post


class BackMatter(Searcher):
    """Searcher for back matter LaTeX commands."""
    def __init__(self, save_split: bool = True):
        self.save_split = save_split

    def position(self, string: str) -> int:
        print("checking for backmatter")
        return splitting.position_of(string,r"\backmatter",self.save_split)

    def split_and_create(self, string: str, parent: Element) -> Tuple[str, Undefined, str]:
        print("splitting on backmatter")
        pre,post = splitting.split_on_next(string,r"\backmatter",self.save_split)
        return pre,Undefined(post,parent),""


class ReplaceSearcher(Searcher):
    """Searcher for replacing LaTeX commands."""
    def __init__(self,junk_name: str, replacement: str, save_split: bool = True):
        self.junk_name = junk_name
        self.replacement = replacement
        self.save_split = save_split

    def position(self, string: str) -> int:
        return splitting.position_of(string,self.junk_name,self.save_split)

    def split_and_create(self, string: str, parent: Element) -> Tuple[str, Undefined, str]:
        pre,post = splitting.split_on_next(string,self.junk_name,self.save_split)
        return pre,Undefined(self.replacement,parent),post

class GuardianSearcher(Searcher):
    """Searcher for guarding LaTeX commands."""
    def __init__(self,name: str, save_split: bool = True):
        self.name = name
        self.save_split = save_split

    def position(self, string: str) -> int:
        return splitting.position_of(string,self.name,self.save_split)

    def split_and_create(self, string: str, parent: Element) -> Tuple[str, RawText, str]:
        pre,post = splitting.split_on_next(string,self.name,self.save_split)
        return pre,RawText(self.name,parent),post


class OneArgumentJunkSearcher(Searcher):
    """Searcher for junk commands with one argument."""
    def __init__(self, command_name: str, begin_brace: str = "{", end_brace: str = "}"):
        self.command_name,self.begin,self.end = command_name,begin_brace,end_brace

    def position(self, string: str) -> int:
        return splitting.position_of(string,self.command_name)

    def split_and_create(self, string: str, parent: Element) -> Tuple[str, Undefined, str]:
        pre,post = splitting.split_on_next(string,self.command_name)
        name,post = splitting.split_on_first_brace(post,self.begin,self.end)
        return pre,Undefined("",parent),post

class OneArgumentCommandSearcher(Searcher):
    """Searcher for commands with one argument."""
    def __init__(self, command_name: str, begin: str, end: str):
        self.command_name,self.begin,self.end = command_name,begin,end

    def position(self, string: str) -> int:
        return splitting.position_of(string,self.command_name)

    def split_and_create(self, string: str, parent: Element) -> Tuple[str, Undefined, str]:
        pre,post = splitting.split_on_next(string,self.command_name)
        name,post = splitting.split_on_first_brace(post)
        return pre,Undefined(self.begin + name + self.end,parent),post
