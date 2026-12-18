"""Shared attribution for the PyTeXmd theme and generated hubs."""

import re


FOOTER_CREDIT = (
    'Made with <a href="https://www.sphinx-doc.org/">Sphinx</a>, '
    '<a class="muted-link" href="https://github.com/pradyunsg">@pradyunsg</a>\'s '
    '<a href="https://github.com/pradyunsg/furo">Furo</a> and '
    '<a class="muted-link" href="https://github.com/martinpflaum">@martinpflaum</a>\'s '
    '<a href="https://github.com/martinpflaum/pytexmd">PyTeXmd</a>'
)

_PREVIOUS_CREDIT = re.compile(
    r'Made with\s+(?:<a href="https://www\.sphinx-doc\.org/">Sphinx</a>\s+and\s+)?'
    r'(?:<a class="muted-link" href="https://pradyunsg\.me">@pradyunsg</a>\'s\s+)?'
    r'<a href="https://github\.com/pradyunsg/furo">Furo</a>'
    r'|Compiled to HTML with <a href="https://github\.com/martinpflaum/pytexmd">PyTeXmd</a>'
)


def update_footer_credit(content):
    return _PREVIOUS_CREDIT.sub(FOOTER_CREDIT, content, count=1)


def footer_context(app, pagename, templatename, context, doctree):
    context["pytexmd_footer_credit"] = update_footer_credit
