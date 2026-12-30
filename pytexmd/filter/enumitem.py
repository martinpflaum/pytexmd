__all__ = ["Itemize","ItemizeItem","Enumeration","EnumerationItem"]

import re

from .core import *
from .splitting import * 
from .splitting import outer_list_items


def _item_position(source):
    marker = next(outer_list_items(source), None)
    return marker.start() if marker else -1


def _split_item(source):
    items = outer_list_items(source)
    first = next(items)
    following = next(items, None)
    stop = following.start() if following else len(source)
    return source[:first.start()], source[first.end():stop], source[stop:]



#enum_styles = {"\\roman":enum_style_roman,"\\Roman":enum_style_Roman,"\\arabic":enum_style_arabic,"\\alph":enum_style_alph,"\\Alph":enum_style_Alph}


class ItemizeItem(Element):
    """
    Represents an item in a LaTeX itemize environment.

    Example:
        >>> item = ItemizeItem("First item", None)
        >>> print(item.to_string())
        •  First item
    """
    def __init__(self, modifiable_content: str, parent: Element, enum_item: str = "*"):
        super().__init__("",parent)
        self.enum_item = enum_item

        self.children = [Undefined(self.enum_item,self),Undefined(modifiable_content,self)]

    def label_name(self) -> str:
        """
        Returns the label of the item.

        Returns:
            str: The label.

        Example:
            >>> item = ItemizeItem("abc", None)
            >>> item.label_name()
            '•'
        """
        return self.enum_item#self.children[0].to_string()

    def to_string(self) -> str:
        """
        Converts the item to a formatted string.

        Returns:
            str: The formatted item string.

        Example:
            >>> item = ItemizeItem("abc", None)
            >>> isinstance(item.to_string(), str)
            True
        """
        out = self.children[0].to_string()+" "
        # Match the Markdown marker width. Excess indentation accumulates
        # in nested lists and turns equations and anchors into code blocks.
        indent = "  " if self.enum_item == "*" else ""
        if not indent:
            out = "\n" + out
        tmp = self.children[1].to_string().lstrip().rstrip()
        if re.match(r"(?:\([^\n]+\)=\n|:{3,}\{)", tmp):
            # A MyST target or directive must begin on its own line.
            out = out.rstrip() + "\n\n" + indent
        for i, line in enumerate(tmp.split("\n")):
            if i==0:
                out += line.strip() + "\n"
            else:
                out += indent + line.rstrip() + "\n"
        out = out.rstrip()
        return out

    @staticmethod
    def position(string: str) -> int:
        """
        Finds the position of '\\item' in the string.

        Args:
            string (str): The input string.

        Returns:
            int: The position index.

        Example:
            >>> ItemizeItem.position("\\item abc")
            0
        """
        return _item_position(string)
            
    @staticmethod
    def split_and_create(string: str, parent: Element) -> tuple:
        """
        Splits the string on '\\item' and creates an ItemizeItem.

        Args:
            string (str): The input string.
            parent (Element): The parent element.

        Returns:
            tuple: (pre, ItemizeItem, post)

        Example:
            >>> pre, item, post = ItemizeItem.split_and_create("\\item abc", None)
            >>> isinstance(item, ItemizeItem)
            True
        """
        pre, content, post = _split_item(string)
        enum_item = "*"
        if first_char_brace(content,"["):
            enum_item,content = split_on_first_brace(content,"[","]")
        elem_out = ItemizeItem(content,parent,enum_item)

        return pre,elem_out,post

class Itemize(Element):
    """
    Represents a LaTeX itemize environment.

    Example:
        >>> itemize = Itemize("content", None)
        >>> isinstance(itemize.to_string(), str)
        True
    """
    current_index = 0
    def __init__(self, modifiable_content: str, parent: Element):
        """
        Args:
            modifiable_content (str): The content of the itemize.
            parent (Element): The parent element.

        Example:
            >>> itemize = Itemize("abc", None)
            >>> isinstance(itemize, Itemize)
            True
        """
        super().__init__(modifiable_content,parent)
        
    def to_string(self) -> str:
        """
        Converts the itemize to a formatted string.

        Returns:
            str: The formatted itemize string.

        Example:
            >>> itemize = Itemize("abc", None)
            >>> isinstance(itemize.to_string(), str)
            True
        """
        out = "\n" 
        for child in self.children:
            out += child.to_string().rstrip().lstrip() + "\n"
        return out
    
    @staticmethod
    def position(string: str) -> int:
        """
        Finds the position of '\\begin{itemize}' in the string.

        Args:
            string (str): The input string.

        Returns:
            int: The position index.

        Example:
            >>> Itemize.position("\\begin{itemize}abc")
            0
        """
        return position_of(string,"\\begin{itemize}")

    @staticmethod
    def split_and_create(string: str, parent: Element) -> tuple:
        """
        Splits the string on itemize environment and creates an Itemize.

        Args:
            string (str): The input string.
            parent (Element): The parent element.

        Returns:
            tuple: (pre, Itemize, post)

        Example:
            >>> pre, itemize, post = Itemize.split_and_create("\\begin{itemize}abc\\end{itemize}", None)
            >>> isinstance(itemize, Itemize)
            True
        """
        
        pre,content,post = begin_end_split(string,"\\begin{itemize}","\\end{itemize}")
        if first_char_brace(content, "["):
            _, content = split_on_first_brace(content, "[", "]")

        elem_out = Itemize(content,parent)
        elem_out.expand([ItemizeItem])

        return pre,elem_out,post

def parse_label_pattern(pattern: str, counter_value: int) -> str:
    """
    Parses LaTeX label patterns and converts them to formatted strings.
    
    Args:
        pattern (str): LaTeX label pattern like '\textup{({\sffamily SF\arabic*})}'
        counter_value (int): Current counter value
        
    Returns:
        str: Formatted label string
        
    Example:
        >>> parse_label_pattern('\\textup{({\\sffamily SF\\arabic*})}', 1)
        'SF1'
    """
    result = pattern
    
    # Remove spacing commands with their arguments first
    result = re.sub(r'\\[hv]space\*?\{[^}]*\}', '', result)
    
    # Remove common LaTeX formatting commands
    formatting_commands = [
        '\\sffamily', '\\bfseries', '\\itshape', '\\rmfamily',
        '\\small', '\\large', '\\Large', '\\LARGE', '\\huge', '\\Huge',
        '\\textup', '\\textbf', '\\textit', '\\textrm', '\\textsf', '\\texttt'
    ]
    
    formatting_commands.append(r"\sf")
    formatting = re.compile("|".join(map(re.escape, formatting_commands)) + r"(?![A-Za-z])")
    pieces = re.split(r'(?<!\\)(\$[^$]+\$)', result)
    for index in range(0, len(pieces), 2):
        pieces[index] = formatting.sub("", pieces[index]).replace('{', '').replace('}', '')
    result = ''.join(pieces)
    counter_patterns = {
        '\\arabic*': str(counter_value),
        '\\roman*': to_roman_lower(counter_value),
        '\\Roman*': to_roman_upper(counter_value),
        '\\alph*': to_alpha_lower(counter_value),
        '\\Alph*': to_alpha_upper(counter_value)
    }
    
    for pattern_key, replacement in counter_patterns.items():
        result = result.replace(pattern_key, replacement)
    
    return result.strip()

def to_roman_lower(num: int) -> str:
    """Convert integer to lowercase Roman numeral."""
    values = [1000, 900, 500, 400, 100, 90, 50, 40, 10, 9, 5, 4, 1]
    symbols = ['m', 'cm', 'd', 'cd', 'c', 'xc', 'l', 'xl', 'x', 'ix', 'v', 'iv', 'i']
    result = ''
    for i in range(len(values)):
        count = num // values[i]
        result += symbols[i] * count
        num -= values[i] * count
    return result

def to_roman_upper(num: int) -> str:
    """Convert integer to uppercase Roman numeral."""
    return to_roman_lower(num).upper()

def to_alpha_lower(num: int) -> str:
    """Convert integer to lowercase letter (1=a, 2=b, etc.)."""
    if num <= 0 or num > 26:
        return str(num)
    return chr(ord('a') + num - 1)

def to_alpha_upper(num: int) -> str:
    """Convert integer to uppercase letter (1=A, 2=B, etc.)."""
    return to_alpha_lower(num).upper()

class EnumerationItem(Element):
    """
    Represents an item in a LaTeX enumerate environment.

    Example:
        >>> enum_item = EnumerationItem("First", None)
        >>> isinstance(enum_item.to_string(), str)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element, enum_item: str = None):
        """
        Args:
            modifiable_content (str): The content of the item.
            parent (Element): The parent element.
            enum_item (str, optional): The label for the item.

        Example:
            >>> enum_item = EnumerationItem("abc", None)
            >>> enum_item.label
            ''
        """
        super().__init__("",parent)
        modifiable_content = modifiable_content.lstrip().rstrip()
        self.enum_item = ""
        self.index = None
        if enum_item is None:
            enumeration: Enumeration = self.search_class(Enumeration)
            self.index = enumeration.current_index
            self.enum_item = enumeration.generate_enum_item()
        else:
            self.enum_item = enum_item

        self.label = None
        self.additional_targets = []
        label_prefix = re.match(r"\\label\s*(?:\[[^\]]*\]\s*)?(?=\{)", modifiable_content)
        if label_prefix:
            label, modifiable_content = split_on_first_brace(modifiable_content[label_prefix.end():])
            self.label = label_call(label, LabelType.ENUMERATION_ITEM,
                                    rename=self.enum_item.strip(), owner=parent)
        self.children = [Undefined(self.enum_item.strip(), self), Undefined(modifiable_content, self)]

    def to_string(self) -> str: 
        out = "\n\n"
        if self.label is not None:
            out += "(" + self.label + ")=\n"
        for target in self.additional_targets:
            out += f"({target})=\n"
        term = self.children[0].to_string().strip()
        if re.fullmatch(r"\d+[.)]", term):
            term = term[:-1] + "\\" + term[-1]
        elif re.fullmatch(r"\([A-Za-z]+\)", term):
            # MyST's replacements extension turns (c), (r), and (tm) into
            # copyright, registered, and trademark symbols. Escape the closing
            # parenthesis so the original enumeration label is preserved.
            term = term[:-1] + r"\)"
        out += term + "\n: "
         
        tmp = self.children[1].to_string().strip()
        for i, line in enumerate(tmp.split("\n")):
            if i==0:
                out += line.strip() + "\n"
            else:
                out += "   " + line.rstrip() + "\n"
        out = out.rstrip()
        return out

    @staticmethod
    def position(string: str) -> int:
        """
        Finds the position of '\\item' in the string.

        Args:
            string (str): The input string.

        Returns:
            int: The position index.

        Example:
            >>> EnumerationItem.position("\\item abc")
            0
        """
        return _item_position(string)
            
    @staticmethod
    def split_and_create(string: str, parent: Element) -> tuple:
        """
        Splits the string on '\\item' and creates an EnumerationItem.

        Args:
            string (str): The input string.
            parent (Element): The parent element.

        Returns:
            tuple: (pre, EnumerationItem, post)

        Example:
            >>> pre, enum_item, post = EnumerationItem.split_and_create("\\item abc", None)
            >>> isinstance(enum_item, EnumerationItem)
            True
        """
        pre, content, post = _split_item(string)

        content = content.lstrip()
        enum_item = None
        if first_char_brace(content,"["):
            enum_item,content = split_on_first_brace(content,"[","]")
        elem_out = EnumerationItem(content,parent,enum_item)

        return pre,elem_out,post
       
class Enumeration(Element):
    """
    Represents a LaTeX enumerate environment.

    Example:
        >>> enum = Enumeration("content", None, enum_style_arabic, "(", ")")
        >>> isinstance(enum.to_string(), str)
        True
    """
    def __init__(self, modifiable_content: str, parent: Element,start,label_part):
        """
        
        Example:
            >>> enum = Enumeration("abc", None, enum_style_arabic, "(", ")")
            >>> isinstance(enum, Enumeration)
            True
        """
        super().__init__(modifiable_content,parent)
        self.fence = ":::"
        self.current_index = start
        self.label_part = label_part
        self.custom_label = label_part is not None
        self.ref_pattern = None
    
    def generate_enum_item(self) -> str:
        if self.label_part is not None:
            out = parse_label_pattern(self.label_part,self.current_index)
            self.current_index += 1
            return out
        out = str(self.current_index) + "."
        self.current_index += 1
        return out

    def to_string(self) -> str:
        """
        Converts the enumerate to a formatted string.

        Returns:
            str: The formatted enumerate string.

        Example:
            >>> enum = Enumeration("abc", None, enum_style_arabic, "(", ")")
            >>> isinstance(enum.to_string(), str)
            True
        """
        items = [child.to_string().strip() for child in self.children]
        body = "\n\n".join(item for item in items if item)
        return f"\n\n{self.fence}{{container}} pytexmd-enumeration\n\n{body}\n\n{self.fence}\n\n"

    def _after_finish_up(self):
        self.fence = ":" * max(3, self._max_child_colon_count + 1)
        if self.parent is not None:
            self.parent._propagate_colon_count(len(self.fence))
    
    @staticmethod
    def position(string: str) -> int:
        """
        Finds the position of '\\begin{enumerate}' in the string.

        Args:
            string (str): The input string.

        Returns:
            int: The position index.

        Example:
            >>> Enumeration.position("\\begin{enumerate}abc")
            0
        """
        return position_of(string,"\\begin{enumerate}")

    @staticmethod
    def split_and_create(string: str, parent: Element) -> tuple:
        """
        Splits the string on enumerate environment and creates an Enumeration.

        Args:
            string (str): The input string.
            parent (Element): The parent element.

        Returns:
            tuple: (pre, Enumeration, post)

        Example:
            >>> pre, enum, post = Enumeration.split_and_create("\\begin{enumerate}abc\\end{enumerate}", None)
            >>> isinstance(enum, Enumeration)
            True
        """
        
        pre,content,post = begin_end_split(string,"\\begin{enumerate}","\\end{enumerate}")
        content = content.lstrip().rstrip()
        start = 1
        label_part = None
        list_options = ""
        if content.startswith("["):
            _pre,_content,_post = begin_end_split(content,"[","]")
            list_options = _content
            content = _post.lstrip().rstrip()
            label_match = re.search(r'(?:^|,)\s*label\s*=\s*', _content)
            if label_match:
                label_str = _content[label_match.end():]
                if label_str.startswith('{'):
                    # Collect all consecutive {}-groups (e.g. label={\itshape ad }{\textup{(}}{...})
                    combined = ""
                    remaining_label = label_str
                    while remaining_label.startswith('{'):
                        group, remaining_label = split_on_first_brace(remaining_label)
                        combined += group
                    label_part = combined
                else:
                    label_part = label_str.split(',')[0].strip()
            elif re.fullmatch(r'[^aAiI1,=]*[aAiI1][^aAiI1,=]*', _content.strip()):
                short = _content.strip()
                styles = {'1': r'\arabic*', 'a': r'\alph*', 'A': r'\Alph*',
                          'i': r'\roman*', 'I': r'\Roman*'}
                label_part = re.sub(r'[aAiI1]', lambda match: styles[match.group()], short)

            start_option = re.search(r"(?:^|,)\s*start\s*=\s*([+-]?\d+)\s*(?=,|$)", _content)
            if start_option:
                start = int(start_option[1])

        parent_depth = 0
        ancestor = parent
        while ancestor is not None:
            if isinstance(ancestor, Enumeration):
                parent_depth += 1
            ancestor = ancestor.parent
        counter = "enum" + ("i", "ii", "iii", "iv")[min(parent_depth, 3)]
        document = parent.search_class(Document)
        resume = re.search(r"(?:^|,)\s*resume\*?\s*(?:=\s*([^,]+))?(?=,|$)", list_options)
        series = re.search(r"(?:^|,)\s*series\s*=\s*([^,]+)", list_options)
        series_name = (resume[1] if resume and resume[1] else series[1] if series else "").strip()
        series_key = (parent_depth, series_name)
        if resume and document is not None:
            start = document.enumeration_next_values.get(series_key, 1)
        custom_label = label_part is not None
        if label_part is None and parent_depth:
            label_part = (None, r"(\alph*)", r"\roman*.", r"\Alph*.")[min(parent_depth, 3)]
        definition = re.match(r"\s*\\def\s*\\label" + counter + r"\s*(?=\{)", content)
        if definition:
            label_part, content = split_on_first_brace(content[definition.end():])
            label_part = re.sub(r"\\(arabic|alph|Alph|roman|Roman)\{" + counter + r"\}", r"\\\1*", label_part)
        adjustment = re.compile(r"\s*\\(setcounter|addtocounter)\{" + counter + r"\}\{(-?\d+)\}")
        while counter_match := adjustment.match(content):
            value = int(counter_match[2])
            start = value + 1 if counter_match[1] == "setcounter" else start + value
            content = content[counter_match.end():].lstrip()

        elem_out = Enumeration(content,parent,start,label_part)
        elem_out.custom_label = custom_label
        ref_match = re.search(r"(?:^|,)\s*ref\s*=\s*", list_options)
        if ref_match:
            ref_value = list_options[ref_match.end():]
            elem_out.ref_pattern = (split_on_first_brace(ref_value)[0] if ref_value.startswith("{")
                                    else ref_value.split(",", 1)[0].strip())
        elem_out.expand([EnumerationItem])
        if document is not None:
            document.enumeration_next_values[series_key] = elem_out.current_index

        return pre,elem_out,post


def get_all_filters():
    """
    Returns all filter classes for enum environments.

    Returns:
        list: List of filter classes.

    Example:
        >>> filters = get_all_filters()
        >>> isinstance(filters, list)
        True
    """
    return [Itemize, Enumeration]
