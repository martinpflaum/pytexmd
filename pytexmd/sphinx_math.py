"""Start MathJax downloads early and accelerate equation-heavy pages."""

import html
import json
import posixpath
import re
from urllib.parse import urlsplit

from docutils import nodes


_TEX_REFERENCE = re.compile(r"\\(?:ref|eqref|pageref|autoref)\b")
_LAZY_MATH_SCRIPT = """<script>
window.MathJax = window.MathJax || {};
MathJax.loader = MathJax.loader || {};
MathJax.loader.load = MathJax.loader.load || [];
if (!MathJax.loader.load.includes('ui/lazy')) MathJax.loader.load.push('ui/lazy');
MathJax.options = MathJax.options || {};
if (MathJax.options.lazyMargin === undefined) MathJax.options.lazyMargin = '400px';
</script>"""


def _can_typeset_lazily(app, doctree):
    # MathJax's lazy extension cannot resolve all native TeX forward references.
    # Sphinx's ordinary HTML equation cross-references do not have this issue.
    from sphinx.ext.mathjax import MATHJAX_URL

    if doctree is None or app.config.mathjax_path != MATHJAX_URL:
        return False
    expressions = [*doctree.findall(nodes.math), *doctree.findall(nodes.math_block)]
    if len(expressions) < 40 or any(_TEX_REFERENCE.search(node.astext()) for node in expressions):
        return False
    configuration = [getattr(app.config, name, None) for name in ("mathjax3_config", "mathjax4_config")]
    return not _TEX_REFERENCE.search(json.dumps(configuration))


def configure_mathjax_loading(app, pagename, templatename, context, doctree):
    """Move Sphinx's deferred MathJax script into the head on math pages."""
    if app.builder.format != "html" or app.builder.math_renderer_name != "mathjax":
        return
    path = getattr(app.config, "mathjax_path", "")
    if not path:
        return
    filename = path if "://" in path else posixpath.join("_static", path)
    scripts = context.get("script_files", [])
    renderer = next((script for script in scripts if getattr(script, "filename", None) == filename), None)
    if renderer is None:
        return

    head = []
    url = urlsplit(path)
    if url.scheme in {"http", "https"} and url.netloc:
        origin = html.escape(f"{url.scheme}://{url.netloc}", quote=True)
        head.append(f'<link rel="preconnect" href="{origin}" crossorigin>')

    # Preserve the loading order for custom or legacy MathJax configuration.
    if ("defer" in renderer.attributes and not getattr(app.config, "mathjax2_config", None)
            and not getattr(app.config, "mathjax_config_path", None)):
        configs = [script for script in scripts
                   if not getattr(script, "filename", None)
                   and getattr(script, "attributes", {}).get("body", "").startswith("window.MathJax = ")]
        head.extend(context["js_tag"](script) for script in configs)
        if _can_typeset_lazily(app, doctree):
            head.append(_LAZY_MATH_SCRIPT)
        head.append(context["js_tag"](renderer))
        context["script_files"] = [script for script in scripts if script != renderer and script not in configs]

    context["pytexmd_mathjax_head"] = "\n".join(head)
