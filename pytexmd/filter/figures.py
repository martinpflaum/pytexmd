"""MyST filters for floats, graphics and simple LaTeX tables.

Captions remain literal unless optional LaTeX numbering supplies a number.
"""

import re
import html

from .core import Element, Searcher, LabelType, label_call, Document, RawText
from .splitting import begin_end_split, split_on_first_brace, first_char_brace


def optional_argument(content):
    if first_char_brace(content, "["):
        return split_on_first_brace(content, "[", "]")
    return "", content


class FloatElement(Element):
    def __init__(self, content, parent, kind, *, legacy_subfigure=False):
        super().__init__(content, parent)
        self.kind = kind.rstrip("*")
        self.legacy_subfigure = legacy_subfigure
        self.number = None

    def _after_finish_up(self):
        self.fence = ":" * max(3, self._max_child_colon_count + 1)
        if self.parent is not None:
            self.parent._propagate_colon_count(len(self.fence))

    def to_string(self):
        # A trailing MyST label inside a float has no following target and
        # disappears from the HTML. Attach the labels to the float itself.
        anchors = "".join(f"({node.target})=\n" for node in self.all_childs()
                          if isinstance(node, FloatLabel) and node.owner is self)
        content = "".join(child.to_string() for child in self.children)
        return (f"\n\n{anchors}{self.fence}{{container}} pytexmd-{self.kind}\n\n"
                f"{content.strip()}\n\n{self.fence}\n\n")


class FloatSearcher(Searcher):
    pattern = re.compile(r"\\begin\{(figure\*?|subfigure|table\*?|subtable|wrapfigure|sidewaysfigure\*?|sidewaystable\*?|algorithm)\}")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        kind = match.group(1)
        pre, content, post = begin_end_split(
            string, rf"\begin{{{kind}}}", rf"\end{{{kind}}}")
        _, content = optional_argument(content)
        if kind == "wrapfigure":
            from .extended import argument, optional, report
            _, content = argument(content)  # placement
            _, content = optional(content)  # overhang
            _, content = argument(content)  # width
            report(parent.search_class(Document), "wrapfigure",
                   "Text wrapping and float layout are not reproduced")
            kind = "figure"
        elif kind.startswith("sideways"):
            from .extended import report
            report(parent.search_class(Document), kind,
                   "Sideways float rotation is not reproduced")
            kind = kind.removeprefix("sideways")
        elif kind in ("subfigure", "subtable"):
            _, content = split_on_first_brace(content)  # LaTeX layout width
        return pre, FloatElement(content, parent, kind), post


class CaptionSearcher(Searcher):
    pattern = re.compile(r"\\caption(\*)?(?![a-zA-Z])")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        match = self.pattern.search(string)
        _, rest = optional_argument(string[match.end():])
        caption, post = split_on_first_brace(rest)
        return string[:match.start()], CaptionElement(caption, parent, bool(match[1])), post


class CaptionSetupSearcher(Searcher):
    pattern = re.compile(r"\\captionsetup(?![a-zA-Z])")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        from .core import RawText
        from .extended import argument, optional, report
        match = self.pattern.search(string)
        _, rest = optional(string[match.end():])
        _, post = argument(rest)
        report(parent.search_class(Document), r"\captionsetup",
               "Caption formatting options are not reproduced")
        return string[:match.start()], RawText("", parent), post


class CaptionElement(Element):
    def __init__(self, content, parent, starred=False):
        super().__init__(content, parent)
        self.starred = starred
        self.number = None
        self.kind = None

    def to_string(self):
        prefix = ""
        if self.kind in ("subfigure", "subtable"):
            prefix = f"({self.number}) "
        elif self.number is not None:
            prefix = f"{self.kind.title()} {self.number}: "
        return "\n\n" + prefix + "".join(c.to_string() for c in self.children).strip() + "\n\n"


class FloatLabel(RawText):
    def __init__(self, parent, target, owner, emit_anchor=True):
        super().__init__(f"\n\n({target})=\n" if emit_anchor and not isinstance(owner, FloatElement) else "", parent)
        self.target = target
        self.owner = owner


class FloatLabelSearcher(Searcher):
    def position(self, string):
        return string.find(r"\label{")

    def split_and_create(self, string, parent):
        from .core import RawText
        from .enumitem import EnumerationItem
        from .tables import Table
        from .text import ParaElement, TheoremElement

        pre, rest = string.split(r"\label", 1)
        label, post = split_on_first_brace(rest)
        owner = parent.search_on_func(lambda node: isinstance(node, FloatElement)
                                      or isinstance(node, Table) and node.longtable)
        item = parent.search_class(EnumerationItem)
        if owner is None and item is not None:
            target = label_call(label.strip(), LabelType.ENUMERATION_ITEM, item.enum_item.strip(), owner=parent)
            item.additional_targets.append(target)
            return pre, FloatLabel(parent, target, None, emit_anchor=False), post
        statement = parent.search_on_func(lambda node: isinstance(node, (ParaElement, TheoremElement)))
        if owner is None and statement is not None:
            target = label_call(label, LabelType.SECTION_LIKE, owner=parent)
            statement.body_labels.append(target)
            if parent.search_class(Document).latex_numbering:
                return pre, FloatLabel(parent, target, owner, emit_anchor=False), post
            return pre, RawText("", parent), post
        title = owner.kind if isinstance(owner, FloatElement) else "table" if owner is not None else "reference"
        target = label_call(label, LabelType.FLOAT, title, owner=parent)
        parent.search_class(Document).label_owners[target] = owner
        return pre, FloatLabel(parent, target, owner), post


class GraphicsSearcher(Searcher):
    pattern = re.compile(r"\\includegraphics\*?(?![a-zA-Z])")

    def position(self, string):
        match = self.pattern.search(string)
        return match.start() if match else -1

    def split_and_create(self, string, parent):
        from .core import RawText
        from .extended import report
        match = self.pattern.search(string)
        options, rest = optional_argument(string[match.end():])
        path, post = split_on_first_brace(rest)
        settings = []
        styles = []
        from .tables import split_top_level
        document = parent.search_class(Document)
        for option in split_top_level(options, ","):
            key, _, value = option.strip().partition("=")
            value = value.strip().strip("{}")
            if key in ("width", "height"):
                relative = re.fullmatch(r"([\d.]*)\\(?:textwidth|linewidth|columnwidth)", value)
                if relative and key == "width":
                    value = f"{float(relative.group(1) or 1) * 100:g}%"
                if re.fullmatch(r"[\d.]+(?:%|px|pt|cm|mm|in|em|ex)", value):
                    settings.append(f":{key}: {value}")
                else:
                    report(document, "\\includegraphics", f"Unsupported {key}: {value}")
            elif key == "scale" and re.fullmatch(r"[\d.]+", value):
                settings.append(f":scale: {float(value) * 100:g}%")
            elif key == "angle" and re.fullmatch(r"-?[\d.]+", value):
                styles.append(f"transform: rotate({-float(value):g}deg)")
            elif key == "trim":
                dimensions = value.split()
                if len(dimensions) == 4 and all(re.fullmatch(r"-?[\d.]+(?:pt|cm|mm|in|px)?", d) for d in dimensions):
                    left, bottom, right, top = [d if re.search(r"[a-z]", d) else d + "pt" for d in dimensions]
                    styles.append(f"clip-path: inset({top} {right} {bottom} {left})")
                else:
                    report(document, "\\includegraphics", "Unsupported trim dimensions")
            elif key == "alt":
                settings.append(":alt: " + value.replace("\n", " "))
            elif key not in ("", "clip", "keepaspectratio"):
                report(document, "\\includegraphics", f"Unsupported graphics option: {key}")
        output = f"\n\n```{{image}} {path}\n" + "\n".join(settings) + "\n```\n\n"
        if styles:
            output = '<div style="' + html.escape("; ".join(styles), quote=True) + '">\n\n' + output + '\n</div>\n\n'
        return string[:match.start()], RawText(output, parent), post


def get_all_filters():
    from .text import TikzSearcher, InlineTikz
    from .tables import TableSearcher
    from .extended import SubfloatSearcher
    return [FloatSearcher(), SubfloatSearcher(), TikzSearcher(), InlineTikz, GraphicsSearcher(),
            TableSearcher(), CaptionSearcher(), CaptionSetupSearcher()]
