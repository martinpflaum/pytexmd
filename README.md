# PyTeXmd

PyTeXmd converts LaTeX books and articles to MyST Markdown and HTML. It
provides a Python API and command-line tools for conversion, Sphinx website
generation, and hosting libraries of mathematical documents.

**[Read the full documentation](https://pytexmd.readthedocs.io/en/latest/)** ·
[PyPI](https://pypi.org/project/pytexmd/) ·
[GitHub](https://github.com/martinpflaum/pytexmd)

## Documentation

- [Convert LaTeX with Python or the CLI](https://pytexmd.readthedocs.io/en/latest/code_usage.html)
- [Publish websites on GitLab Pages](https://pytexmd.readthedocs.io/en/latest/hosting.html)
- [Mathematical showcase](https://pytexmd.readthedocs.io/en/latest/showcase.html) — rendered theorems, equations, tables, TikZ diagrams, and theme previews
- [API reference](https://pytexmd.readthedocs.io/en/latest/pytexmd.html)

## Installation

Install PyTeXmd from PyPI. The package supports Python 3.11 and newer.

```bash
pip install --upgrade pytexmd
```

TikZ image generation also requires external TeX tools:

- Linux: install TeX Live with TikZ and one supported converter, for example
  `texlive-latex-extra texlive-pictures ghostscript`.
- Windows: install MiKTeX with TikZ. PyTeXmd detects standard MiKTeX user and
  system installations and can use MiKTeX's `mgs.exe` converter.

## Windows And Linux Compatibility

PyTeXmd uses canonical absolute filesystem
paths internally and POSIX document paths for Sphinx navigation and browser
URLs. Project paths may contain spaces or Unicode and may be supplied with `~`
on Linux.

- Windows: standard MiKTeX user/system locations and Ghostscript/MiKTeX
  converters are detected in addition to normal `PATH` lookup.
- Linux: TeX Live, Ghostscript, `pdf2svg`, and Netpbm tools are discovered from
  `PATH`.

GitHub Actions runs the test suite and distribution build on Windows and Ubuntu
with Python 3.11 and 3.13. Generated section filenames avoid Windows device
names, while metadata and bibliography filenames are emitted as safe Python
literals in Sphinx configuration.

## Convert LaTeX with Python or the CLI

Build a single article or a book with separate chapter and section pages.

```bash
pytexmd paper.tex build/paper --article
pytexmd book.tex build/book --depth 3 --latex-numbering --html --project_name "My Book"
```

The generated HTML starts at `build/paper/build/html/index.html` or
`build/book/build/html/index.html`. The corresponding Sphinx sources live in
each output directory's `source/` folder.

### Python API

```python
from pytexmd.core import process_file
from pytexmd.sphinx_doc import make_html

process_file("book.tex", "build/book", depth=3, project_name="My Book",
             latex_numbering=True)
make_html("build/book", raise_on_error=True)

process_file("paper.tex", "build/paper", single_page=True)
make_html("build/paper", raise_on_error=True)
```

Pass `pdf_aux_file="paper.aux"` in Python or `--pdf-aux-file paper.aux` on
the CLI to use literal reference numbers from the matching PDF build.

### Use the PyTeXmd Sphinx theme

Install PyTeXmd in your Sphinx build environment and select the theme in
`conf.py`.

```python
extensions = ["pytexmd.sphinx_theme"]  # retain your other extensions
html_theme = "pytexmd"
```

The reading theme offers Seasonal, Light, and Dark modes. Seasonal follows
the local calendar with winter, Christmas, spring, summer, and autumn
designs. Set `html_theme_options = {"pytexmd_preview_seasons": True}` to
preview every seasonal theme throughout the year.

## Publish websites and hubs

The [GitLab Pages hosting guide](https://pytexmd.readthedocs.io/en/latest/hosting.html)
includes pipeline examples for standalone articles, books, and libraries.

### Combine Sphinx projects into one website

`pytexmd-hub` imports existing Sphinx HTML builds into a static library
website with shared reading themes and navigation back to the hub. It accepts
Sphinx project roots, `build/html` directories, or a directory containing
several projects.

```bash
pytexmd-hub path/to/sites --output path/to/website --config path/to/hub.json
```

### Build a hub directly from Git repositories

`pytexmd-hub-build hub.json --output public --cache .pytexmd-cache` clones
LaTeX projects, converts them with PyTeXmd, builds their Sphinx HTML, and
assembles a static hub.

```json
{
  "hub": {
    "version": 1,
    "title": "My library",
    "tagline": "Research notes and books",
    "logo": "branding/logo.png"
  },
  "repositories": {
    "sample-book": {
      "version": 1,
      "repository": "https://gitlab.example.com/library/sample-book.git",
      "main_tex": "book/main.tex",
      "title": "Sample Book",
      "mathjax_macros": {"RR": "\\mathbb{R}"}
    }
  }
}
```

Change a book’s `version` to reconvert it or change `hub.version` to
reconvert all books. A cache miss also rebuilds the affected book. Preserve
the cache directory between CI jobs and publish `public/` as a static site
or GitLab Pages artifact. Set an optional `ref` to pin a commit, tag, or
branch. With no ref, a cache miss builds the repository’s default branch.
MathJax macros in each entry extend the built-in defaults.

Set `hub.require_tikz` to `true` to fail the build if a book contains a
TikZ source fallback or a missing diagram image. The error lists the affected
HTML pages. Install the TeX packages used by the books on the runner.

Use the optional `latex_search_paths` list at the top level or on an
individual repository to find shared includes, styles, and bibliographies.
Each entry is a directory relative to the manifest or a Git repository with
an ordered list of directories relative to its checkout.

```json
{
  "latex_search_paths": [
    "local-tex",
    {
      "repository": "https://gitlab.com/LibriScientiae/LiSciTools.git",
      "ref": "master",
      "paths": ["liscistyle", "lmlib"]
    }
  ]
}
```

The book's own files take precedence, followed by its per-book search paths
and then the shared paths. An ambiguous bare include within a shared directory
is reported with its matches. Specify a relative path to select one. Shared
bibliographies are imported by name from `\bibliography` or
`\addbibresource`, and the folders are available to TeX during the HTML build.
Changing the search list or dependency ref invalidates affected cached books.
Pin a dependency commit for reproducible builds, or bump book versions to
refresh builds after a dependency branch moves.

For includes such as `\input{../Companion/sections/example}`, set the book's
`source_dependencies` to
`{"Companion": {"repository": "https://example.com/companion.git"}}`.
Each key names a directory beside the book checkout. Each dependency also
accepts an optional `ref`.

Hub builds preserve LaTeX numbering by default. Book divisions declared with
`\frontmatter`, `\mainmatter`, `\appendix`, or `\backmatter` get separate
table-of-contents groups. For print builds that use custom numbering, set
`pdf_aux_file` to the matching LaTeX build's auxiliary file path in the book
checkout. The converter reads literal label numbers from that file without
executing TeX. Unlabeled items still use the converter's counter rules.
`appendix_counter_formats` can override counter formats at `\appendix` when the
published PDF uses a different appendix convention from the repository source.
The pipeline also enables dark diagram variants by default.

Hub branding supports `logo`, `stylesheet`, `title`, `tagline`, `footer`,
`source_url`, `source_label`, `hero_mark`, `hero_eyebrow`, `browse_label`,
`collection_kicker`, `collection_title`, and `collection_description`.
Logo and stylesheet paths are relative to the JSON file. Git and the TeX
tools needed by the books must be available on the runner.

The original projects are not changed. Their built HTML and assets are copied
to `website/books/<project>/`, so the output directory can be deployed directly
to any static web host. Metadata is read from literal `project` and `author`
assignments in `source/conf.py` without executing the configuration. An optional
JSON configuration supplies the hub title, tagline, footer, source link, and
per-project subject, description, author, URL slug, order, and PDF:

```json
{
  "title": "Libri Mathematicae",
  "tagline": "Free mathematics books, typeset from LaTeX.",
  "dark_diagrams": {
    "enabled": true,
    "chroma": 1.35,
    "default_mode": "dark"
  },
  "projects": {
    "CRingProject": {
      "subject": "Commutative algebra",
      "description": "A collaborative textbook on commutative algebra.",
      "pdf": "../CRingProject/CRingProject.pdf",
      "order": 1
    }
  }
}
```

Project keys are the Sphinx project directory names. Relative PDF paths are
resolved from the JSON file. Missing PDFs produce a warning and are omitted.

`dark_diagrams` is optional and defaults to disabled when assembling a hub
directly from already-built sites. When enabled, the hub creates
`NAME.dark.png` or `NAME.dark.svg` beside copied TikZ images and local SVG
illustrations. Originals remain unchanged. The transform converts sRGB to OKLCH,
inverts lightness, preserves hue, multiplies chroma by `chroma` (default
`1.35`), and preserves alpha; colors outside the sRGB gamut are clipped. With
`default_mode: "dark"` (the default), dark variants are selected automatically
whenever the effective theme is dark, with no separate button or stored
preference. Light and Christmas modes always use originals. For backward compatibility,
`default_mode: "light"` (or its alias `original`) keeps originals even in dark
mode. Unsupported or failed conversions retain their light images.

The book navigation bar starts visible, hides while scrolling down beyond the
top 80 pixels, and returns when scrolling up, approaching the top, or receiving
keyboard focus. Its transition is disabled when reduced motion is preferred.

The dependency-free PNG reader supports non-interlaced, non-animated grayscale,
grayscale-alpha, RGB, RGBA, and palette PNGs at their standard bit depths. SVG
hex, `rgb()`/`rgba()`, and CSS named colors in presentation attributes and
styles are supported. Interlaced/animated PNGs, other image formats, external
image URLs, and unrecognized SVG color functions are left unchanged. The
runtime swaps `<img>` `src`/`srcset` values; linked `<picture><source>` elements
are not independently transformed.

For safety, the output must be empty or a previously generated hub. Preview it
locally with `python -m http.server --directory path/to/website`.

### Hub styling for an existing Furo project

Install `pytexmd` in the Sphinx build environment (`pip install pytexmd`) and
add the extension to the project's `conf.py`:

```python
extensions = ["pytexmd.sphinx_hub_book"]  # retain any other extensions
html_theme = "furo"
hub_book_url = "/library/"  # or an absolute https:// URL
hub_book_title = "Library"
hub_book_book_title = "My Book"  # optional; defaults to project
hub_book_source_url = "https://example.org/source"  # optional
hub_book_source_label = "Sources"  # optional
```

Build normally with `sphinx-build -b html source build/html`. The default back
link is `/` and its label is `Home`. URLs must be root-relative (not `//`)
or absolute HTTP(S); root-relative URLs refer to the host root, not the build
directory. The extension adds a navigation bar and the shared hub CSS and JS;
it does not generate a hub, a Books link, or dark diagram variants. It targets
Furo HTML pages, not other themes or non-HTML output. It overrides Furo's
`page.html`; a project overriding that template must integrate the navigation
itself. Existing Furo announcements are retained. The hub importer remains a
separate postprocessing workflow; avoid combining it with this extension.

## Numbering

By default, PyTeXmd preserves manually supplied numbers rather than inserting its own:

```latex
\section{2 Background}
\begin{theorem}[2.3]
The statement.
\end{theorem}
\begin{equation}
x = 1 \tag{2.4}
\end{equation}
```

The theorem's optional title, the equation's `\tag`, and the section title are preserved verbatim.

For an existing LaTeX book, pass `latex_numbering=True` to `pytexmd.process_file` to carry common section, theorem, equation, figure, and table counters into MyST before splitting it into pages. This mode handles shared theorem counters, `\numberwithin`, appendix prefixes, counter adjustments, and explicit equation tags; it does not run arbitrary TeX counter code.

## External References

For `\externaldocument[prefix-]{chapter}`, PyTeXmd reads literal `\newlabel` numbers from `chapter.aux` alongside the input file when available. It does not execute TeX or infer numbers from source. An explicit HTTP(S) URL in `\externaldocument[prefix-]{chapter}[https://example.org/chapter.pdf]` is linked only when the auxiliary record also contains a hyperref anchor. Without a usable URL, the imported number is displayed as plain text. Local labels take precedence.

Projects with a published identifier index can opt in to links by passing `external_label_file` to `pytexmd.process_file` (UTF-8 CSV rows `identifier,full-label`, with `#` comments) and `external_url_template` (HTTP(S), containing exactly one `{id}`). For example, the Stacks Project checkout provides `tags/tags`; pass that file and the URL template `https://stacks.math.columbia.edu/tag/{id}`. These links display the identifier as `Tag ...` unless an auxiliary number is available. Duplicate labels and unsupported auxiliary records are not guessed. References without usable metadata remain unresolved.

## Graphics and TikZ

Inkscape PDF+LaTeX figures referenced with `\import{directory}{figure.pdf_tex}`
or `\input{figure.pdf_tex}` are not compiled by default. A warning and a visible
placeholder are produced, with a clearly marked companion SVG or PDF if available;
the companion may omit labels or layers. For trusted projects, opt in with
`--allow-pdf-tex-compile` on `pytexmd` or pass
`allow_pdf_tex_compile=True` to `process_file`.

When enabled, overlays are rendered to SVG using `pdflatex`, the
`standalone`, `graphicx`, `xcolor`, `transparent`, and AMS packages, and
Poppler's `pdftocairo`. They are compiled in a temporary directory with shell
escape disabled. Paths are resolved relative to the file containing the command,
falling back to the entry file's directory; an immediately
preceding `\def\svgwidth{...}` sets the image width. Rendering failures produce
a warning and a visible placeholder, with a clearly marked companion SVG or PDF
if available. The companion may omit labels or layers. The isolated preamble
does not include project-specific macros or packages.

**Security:** Opted-in PDF+LaTeX compilation and HTML builds containing TikZ
diagrams execute TeX. Only process trusted projects. `-no-shell-escape` and
the temporary working directory are not a sandbox: TeX can read and write files
accessible to the current user, and the subprocess inherits the environment.
The Python API and CLI do not provide isolation from
untrusted input; use an external sandbox if isolation is required.

Ordinary PDF graphics are also converted to SVG with `pdftocairo`, using the
first page unless `\includegraphics[page=N]{...}` selects another. If conversion
fails, PyTeXmd warns and keeps the PDF reference, which browsers may not display
as an inline image.

## Project files

PyTeXmd recursively inventories these extensions below the entry file's folder:

- LaTeX inventory: `.tex`, `.sty`, `.cls`
- Bibliographies: `.bib`, `.bbl`, `.bibtex`, `.biblatex`
- Image inventory: `.png`, `.jpg`, `.jpeg`, `.gif`, `.bmp`, `.tiff`, `.svg`,
  `.pdf`, `.eps`

Only exact `\input{filename}` commands cause source files to be read and expanded.
Nested inputs are supported, but their relative paths are resolved from the main
entry file's folder. If an input resolves outside that folder, bibliography files
beside that external input are also scanned recursively. The converter reports
unresolved inputs and bare-filename collisions.

The inventory is intentionally broader than the files consumed downstream. For
example, images and style files appear because the loader recognizes them, but
they are not currently copied merely because they were found. Commands such as
`\include`, `\includegraphics`, `\bibliography`, and `\addbibresource` are not
parsed as dependency declarations; matching files can still appear because of
the recursive extension scan.

## LaTeX filter coverage

The conversion pipeline includes the following additional filters:

| Content | Supported constructs |
| --- | --- |
| Code | `\verb`, `verbatim`, `verbatim*`, `lstlisting`, `minted`, `\texttt`; listing/minted languages become code-fence languages |
| Links and references | `\href`, `\url`, `\hyperref`, `\autoref`, `\nameref`, and comma-separated `\cref`/`\Cref` targets |
| Notes | `\footnote`, `\footnotemark`, `\footnotetext`, including explicit note identifiers and formatted note bodies |
| Text | `\underline`, `\textsc`, `\textsuperscript`, `\textsubscript`, `\textcolor`, `\colorbox`, and grouped `\color` declarations |
| Blocks | `description`, `quote`, `quotation`, `center`, `flushleft`, `flushright` |
| Floats | `figure`, `figure*`, `table`, `table*`, `subfigure`, `subtable`, and legacy `\subfloat`/`\subfigure` commands |
| Tables | `tabular`, `tabular*`, `tabularx`, `longtable`, column alignment and paragraph widths, `\multicolumn`, positive integer `\multirow`, and common booktabs rules |
| Graphics | `\includegraphics`, width/height, scale, rotation, trim/clip, alt text, and `\graphicspath` resource discovery during file conversion |
| Citations | `\cite`, `\citep`, `\citet`, `\parencite`, `\textcite`, multiple keys, and optional pre/post notes |
| Diagrams | `tikzpicture`, `tikzcd`, inline `\tikz`, document TikZ libraries/styles, and standalone diagrams inside display-math wrappers |

Code and drawing source are protected before comment stripping, macro expansion,
and text/math conversion. Figure and table captions retain handwritten numbering;
labels create anchors without requesting automatic numbering. Footnote definitions
are copied into the generated section files that reference them.

Merged/aligned tables, colors, small capitals, and graphics transforms use HTML/CSS
in the generated MyST. Longtable page-break controls and repeated headers are
collapsed for continuous web pages. Graphics trim uses CSS clipping; it does not
recompute the TeX bounding box. PDF/EPS resources are copied without rasterization.
Listing presentation options such as line numbers are not reproduced. Arbitrary
package-defined columns, color models, and TeX page layout are not fully emulated.

Unsupported source commands and graphics options emit `ConversionWarning`.
Programmatic callers can also inspect `string_to_tree(source).diagnostics` for
structured `construct` and `message` fields. Commands inside protected code,
mathematics, and drawings are excluded from unsupported-command diagnostics.

A generated theorem block uses standard MyST syntax:

```md
:::{admonition} Theorem 2.7
:class: pytexmd-admonition theorem
:name: theorem-example

The theorem statement.
:::

See {ref}`theorem-example`.
```
