__all__ = ["string_to_tree",
           "process_string",
           "element_to_file_whole",
           "element_to_file_only_begin",
           "split_document_to_files",
           "split_by_sections",
           "verify_content_integrity",
           "string_to_filename",
           ]

from . import preprocessor,enumitem,equations,antibugs,core,splitting, text, figures, extended, book

from typing import List
from pathlib import Path
from itertools import groupby
from .search import SearchPlan
import os
import re

NUM_FILES = 0

WINDOWS_RESERVED_FILENAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}

# Section hierarchy mapping for splitting
SECTION_HIERARCHY = {
    "\\part": 0,
    "\\chapter": 1,
    "\\section": 2,
    "\\subsection": 3,
    "\\subsubsection": 4,
    "\\paragraph": 5,
    "\\subparagraph": 6,
    "\\part*": 0,
    "\\chapter*": 1,
    "\\section*": 2,
    "\\subsection*": 3,
    "\\subsubsection*": 4,
    "\\paragraph*": 5,
    "\\subparagraph*": 6,
}

def _content_plan(content_filters, para_searcher):
    # Only literal openers with position_of semantics enter the combined
    # scan. Splitting, nested groups and malformed input stay with each rule.
    literals = {
        para_searcher: r"\para", text.Proof: r"\begin{proof}",
        enumitem.Itemize: r"\begin{itemize}", enumitem.Enumeration: r"\begin{enumerate}",
        text.Emph: r"\emph", text.Textbf: r"\textbf", text.Textit: r"\textit",
        text.EqRef: r"\eqref", text.InlineTikz: r"\tikz",
    }
    for rule in content_filters:
        if isinstance(rule, text.TheoremSearcher):
            literals[rule] = rf"\begin{{{rule.theorem_env_name}}}"
        elif isinstance(rule, equations.DefaultEquationSearcher) and not rule.explicit_math:
            literals[rule] = rule.begin
        elif isinstance(rule, text.TikzSearcher):
            literals[rule] = r"\begin{tikzpicture}"
    return SearchPlan(content_filters, literals, (
        figures.FloatSearcher, figures.CaptionSearcher, figures.CaptionSetupSearcher,
        figures.GraphicsSearcher, figures.FloatLabelSearcher, extended.EnvironmentSearcher,
        extended.OrphanEnvironmentEndSearcher, book.BookCommandSearcher,
        book.HtmlOnlyBoundarySearcher, equations.SubequationsSearcher,
    ))


def string_to_tree(string: str, *, latex_numbering: bool = False, mathjax_macros=None,
                   available_citation_keys=None, external_labels=None, graphics_resolver=None, pdf_labels=None,
                   appendix_counter_formats=None) -> core.Document:
    """
    Converts a string to a document tree structure.

    Args:
        string (str): The input string to process.

    Returns:
        Document: The processed document tree.

    Example:
        ```python
        latex = r\"""\\section{Intro}\\begin{equation}E=mc^2\\end{equation}\"""
        doc = string_to_tree(latex)
        print(doc.to_string())
        ```
    """
    string, literals = extended.protect_literals(string)
    string = antibugs.no_more_bugs_begin(string, rename_labels=False)
    original_preamble = string.partition(r"\begin{document}")[0]
    hevea = re.search(r"\\usepackage(?:\s*\[[^]]*\])?\s*\{(?:\s*[^,{}]+\s*,)*\s*hevea\s*(?:,|\})", original_preamble)
    
    string = preprocessor.run_preprocessor(string, mathjax_macros)
    # Count definitions only after removing inactive branches and expanding
    # wrappers. A label in a discarded draft cannot shadow a real target.
    string = re.sub(r"\\thlabel(?=\s*\{)", lambda _: r"\label", string)
    string = re.sub(r"(\\item\s*)\$\s*(\\label\s*\{[^{}]*\})\s*\$", r"\1\2", string)
    equation_refs = equations.referenced_equations(original_preamble, string)
    string = antibugs.label_renamer(string, equation_refs)
    string = extended.pair_footnotes(string)
    if graphics_resolver is not None:
        string = graphics_resolver(string)
    string = preprocessor.expand_column_types(string)
    string = extended.linearize_multicols(string)
    all_expands = []
    
    #basic_expands += junkSearcher+replaceSearcher
    #all_expands += [[core.BackMatter()]]  #backmatter and appendix splitter
    all_expands += core.get_section_like_filters_top_lvl(handle_backmatter=not latex_numbering)
    theorem_searchers = text.get_theoremSearchers(string)
    para_searcher = text.ParaSearcher([s.theorem_env_name for s in theorem_searchers])
    # Parse the outermost construct first, regardless of its category. Separate
    # passes would extract images/math/lists out of a command's braced argument
    # before that command can consume it (e.g. a footnote containing a list).
    content_filters = theorem_searchers + [para_searcher, text.Proof]
    content_filters += enumitem.get_all_filters() + figures.get_all_filters()
    content_filters += [text.Emph, text.Textbf, text.Textit, text.EqRef]
    content_filters += extended.get_all_filters() + equations.get_all_filters(latex_numbering=latex_numbering)
    if latex_numbering and hevea:
        content_filters.append(book.HtmlOnlyBoundarySearcher())
    content_filters.extend((book.LegacyFontGroupSearcher(), book.BookCommandSearcher(), book.ProseSymbolSearcher()))
    content_filters += [extended.DiagramMathSearcher(literals),
                        figures.FloatLabelSearcher(), extended.LiteralSearcher(literals)]
    content_filters.append(extended.OrphanEnvironmentEndSearcher(
        ["proof", "enumerate", "itemize", "description", *[s.theorem_env_name for s in theorem_searchers]]
    ))
    content_filters.append(extended.OrphanItemSearcher())
    content_filters = _content_plan(content_filters, para_searcher)
    all_expands.append(content_filters)
    all_expands += [[core.OneArgumentJunkSearcher(r"\hspace")]]
    junk_commands = ["\\centering","\\sffamily","\\itshape","\\nonumber","\\noindent","\\indent","\\newpage","\\em", "\\protect"]
    #replace_mentdict = {"\\noindent":""}#"\\prerequisites ":"</p><h1 style=\"font-size:20px\">Prerequisites</h1><p>","\\N ":"\\mathbb{N}","\\id ":"id","\\GL ":"GL","\\Mat ":"\mathfrak{M}"}
    all_expands += [[core.JunkSearcher(elem) for elem in junk_commands]]

    #basic_expands += get_drawtex_searchers()
    
    #all_expands = [basic_expands]
    #all_expands.append([section.Label])

    
    number_within_equation = text.get_number_within_equation(string)
    
    pre_docmuent,document,post_document = text.Document.split_and_create(string,None)
    document.source_preamble = original_preamble
    document.equation_refs = equation_refs
    document.literals = literals
    document.latex_numbering = latex_numbering
    document.label_registry = core.LabelRegistry()
    document.external_labels = external_labels or {}
    document.available_citation_keys = available_citation_keys
    #document.globals.number_within_equation = number_within_equation
    
    for expand_on in all_expands:
        document.expand(expand_on, cache_misses=expand_on is content_filters)
    index = 0
    while index < len(document.footnotes):
        for expand_on in all_expands:
            document.footnotes[index][1].expand(expand_on, cache_misses=expand_on is content_filters)
        index += 1
    extended.diagnose(document)
    document.expand([core.JunkSearcher("{",save_split=False),core.JunkSearcher("}",save_split=False)])
    document.expand([core.JunkSearcher("\\ ",save_split=False)])
    
    
    #pre_content are just commands
    print("processing finished! now the final file will be created.")
    document._finish_up()
    if latex_numbering:
        counters = book.BookCounters(original_preamble, document, theorem_searchers, appendix_counter_formats)
        counters.number_document(document, pdf_labels)
    elements = document.all_childs()
    for _, definition in document.footnotes:
        definition.expand([core.JunkSearcher("{", save_split=False), core.JunkSearcher("}", save_split=False)])
        definition._finish_up()
        elements.extend(definition.all_childs())
    # Math is protected from prose filters. Resolve numbered inline references
    # only after the entire document's labels and counters have been collected.
    for element in elements:
        if not isinstance(element, equations.InlineLatex):
            continue
        content = "".join(child.to_string() for child in element.children)
        standalone = re.fullmatch(r"\s*\\(eqref|ref)\s*\{([^{}]+)\}\s*", content)
        if standalone and core.lookup_label(standalone[2].strip(), element):
            parent = element.parent
            index = parent.children.index(element)
            parent.children[index] = extended.Reference(parent, [standalone[2]], kind=standalone[1])
            continue

        def inline_reference(match):
            prefix, kind, key = match.groups()
            target = core.lookup_label(key.strip(), element)
            number = core.labels_for(element).names.get(target) if target else None
            if not number or not re.fullmatch(r"[A-Za-z0-9.()\-]+", number):
                return match.group(0)
            if kind == "eqref":
                number = "(" + number + ")"
            return prefix + r"\text{" + number + "}"

        content = re.sub(r"(?<!\\)((?:\\\\)*)\\(eqref|ref)\s*\{([^{}]+)\}", inline_reference, content)
        element.children = [core.RawText(content, element)]
    for element in document.all_childs():
        if isinstance(element, core.SectionLike):
            for token, rendered in literals.items():
                element.name = element.name.replace(token, rendered)
            element.name = book.readable_title(element.name)
            element.nav_heading = latex_numbering and element.command_name in {
                r"\part*", r"\chapter*", r"\section*",
            }
    return document


def element_to_file_whole(element:core.SectionLike,output_folder:str,file_name:str,output_suffix:str=".md"):
    """
    Writes the whole element to a file.

    Args:
        element (SectionEnumerate): The element to write.
        output_folder (str): The output folder path.
        file_name (str): The file name.
        output_suffix (str, optional): The file suffix. Defaults to ".md".

    Returns:
        None

    Example:
        ```python
        # Save the entire document as 'output/index.md'
        doc = string_to_tree(r"\\section{Intro}")
        element_to_file_whole(doc, "output", "index")
        ```
    """
    global NUM_FILES
    NUM_FILES += 1

    file_name = output_folder+"/"+file_name+output_suffix
    with open(file_name,"w",encoding="utf-8") as f:
        f.write(element.to_string())
    print(f"File {file_name} created.")
    return [file_name.replace(output_suffix,"")]

def element_to_file_only_begin(element:core.SectionLike,output_folder:str,file_name:str,file_names:List[str],output_suffix:str=".md"):
    """
    Writes only the beginning part of the element to a file, with a toctree.

    Args:
        element (SectionEnumerate): The element to write.
        output_folder (str): The output folder path.
        file_name (str): The file name.
        output_suffix (str, optional): The file suffix. Defaults to ".md".

    Returns:
        None

    Example:
        ```python
        # Save only the introduction and generate a toctree for subsections
        doc = string_to_tree(r"\\section{Intro}\\section{Background}")
        element_to_file_only_begin(doc, "output", "index")
        ```
    """
    global NUM_FILES
    NUM_FILES += 1

    file_name = output_folder+"/"+file_name+output_suffix
    out_str = ""
    for child in element.children:
        if isinstance(child,core.SectionLike):
            break
        out_str += child.to_string()
    
    out_str += "\n\n"
    out_str += "\n```{toctree}\n"
    for child_file_name in file_names:
        out_str += core.TAB+f"{child_file_name}"
                
    out_str += "```\n"
    
    with open(file_name,"w",encoding="utf-8") as f:
        f.write(out_str)

    print(f"File {file_name} created.")
    return [file_name.replace(output_suffix,"")]


def string_to_filename(name):
    """Convert section name to valid filename.
    
    Args:
        name (str): Section name to convert
        
    Returns:
        str: Sanitized filename
    """
    # Remove special characters and replace spaces with underscores
    filename = re.sub(r'[^\w\s-]', '', name.lower())
    filename = re.sub(r'[-\s]+', '_', filename)
    filename = filename.strip('_') or 'section'
    if filename.casefold() in WINDOWS_RESERVED_FILENAMES:
        filename = "section_" + filename
    return filename[:120].rstrip(" .") or "section"

def split_by_sections(content_string, max_depth=2, *, include_book_headings=False):
    """
    Split document string into hierarchical sections based on MyST comment markers.
    
    Args:
        content_string (str): The full document string with MyST markers
        max_depth (int): Maximum depth for splitting (0=part, 1=chapter, 2=section, etc.)
        
    Returns:
        dict: Hierarchical structure of sections with content and children tracking
    """
    # Pattern to find section definitions
    def_pattern = f"<!-- {core.SEC_DEF_SPLITTER}(.*?){core.SEC_DEF_SPLITTER}(.*?){core.SEC_DEF_SPLITTER} -->"
    
    sections = []
    
    for match in re.finditer(def_pattern, content_string):
        command = match.group(1).strip()
        name = match.group(2).strip()

        # Unnumbered sections are never split into their own file; their
        # content stays inside the preceding/parent numbered section.
        if command.endswith('*') and not (
            include_book_headings and command in {r"\part*", r"\chapter*", r"\section*"}
        ):
            continue

        level = SECTION_HIERARCHY.get(command, 999)
        
        # Debug: warn if command not found in hierarchy
        if level == 999:
            print(f"Warning: Unknown section command '{command}' (repr: {repr(command)}) - treating as level 999")
            print(f"  Available commands: {list(SECTION_HIERARCHY.keys())}")
        
        # Find corresponding PREFIX_BEGIN and PREFIX_END
        begin_marker = f"<!-- {core.SEC_PREFIX_BEGIN}{command}{name} -->"
        end_marker = f"<!-- {core.SEC_PREFIX_END}{command}{name} -->"
        
        # Start searching from the DEF_SPLITTER position
        begin_pos = content_string.find(begin_marker, match.start())
        end_pos = content_string.find(end_marker, begin_pos)
        
        if begin_pos != -1 and end_pos != -1:
            # Extract full content from DEF_SPLITTER to END marker (includes all markers)
            full_content = content_string[match.start():end_pos + len(end_marker)]
            
            matter_marker = re.search(core.MATTER_MARKER, content_string[match.end():begin_pos])
            declared_matter = matter_marker[1] if matter_marker else ""
            matter = declared_matter
            if re.match(r"Appendix\s+[A-Z](?:[.:\s]|$)", name):
                matter = "appendix"
            elif command == r"\part*" and name.casefold() == "back matter":
                matter = "backmatter"
            sections.append({
                'command': command,
                'name': name,
                'level': level,
                'content': full_content,
                'start_pos': match.start(),
                'begin_pos': begin_pos,
                'end_pos': end_pos + len(end_marker),
                'matter': matter,
                'declared_matter': declared_matter,
                'children': [],
                'child_files': []  # Track children file names
            })
    
    # Build hierarchy first
    root = {'command': 'document', 'name': 'index', 'level': -1, 'content': '', 'children': [], 'child_files': []}
    
    if not sections:
        root['content'] = content_string
        return root
    
    stack = [root]
    
    for section in sections:
        # Pop stack until we find the parent
        while len(stack) > 1:
            parent = stack[-1]
            if 'end_pos' in parent and section['end_pos'] <= parent['end_pos']:
                break
            stack.pop()
        
        # Add to parent's children
        parent = stack[-1]
        if (parent.get("declared_matter") == section["declared_matter"]
                and section["matter"] == section["declared_matter"]):
            section["matter"] = parent["matter"]
        parent['children'].append(section)
        stack.append(section)
    
    top_level_sections = root['children']

    if not top_level_sections:
        root['content'] = content_string
        return root

    # Preamble (content before first numbered top-level section, which may
    # include unnumbered sections like \chapter*{Authors}) goes to the
    # root/index file via root['content'].
    if top_level_sections[0]['start_pos'] > 0:
        root['content'] = content_string[:top_level_sections[0]['start_pos']]

    # Attach inter-section and epilogue content to the preceding numbered
    # section so it appears in that section's file rather than being lost.
    for i, section in enumerate(top_level_sections):
        if i + 1 < len(top_level_sections):
            section['content'] += content_string[section['end_pos']:top_level_sections[i + 1]['start_pos']]

    top_level_sections[-1]['content'] += content_string[top_level_sections[-1]['end_pos']:]

    # content_chunks used only by verify_content_integrity
    content_chunks = [('preamble', root['content'])] if root['content'] else []
    for section in top_level_sections:
        content_chunks.append(('section', section))
    root['content_chunks'] = content_chunks
    return root

def _get_section_own_content(section):
    """Return content before the first child's DEF marker."""
    content = section['content']
    children = section.get('children', [])
    if not children:
        return content
    first_child = children[0]
    def_marker = (f"<!-- {core.SEC_DEF_SPLITTER}{first_child['command']}"
                  f"{core.SEC_DEF_SPLITTER}{first_child['name']}{core.SEC_DEF_SPLITTER} -->")
    pos = content.find(def_marker)
    return content[:pos] if pos != -1 else content


def _get_inter_and_trailing_content(section):
    """Return content between/after children: unnumbered sections, post-child text."""
    content = section['content']
    children = section.get('children', [])
    if not children:
        return ''
    own_end = (f"<!-- {core.SEC_PREFIX_END}{section['command']}{section['name']} -->"
               if section.get('command') not in (None, 'document') else '')
    parts = []
    for i, child in enumerate(children):
        end_marker = f"<!-- {core.SEC_PREFIX_END}{child['command']}{child['name']} -->"
        end_pos = content.rfind(end_marker)
        if end_pos == -1:
            continue
        start = end_pos + len(end_marker)
        if i + 1 < len(children):
            next_child = children[i + 1]
            next_def = (f"<!-- {core.SEC_DEF_SPLITTER}{next_child['command']}"
                        f"{core.SEC_DEF_SPLITTER}{next_child['name']}{core.SEC_DEF_SPLITTER} -->")
            end = content.find(next_def, start)
            if end == -1:
                end = len(content)
        else:
            end = len(content)
        chunk = content[start:end]
        if own_end:
            chunk = chunk.replace(own_end, '')
        chunk = chunk.strip()
        if chunk:
            parts.append(chunk)
    return '\n\n'.join(parts)

_MARKED_HEADING = re.compile(
    rf"(?P<marker><!-- {core.SEC_DEF_SPLITTER}(?P<command>\\[a-z]+\*?){core.SEC_DEF_SPLITTER}"
    rf"[^\n]* -->\n(?:{core.MATTER_MARKER}\n)?<!-- {core.SEC_PREFIX_BEGIN}[^\n]* -->"
    r"\n+(?:\([^\n]*\)=\n)*)(?P<hashes>#{1,6}) "
)


def _normalize_page_headings(content, base_level, first_level):
    hierarchy = []

    def normalize(match):
        rank = SECTION_HIERARCHY[match["command"]]
        while hierarchy and hierarchy[-1] >= rank:
            hierarchy.pop()
        if not hierarchy and rank > base_level:
            hierarchy.append(base_level)
        level = min(6, first_level + len(hierarchy))
        hierarchy.append(rank)
        return match["marker"] + "#" * level + " "

    return _MARKED_HEADING.sub(normalize, content)


def write_section_files(section, output_folder, max_depth, current_depth=0, output_suffix=".md",
                        append_toc=None, *, root_has_title=False, used_filenames=None):
    """
    Recursively write section and its children to files.
    
    Args:
        section (dict): Section structure
        output_folder (str): Output directory
        max_depth (int): Maximum splitting depth
        current_depth (int): Current recursion depth
        output_suffix (str): File extension
        append_toc (list): Extra filenames to append to this section's toctree
        
    Returns:
        str: Filename of created file (without extension)
    """
    os.makedirs(output_folder, exist_ok=True)
    is_root = section.get('command') == 'document'
    if used_filenames is None:
        used_filenames = {"index", "references", "search", "genindex"}
    basename = string_to_filename(section['name'])
    filename = basename
    if not is_root:
        suffix = 2
        while filename.casefold() in used_filenames:
            filename = f"{basename}_{suffix}"
            suffix += 1
        used_filenames.add(filename.casefold())
    section['filename'] = filename
    filepath = os.path.join(output_folder, filename + output_suffix)
    
    should_split = current_depth < max_depth and bool(section['children'])
    extra_toc = append_toc or []

    def page_content(content):
        base_level = section.get("base_level", section["level"])
        if is_root and section["children"]:
            base_level = section["children"][0]["level"]
        return _normalize_page_headings(content, base_level, 2 if is_root and root_has_title else 1)

    with open(filepath, 'w', encoding='utf-8') as f:
        if should_split or extra_toc:
            # Own content: for root use its content (preamble); for sections
            # use content before the first child's DEF marker.
            if section.get('command') == 'document':
                own_content = section.get('content', '')
            else:
                own_content = _get_section_own_content(section)
            if own_content.strip():
                f.write(page_content(own_content).strip() + "\n\n")

            child_files = []
            for child in section['children']:
                child_filename = write_section_files(
                    child,
                    output_folder,
                    max_depth,
                    current_depth + 1,
                    output_suffix,
                    used_filenames=used_filenames,
                )
                child_files.append(child_filename)

            section['child_files'] = child_files

            entries = []
            for child, child_filename in zip(section["children"], child_files):
                matter = child.get("matter", "")
                entries.append(("" if matter == section.get("matter", "") else matter, child_filename))
            extra_matter = "backmatter" if entries and entries[-1][0] == "backmatter" else ""
            entries.extend((extra_matter, filename) for filename in extra_toc)
            # Keep LaTeX's numbers and group each book division in the navigation.
            for matter, group in groupby(entries, key=lambda entry: entry[0]):
                f.write("```{toctree}\n:maxdepth: 2\n")
                if matter in core.MATTER_CAPTIONS:
                    f.write(f":caption: {core.MATTER_CAPTIONS[matter]}\n")
                f.write("\n")
                for _, child_file in group:
                    f.write(f"{child_file}\n")
                f.write("```\n\n")

            # Write content that lives between/after numbered children:
            # unnumbered sections (\section*), trailing text, appended
            # inter-section content from split_by_sections.
            if section.get('command') != 'document':
                trailing = _get_inter_and_trailing_content(section)
                if trailing.strip():
                    f.write("\n" + page_content(trailing).strip() + "\n")
        else:
            # Leaf section â€” write full content.
            f.write(page_content(section['content']).strip() + "\n")
    
    print(f"Created: {filepath}")
    return filename

def reconstruct_content_from_structure(section):
    """
    Recursively reconstruct the full content from a section structure.
    
    Args:
        section (dict): Section structure with content and children
        
    Returns:
        str: Reconstructed content
    """
    if section.get('command') == 'document' and 'content_chunks' in section:
        reconstructed = ''
        for chunk_type, chunk_data in section['content_chunks']:
            if chunk_type == 'section':
                reconstructed += chunk_data['content']
            else:
                reconstructed += chunk_data
        return reconstructed
    
    return section.get('content', '')

def verify_content_integrity(original_content, structure):
    """
    Verify that the split structure contains all original content.
    
    Args:
        original_content (str): Original document string
        structure (dict): Parsed section structure
        
    Returns:
        tuple: (is_valid, message, stats)
    """
    reconstructed = reconstruct_content_from_structure(structure)
    
    stats = {
        'original_length': len(original_content),
        'reconstructed_length': len(reconstructed),
        'difference': len(original_content) - len(reconstructed),
        'match': original_content == reconstructed
    }
    
    if stats['match']:
        message = "Content integrity verified: All content preserved!"
        is_valid = True
    else:
        message = f"Content mismatch: {stats['difference']} character difference"
        is_valid = False
        
        # Find where they differ
        for i, (c1, c2) in enumerate(zip(original_content, reconstructed)):
            if c1 != c2:
                start = max(0, i - 50)
                end = min(len(original_content), i + 50)
                message += f"\n  First difference at position {i}:"
                message += f"\n  Original: ...{original_content[start:end]}..."
                message += f"\n  Reconstructed: ...{reconstructed[start:end]}..."
                break
    
    return is_valid, message, stats

def split_document_to_files(document_md, output_folder, depth=2, output_suffix=".md", verify=True,
                            *, project_title=None, include_bibliography=True, single_page=False):
    """
    Main function to split document tree into hierarchical MyST files.
    
    Each section file will know its child files through the structure.
    
    Args:
        document_md: Document tree object (from string_to_tree)
        output_folder (str): Output directory path
        depth (int): Splitting depth (0=no split, 1=chapter, 2=section, etc.)
        output_suffix (str): File extension
        verify (bool): Verify content integrity after parsing
        
    Returns:
        dict: Root structure with child_files tracking for all sections
        
    Example:
        ```python
        # Convert and split a document
        doc = string_to_tree(latex_string)
        structure = split_document_to_files(doc, "./output", depth=2, verify=True)
        # Each section in structure has 'child_files' list
        ```
    """
    # Convert document to string
    content_string = document_md.to_string(include_footnotes=False)
    
    # Parse hierarchical structure
    root = split_by_sections(content_string, depth, include_book_headings=document_md.latex_numbering)
    
    # Verify content integrity if requested
    if verify:
        is_valid, message, stats = verify_content_integrity(content_string, root)
        print(f"\n{message}")
        print(f"  Original: {stats['original_length']:,} chars")
        print(f"  Reconstructed: {stats['reconstructed_length']:,} chars")
        if not is_valid:
            print("\nWarning: Proceeding with file creation despite content mismatch")
    if depth == 0 or single_page:
        if root["children"]:
            root["base_level"] = min(child["level"] for child in root["children"])
        root["content"] = content_string
        root["children"] = []
    
    # Write files
    metadata = document_md.title_metadata
    if single_page and project_title in (None, "My Project"):
        project_title = book.readable_title(metadata.get("title", "")) or "Article"
    root["project_title"] = project_title
    if project_title:
        title_lines = [f"# {project_title}"]
        title_lines.extend(
            book.readable_title(metadata[name]) for name in ("subtitle", "author")
            if metadata.get(name)
        )
        root["content"] = "\n\n".join(title_lines) + "\n\n" + root["content"]
    write_section_files(root, output_folder, depth, 0, output_suffix,
                        append_toc=["references"] if include_bibliography and not single_page else [],
                        root_has_title=bool(project_title))
    # Footnote definitions must live in the same file as their references.
    definitions = document_md.footnote_definitions()
    def add_notes(section):
        path = Path(output_folder) / (section['filename'] + output_suffix)
        content = path.read_text(encoding="utf-8")
        pending = re.findall(r"\[\^(pytexmd-note-[\w-]+)\]", content)
        included = set()
        while pending:
            name = pending.pop(0)
            if name in included or name not in definitions:
                continue
            included.add(name)
            content += "\n\n" + definitions[name]
            pending.extend(re.findall(r"\[\^(pytexmd-note-[\w-]+)\]", definitions[name]))
        if included:
            path.write_text(content, encoding="utf-8")
        if section.get('child_files'):
            for child in section['children']:
                add_notes(child)
    if definitions:
        add_notes(root)

    # Create a dedicated references page so sphinxcontrib.bibtex renders the
    # bibliography list.
    if include_bibliography:
        author_year = document_md.bibliography_style in {"apa", "apalike", "newapa", "plainnat"}
        style = "plain" if author_year else "alpha" if document_md.bibliography_style in {"alpha", "amsalpha"} else "unsrt"
        root["bibliography_reference_style"] = "author_year" if author_year else "label"
        filename = "index" if single_page else "references"
        refs_path = os.path.join(output_folder, filename + output_suffix)
        with open(refs_path, 'a' if single_page else 'w', encoding='utf-8') as f:
            heading = "##" if single_page else "#"
            title = "Bibliography" if author_year else "References"
            f.write(f"\n\n{heading} {title}\n\n")
            f.write("```{bibliography}\n")
            f.write(f":style: {style}\n")
            if document_md.bibliography_show_all:
                f.write(":all:\n")
            elif document_md.bibliography_extra_keys:
                f.write("\n")
                for key in dict.fromkeys(document_md.bibliography_extra_keys):
                    if re.fullmatch(r"[^\s`]+", key):
                        f.write(key + "\n")
            f.write("```\n")
        print(f"Created: {refs_path}")

    print(f"\nDocument split into files in: {output_folder}")
    return root

def process_string(output_folder: str, string: str, depth=2, output_suffix: str = ".md", verify=True,
                   *, latex_numbering=False, project_title=None, include_bibliography=True, single_page=False,
                   mathjax_macros=None, available_citation_keys=None, external_labels=None, graphics_resolver=None, pdf_labels=None,
                   appendix_counter_formats=None):
    """
    Processes a LaTeX string and writes the document to hierarchical MyST files.
    
    This function converts LaTeX to a document tree, then splits it into multiple
    files based on section hierarchy with automatic content verification.

    Args:
        output_folder (str): The output folder path.
        string (str): The input LaTeX string.
        depth (int, optional): Splitting depth (0=no split, 1=chapter, 2=section, etc.). Defaults to 2.
        output_suffix (str, optional): The file suffix. Defaults to ".md".
        verify (bool, optional): Verify content integrity after parsing. Defaults to True.

    Returns:
        dict: Root structure with child_files tracking for all sections

    Example:
        ```python
        # Process a LaTeX string and split into hierarchical files
        latex = r\"""\\chapter{Intro}\\section{Background}\\subsection{Details}\"""
        structure = process_string("output", latex, depth=2)
        # Creates: output/intro.md with toctree to output/background.md
        ```
    """
    if not isinstance(depth, int) or depth < 0:
        raise ValueError("depth must be a non-negative integer")
    if not isinstance(output_folder, str):
        raise ValueError("output_folder must be a string")
    if not isinstance(string, str):
        raise ValueError("string must be a string")
    
    # Convert LaTeX to document tree
    document = string_to_tree(string, latex_numbering=latex_numbering, mathjax_macros=mathjax_macros,
                              available_citation_keys=available_citation_keys, external_labels=external_labels,
                              graphics_resolver=graphics_resolver, pdf_labels=pdf_labels,
                              appendix_counter_formats=appendix_counter_formats)
    if single_page:
        for match in re.finditer(r"(?m)^[ \t]*\\(title|subtitle|author)\s*(?=\{)", document.source_preamble):
            try:
                value, _ = extended.argument(document.source_preamble[match.end():])
            except ValueError:
                continue
            document.title_metadata.setdefault(match[1], value)
    
    # Split document into hierarchical files with verification
    structure = split_document_to_files(
        document, 
        output_folder, 
        depth=depth, 
        output_suffix=output_suffix,
        verify=verify,
        project_title=project_title,
        include_bibliography=include_bibliography,
        single_page=single_page,
    )
    
    return structure
