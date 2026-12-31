__all__ = ["get_all_allchars_no_abc","save_command_split","first_char_brace","split_on_first_brace","split_rename","split_on_next","begin_end_split","position_of"]

import re
from typing import Tuple, List, Optional, Union, Callable


_LIST_TOKENS = re.compile(r"\\begin\{[^}]+\}|\\end\{[^}]+\}|\\item(?![A-Za-z])")


def outer_list_items(source):
    """Yield item markers in the current list, excluding nested environments."""
    depth = 0
    for match in _LIST_TOKENS.finditer(source):
        if match[0].startswith(r"\begin"):
            depth += 1
        elif match[0].startswith(r"\end"):
            depth = max(0, depth - 1)
        elif not depth:
            yield match

def get_all_allchars_no_abc()->str:
    """
    Returns a string of non-alphabetic ASCII characters.

    Returns:
        str: String containing non-alphabetic ASCII characters.

    Example:
        >>> chars = get_all_allchars_no_abc()
        >>> isinstance(chars, str)
        True
    """
    return '!"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~\n ' # is removed

def save_command_split(string:str, split_on:str)->List[str]:
    """
    Splits a string on a given substring, preserving certain patterns.

    Args:
        string (str): The input string to split.
        split_on (str): The substring to split on.

    Returns:
        List[str]: List of split string segments.

    Raises:
        ValueError: If input types are incorrect.

    Example:
        >>> parts = save_command_split("foo$bar$baz", "$")
        >>> parts
        ['foo', 'bar', 'baz']
    """
    if not isinstance(string,str):
        raise ValueError("Input must be a string")
    if not isinstance(split_on,str):
        raise ValueError("split_on must be a string")
    if split_on == "$":
        return string.split("$")
    for appendix in get_all_allchars_no_abc():
        string = string.replace(split_on + appendix,"XXXsplit_meXXX"+appendix)
    string = string.split("XXXsplit_meXXX")
    return string

def save_replace(string:str, old:str, new:str)->str:
    """
    Replaces occurrences of a substring in a string, preserving certain patterns.

    Args:
        string (str): The input string.
        old (str): The substring to be replaced.
        new (str): The substring to replace with.

    Returns:
        str: The modified string with replacements.

    Raises:
        ValueError: If input types are incorrect.

    Example:
        >>> result = save_replace("foo$bar$baz", "$", "#")
        >>> result
        'foo#bar#baz'
    """
    if not isinstance(string,str):
        raise ValueError("Input must be a string")
    if not isinstance(old,str):
        raise ValueError("old must be a string")
    if not isinstance(new,str):
        raise ValueError("new must be a string")
    for appendix in get_all_allchars_no_abc():
        string = string.replace(old + appendix,"XXXsplit_meXXX"+appendix)
    string = string.replace("XXXsplit_meXXX",new)
    return string

def first_char_brace(string:str, begin_brace:str = "{")->bool:
    """
    Checks if the first non-whitespace character of a string is a given brace.

    Args:
        string (str): The input string.
        begin_brace (str, optional): The brace character to check. Defaults to "{".

    Returns:
        bool: True if first character is the brace, False otherwise.

    Raises:
        ValueError: If input types are incorrect.

    Example:
        >>> is_brace = first_char_brace(" {foo}")
        >>> is_brace
        True
    """
    if not isinstance(string,str):
        raise ValueError("Input must be a string")
    if not isinstance(begin_brace,str):
        raise ValueError("begin_brace must be a string")
    string = string.lstrip()
    if len(string) == 0:
        return False
    return string[0] == begin_brace

def split_on_first_brace(string:str, begin_brace = "{",end_brace = "}", error_replacement="brace_error")->Tuple[str,str]:
    """
    Splits a string on the first matching pair of braces.

    Args:
        string (str): The input string.
        begin_brace (str, optional): The opening brace. Defaults to "{".
        end_brace (str, optional): The closing brace. Defaults to "}".
        error_replacement (str, optional): Replacement string if brace not found. Defaults to "brace_error".

    Returns:
        Tuple[str, str]: Content inside braces, and the remaining string.

    Raises:
        ValueError: If input types are incorrect.

    Example:
        >>> inside, rest = split_on_first_brace("{foo}bar")
        >>> inside
        'foo'
        >>> rest
        'bar'
    """
    if not isinstance(string,str):
        raise ValueError("Input must be a string")
    if not isinstance(begin_brace,str) or not isinstance(end_brace,str):
        raise ValueError("begin_brace and end_brace must be strings")
    string = string.lstrip()
    if len(string) == 0:
        return error_replacement,string
    if string[0] != begin_brace:
        return error_replacement,string

    brace_count = 0
    out1 = ""
    for elem in string:
        out1 += elem
        if elem == begin_brace:
            brace_count = brace_count + 1
        if elem == end_brace:
            brace_count = brace_count - 1
        if brace_count == 0:
            break
    out2 = string[len(out1):]
    out1 = out1[1:-1]
    return out1, out2

def split_rename(string: str) -> Optional[Tuple[str, str]]:
    """
    Splits the input string into a name and the remaining string if the first character is a '['.

    Args:
        string (str): The input string.

    Returns:
        Optional[Tuple[str, str]]: A tuple containing the name and the remaining string, or None if the first character is not '['.

    Raises:
        ValueError: If input is not a string.

    Example:
        >>> name, rest = split_rename("[foo]bar")
        >>> name
        'foo'
        >>> rest
        'bar'
    """
    if not isinstance(string, str):
        raise ValueError("Input must be a string")
    string = string.lstrip()
    if len(string) == 0:
        return None
    if string[0] == "[":
        name,post = split_on_first_brace(string,"[","]")
        return name,post
    else:
        return None

def split_on_next(string:str, split_on:str, save_split:bool = True)->Tuple[str,str]:
    """
    Splits a string on the next occurrence of a substring.

    Args:
        string (str): The input string.
        split_on (str): The substring to split on.
        save_split (bool, optional): Whether to use save_command_split. Defaults to True.

    Returns:
        Tuple[str, str]: The part before and after the split.

    Raises:
        ValueError: If input types are incorrect.

    Example:
        >>> before, after = split_on_next("foo$bar$baz", "$")
        >>> before
        'foo'
        >>> after
        'bar$baz'
    """
    if not isinstance(string,str):
        raise ValueError("Input must be a string")
    if not isinstance(split_on,str):
        raise ValueError("split_on must be a string")
    
    position = position_of(string, split_on, save_split)
    if position == -1:
        return string, ""
    return string[:position], string[position + len(split_on):]

def begin_end_split(string:str, begin_name:str, end_name:str, save_split:bool = False)->Tuple[str,str,str]:
    """
    Splits a string into three parts: before, between, and after given begin and end substrings.

    Args:
        string (str): The input string.
        begin_name (str): The substring marking the beginning.
        end_name (str): The substring marking the end.
        save_split (bool, optional): Whether to use save_command_split. Defaults to False.

    Returns:
        Tuple[str, str, str]: The parts before, between, and after the delimiters.

    Raises:
        ValueError: If input types are incorrect.

    Example:
        >>> pre, mid, post = begin_end_split("a\\begin{env}b\\end{env}c", "\\begin{env}", "\\end{env}")
        >>> pre
        'a'
        >>> mid
        'b'
        >>> post
        'c'
    """
    if not isinstance(string,str):
        raise ValueError("Input must be a string")
    if not isinstance(begin_name,str):
        raise ValueError("begin_name must be a string")
    if not isinstance(end_name,str):
        raise ValueError("end_name must be a string")
    if (type(string) is str and type(begin_name) is str and type(end_name) is str
            and type(save_split) is bool and begin_name and end_name):
        delimiters = get_all_allchars_no_abc()
        begin_command = save_split and re.fullmatch(r"\\[A-Za-z@]+\*?", begin_name)
        end_command = save_split and re.fullmatch(r"\\[A-Za-z@]+\*?", end_name)

        def find(token, start, command):
            pos = string.find(token, start)
            while command and pos != -1:
                end = pos + len(token)
                if end == len(string) or string[end] in delimiters:
                    break
                pos = string.find(token, pos + 1)
            return pos

        first = find(begin_name, 0, begin_command)
        pre = string if first == -1 else string[:first]
        cursor = len(string) if first == -1 else first + len(begin_name)
        posbegin = find(begin_name, cursor, begin_command)
        posend = find(end_name, cursor, end_command)
        begin_num = 1
        parts = []
        while True:
            if posbegin != -1 and posbegin < posend:
                parts.append(string[cursor:posbegin + len(begin_name)])
                cursor = posbegin + len(begin_name)
                begin_num += 1
            else:
                begin_num -= 1
                if posend == -1:
                    parts.append(string[cursor:])
                    if begin_num == 0:
                        return pre, "".join(parts), ""
                    parts.append(end_name)
                    cursor = len(string)
                else:
                    parts.append(string[cursor:posend])
                    cursor = posend + len(end_name)
                    if begin_num == 0:
                        return pre, "".join(parts), string[cursor:]
                    parts.append(end_name)
            if posbegin != -1 and posbegin < cursor:
                posbegin = find(begin_name, cursor, begin_command)
            if posend != -1 and posend < cursor:
                posend = find(end_name, cursor, end_command)

    pre,xanda = split_on_next(string,begin_name,save_split)
    begin_num = 1
    middle = ""

    while True:
        posbegin = position_of(xanda,begin_name,save_split)
        posend = position_of(xanda,end_name,save_split)
        if posbegin!=-1 and posbegin < posend:
            ptmp,xtmp = split_on_next(xanda,begin_name,save_split)
            middle += ptmp + begin_name
            xanda = xtmp
            begin_num = begin_num + 1
        else:

            ptmp,xtmp = split_on_next(xanda,end_name,save_split)
            begin_num = begin_num - 1
            if begin_num == 0:
                middle += ptmp
                return pre,middle,xtmp
            else:
                middle += ptmp + end_name
                xanda = xtmp

def command_boundary(text: str, offset: int, end: int) -> bool:
    """Use the same delimiter policy for indexed and ordinary safe splits."""
    return offset == end or text[offset] in get_all_allchars_no_abc()


def position_of(string:str, begin_name:str, save_split:bool = True)->int:
    """
    Finds the position of a substring in a string.

    Args:
        string (str): The input string.
        begin_name (str): The substring to find.
        save_split (bool, optional): Whether to use save_command_split. Defaults to True.

    Returns:
        int: The position index, or -1 if not found.

    Raises:
        ValueError: If input types are incorrect.

    Example:
        >>> pos = position_of("foo$bar", "$")
        >>> pos
        3
    """
    if not isinstance(string,str):
        raise ValueError("Input must be a string")
    if not isinstance(begin_name,str):
        raise ValueError("begin_name must be a string")
    if not begin_name and not save_split:
        raise ValueError("empty separator")
    position = string.find(begin_name)
    if not save_split or position == -1 or not re.fullmatch(r"\\[A-Za-z@]+\*?", begin_name):
        return position
    while position != -1:
        end = position + len(begin_name)
        if command_boundary(string, end, len(string)):
            return position
        position = string.find(begin_name, position + 1)
    return -1
