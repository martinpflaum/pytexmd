#%%
__all__ = [
    "raw_remove_comments",
    "no_more_html_bugs",
    "no_more_dolar_bugs_begin",
    "no_more_dolar_bugs_end",
    "no_more_textup_bugs_begin",
    "remove_empty_at_begin",
    "only_two_breaks",
    "no_more_bugs_begin",
    "no_more_bugs_end"
]
from bisect import bisect_left
from collections import defaultdict
import re

from . import splitting
def raw_remove_comments(input: str) -> str:
    """
    Removes comments (lines starting with %) from a raw string.

    Args:
        input (str): The input string to process.

    Returns:
        str: The string with comments removed.

    Example:
        >>> raw_remove_comments("Hello % comment\\nWorld")
        'Hello \\nWorld'
    """
    return re.sub(r"(?<!\\)((?:\\\\)*)%[^\n]*", r"\1", input)

def no_more_html_bugs(input: str) -> str:
    """
    Fixes HTML bugs by adding spaces around '<' and '>' characters.

    Args:
        input (str): The input string.

    Returns:
        str: The processed string with spaces around '<' and '>'.

    Example:
        >>> no_more_html_bugs("<div>")
        ' < div > '
    """
    input = input.replace("<"," < ")
    input = input.replace(">"," > ")
    return input

def no_more_dolar_bugs_begin(input: str) -> str:
    """
    Replaces escaped dollar signs (\\$) with a placeholder.

    Args:
        input (str): The input string.

    Returns:
        str: The string with '\\$' replaced by 'BACKSLASHDOLLAR'.

    Example:
        >>> no_more_dolar_bugs_begin("Price is \\$5")
        'Price is BACKSLASHDOLLAR5'
    """
    # A line break followed by math (two backslashes and a dollar)
    # must leave the opening delimiter visible to the math parser.
    input = re.sub(r"(?<!\\)((?:\\\\)*)\\\$", r"\1BACKSLASHDOLLAR", input)
    return input
    
def no_more_dolar_bugs_end(input: str) -> str:
    """
    Restores dollar signs by replacing the placeholder with '$'.

    Args:
        input (str): The input string.

    Returns:
        str: The string with 'BACKSLASHDOLLAR' replaced by '$'.

    Example:
        >>> no_more_dolar_bugs_end("Price is BACKSLASHDOLLAR5")
        'Price is $5'
    """
    input = input.replace("BACKSLASHDOLLAR","$")
    return input

def no_more_textup_bugs_begin(input: str) -> str:
    """
    Removes '\\textup' from the input string.

    Args:
        input (str): The input string.

    Returns:
        str: The string with '\\textup' removed.

    Example:
        >>> no_more_textup_bugs_begin("This is \\textup{important}")
        'This is {important}'
    """
    input = input.replace("\\textup","")
    return input
    

def remove_empty_at_begin(input: str) -> str:
    """
    Removes leading spaces and newlines from the input string.

    Args:
        input (str): The input string.

    Returns:
        str: The string with leading spaces and newlines removed.

    Example:
        >>> remove_empty_at_begin("   \\nHello")
        'Hello'
    """
    out = 0
    for k,elem in enumerate(input):
        if elem == " " or elem == "\n":
            out = k + 1
        else:
            break
    return input[out:]



def label_strip(string:str)->str:
    """
    Strips LaTeX label commands from the input string.

    Args:
        string (str): The input string containing LaTeX labels.
    """
    out = ""
    while splitting.position_of(string, "\\label{") != -1:
        pre,middle,post = splitting.begin_end_split(string,"\\label{","}")
        out += pre + "\\label{" + middle.strip() + "}" 
        string = post
    out += string
    return out

def ref_strip(string:str)->str:
    """
    Strips LaTeX reference commands from the input string.

    Args:
        string (str): The input string containing LaTeX references.
    """
    out = ""
    while splitting.position_of(string, "\\ref{") != -1:
        pre,middle,post = splitting.begin_end_split(string,"\\ref{","}")
        out += pre + "\\ref{" + middle.strip() + "}" 
        string = post
    out += string
    return out

def label_renamer(string: str, equation_refs=None) -> str:
    # Macro parameters are placeholders, not repeated label definitions.
    # Ignore any draft appended after the manuscript's end.
    string, end, trailing = string.partition(r"\end{document}")
    pattern = re.compile(r"\\(label|ref)\{((?![^{}]*#[1-9])[^{}]*)\}")
    positions = defaultdict(list)
    for match in pattern.finditer(string):
        if match[1] == "label":
            positions[match[2].strip()].append(match.start())

    def rename(match):
        command, key = match[1], match[2].strip()
        definitions = positions.get(key, ())
        if len(definitions) > 1:
            # References before the next duplicate retain the earlier target.
            index = bisect_left(definitions, match.start())
            if command == "ref" and index:
                index -= 1
            if index < len(definitions) - 1:
                referenced = equation_refs is not None and key in equation_refs
                key += f"_duplicate_{index + 1}"
                if referenced:
                    equation_refs.add(key)
        return f"\\{command}{{{key}}}"

    return pattern.sub(rename, string) + end + trailing

def no_more_bugs_begin(input: str, *, rename_labels=True) -> str:
    """
    Applies a series of bug fixes to the input string at the beginning of processing.

    Args:
        input (str): The input string.

    Returns:
        str: The processed string after applying bug fixes.

    Example:
        >>> no_more_bugs_begin("Some \\$text <div> \\textup{here}")
        'Some BACKSLASHDOLLARtext  < div >  {here}'
    """
    input = raw_remove_comments(input)
    input = no_more_html_bugs(input)
    input = no_more_dolar_bugs_begin(input)
    input = no_more_textup_bugs_begin(input)
    if rename_labels:
        input = label_renamer(input)
    
    return input

def no_more_bugs_end(input: str) -> str:
    """
    Applies a series of bug fixes to the input string at the end of processing.

    Args:
        input (str): The input string.

    Returns:
        str: The processed string after applying bug fixes.

    Example:
        >>> no_more_bugs_end("Some BACKSLASHDOLLARtext")
        'Some $text'
    """
    input = no_more_dolar_bugs_end(input)
    #input = only_two_breaks(input)
    return input
