# PyTeXmd

Pytexmd is a Python package designed to translate LaTeX documents to Markdown MyST and HTML. It provides utilities for filtering content, loading files, and integrating with Sphinx documentation. 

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

For an existing LaTeX book, use `pytexmd-html --latex-numbering` to carry common section, theorem, equation, figure, and table counters into MyST before splitting it into pages. This mode handles shared theorem counters, `\numberwithin`, appendix prefixes, counter adjustments, and explicit equation tags; it does not run arbitrary TeX counter code. Pass the same option to the HTML CLI when running it as `python -m app.PytexmdConverter.cli`.

## External References

For `\externaldocument[prefix-]{chapter}`, PyTeXmd reads literal `\newlabel` numbers from `chapter.aux` alongside the input file when available. It does not execute TeX or infer numbers from source. An explicit HTTP(S) URL in `\externaldocument[prefix-]{chapter}[https://example.org/chapter.pdf]` is linked only when the auxiliary record also contains a hyperref anchor. Without a usable URL, the imported number is displayed as plain text. Local labels take precedence.

Projects with a published identifier index can opt in to links using `--external-label-file` (UTF-8 CSV rows `identifier,full-label`, with `#` comments) and `--external-url-template` (HTTP(S), containing exactly one `{id}`). For example, the Stacks Project checkout provides `tags/tags`; pass `--external-label-file path/to/tags/tags --external-url-template 'https://stacks.math.columbia.edu/tag/{id}'`. These links display the identifier as `Tag ...` unless an auxiliary number is available. Duplicate labels and unsupported auxiliary records are not guessed. References without usable metadata remain unresolved.

## Documentation

- **Full Documentation**: [pytexmd.readthedocs.io](https://pytexmd.readthedocs.io/en/latest/index.html)
- **GitHub Repository**: [github.com/martinpflaum/pytexmd](https://github.com/martinpflaum/pytexmd)

## Installation

To install the required dependencies for pytexmd, run:

```bash
pip install -r requirements.txt
```

TikZ image generation also requires external TeX tools:

- Linux: install TeX Live with TikZ and one supported converter, for example
  `texlive-latex-extra texlive-pictures ghostscript`.
- Windows: install MiKTeX with TikZ. PyTeXmd detects standard MiKTeX user and
  system installations and can use MiKTeX's `mgs.exe` converter.

The desktop UI uses Tkinter. It is included with standard Windows Python
installations. On Debian/Ubuntu, install it with `sudo apt install python3-tk`.

## Windows And Linux Compatibility

PyTeXmd, PytexmdConverter, and PytexmdEditor use canonical absolute filesystem
paths internally and POSIX document paths for Sphinx navigation and browser
URLs. Project paths may contain spaces or Unicode and may be supplied with `~`
on Linux. Editor projects can be opened by selecting the project root,
`source/`, or `build/html/`; roots named `source` or `html` are supported.

- Windows: standard MiKTeX user/system locations and Ghostscript/MiKTeX
  converters are detected in addition to normal `PATH` lookup.
- Linux: TeX Live, Ghostscript, `pdf2svg`, and Netpbm tools are discovered from
  `PATH`. Tk applications require a graphical display and the distribution's
  Tkinter package.
- Headless systems can use `pytexmd-html` and `pytexmd-editor PROJECT
  --no-browser` without starting the converter GUI.

GitHub Actions runs the test suite and distribution build on Windows and Ubuntu
with Python 3.11 and 3.13. Generated section filenames avoid Windows device
names, while metadata and bibliography filenames are emitted as safe Python
literals in Sphinx configuration.

## Python Usage Example

Generate a complete Furo HTML site from a LaTeX entry file with the application:

```bash
pytexmd-html path/to/main.tex output/site --depth 3 --project-name "My Project" --author "Author" --version "1.0" --open
```

If pytexmd is not installed, you can run the converter directly from the
repository root without installing the package:

```bash
python -m app.PytexmdConverter.cli path/to/main.tex output/site --depth 3 --project-name "My Project"
```

The Markdown and Sphinx sources are written to `output/site/source`. The HTML
entry point is `output/site/build/html/index.html`. TikZ diagrams are rendered
through `sphinxcontrib-tikz` when a supported TeX installation and converter are
available.

### Combine Sphinx projects into one website

`pytexmd-hub` imports existing Sphinx HTML builds into a standalone static
website with a documentation-style landing page, coordinated light, dark, and Christmas
themes, and a persistent link back to the hub on every book page. The hub's
**Theme** button cycles through light and dark, with Christmas added during its seasonal window, and shares its
preference with Furo's book theme toggle. It accepts Sphinx project roots,
`build/html` directories, or a directory containing several projects:

Hub and book backgrounds also use subtle seasonal accents on December 1-26
and from Good Friday through Easter Monday (Western Gregorian Easter), inclusive.
Dates use the visitor's local calendar and refresh when the page becomes visible;
the selected theme is unchanged. Christmas can be selected December 1-26
inclusive. Outside that window, a saved Christmas preference displays Auto.
A small Santa hat appears only on December 24-26. These dates use the visitor's local time.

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

`dark_diagrams` is optional and disabled by default. When enabled, the hub
creates `NAME.dark.png` or `NAME.dark.svg` beside copied TikZ PNG/SVG images
(images whose alt text is `Figure made with TikZ` or whose source path contains
`/tikz-`). Originals remain unchanged. The transform converts sRGB to OKLCH,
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

Use `--hub-url` and `--hub-title` with `pytexmd-html` when generating an
individual Sphinx site that should link to an existing hub instead.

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

Inkscape PDF+LaTeX figures referenced with `\import{directory}{figure.pdf_tex}`
or `\input{figure.pdf_tex}` are not compiled by default. A warning and a visible
placeholder are produced, with a clearly marked companion SVG or PDF if available;
the companion may omit labels or layers. For trusted projects, opt in with
`--allow-pdf-tex-compile` on either `pytexmd-html` or `python -m pytexmd.cli`,
or pass `allow_pdf_tex_compile=True` to `process_file` or `generate_html`.
The desktop interface does not expose this opt-in.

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
The Python API, CLI, and graphical interfaces do not provide isolation from
untrusted input; use an external sandbox if isolation is required.

Ordinary PDF graphics are also converted to SVG with `pdftocairo`, using the
first page unless `\includegraphics[page=N]{...}` selects another. If conversion
fails, PyTeXmd warns and keeps the PDF reference, which browsers may not display
as an inline image.

For the desktop interface, run:

```bash
pytexmd-gui
```

If pytexmd is not installed, you can start the desktop interface directly from
the repository root without installing the package:

```bash
python -m app.PytexmdConverter.gui
```

Choose the main `.tex` file and output folder, enter the project metadata, and
select **Generate HTML**. The interface shows live build output and can open the
completed site automatically.

### Detected Project Files

After an entry file is selected, PytexmdConverter scans it in the background and
lists every detected file in the **Detected project files** tab. The table shows
the file category, canonical absolute path, and exact detection mechanism. The
converter switches to this tab automatically when scanning completes so missing
dependencies and name collisions are immediately visible.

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

Hover over or select the **?** beside **LaTeX entry file** for the external-folder
rule and an example such as `\input{../shared/chapter}`. External folders are not
configured as a separate search path: they become available when an exact input
path resolves from the main entry file's folder.

The inventory is intentionally broader than the files consumed downstream. For
example, images and style files appear because the loader recognizes them, but
they are not currently copied merely because they were found. Commands such as
`\include`, `\includegraphics`, `\bibliography`, and `\addbibresource` are not
parsed as dependency declarations; matching files can still appear because of
the recursive extension scan.

## Project Editor

`PytexmdConverter` includes an **Open in PytexmdEditor** button. It becomes
available after the Sphinx project has been generated. You can also launch the
editor directly:

```bash
pytexmd-editor path/to/output/site
```

If the path is omitted, PytexmdEditor opens a native folder chooser:

```bash
pytexmd-editor
```

If pytexmd is not installed, you can launch the editor directly from the
repository root without installing the package:

```bash
python -m app.PytexmdEditor.editor path/to/output/site
```

The editor opens locally in your browser and provides a page navigator, editable
Sphinx preview, contextual inspector, and build log. It can
round-trip these visual changes back to Markdown:

- section headings, rubrics, and standalone paragraphs
- theorem, definition, and proposition titles
- complete paragraph, proof, theorem, and custom admonition blocks
- displayed LaTeX equations, including labels and tags
- TikZ source and image sizing through the directive's `:xscale:` option
- complete bullet, numbered, custom-label, and definition lists

PyTeXmd converts `\para`, proofs, built-in theorems, and custom theorem types to
non-collapsible MyST `{admonition}` directives. Semantic classes distinguish the
block type, `:name:` creates link targets, and standard `{ref}` roles provide
cross-references. Both a whole block and its individual leaf content are editable;
the editor prevents overlapping edits from being saved together.

The inspector has **General** and **Raw** tabs. General presents contextual fields
for titles, custom-admonition colors, structured lists, TikZ source and scale, and
displayed equation numbers using `\tag{...}`. Raw provides a large
syntax-highlighted editor for the exact selected MyST block. Clicking the page
background opens the complete page source in Raw. Raw edits are staged as they
are typed, with visual line breaks preserved.

Pages can be created and reordered by dragging sibling entries. Right-clicking
opens an in-app menu for copy, cut, positional paste, and deletion; paste remains
disabled until a page is in the editor clipboard. The index and references pages
are protected. Navigation changes create backups and trigger a Sphinx rebuild.

Inspector and direct preview edits are staged by their associated Markdown page.
The toolbar's **Save** button and `Ctrl+S` write all staged pages, while
**Rebuild** saves all staged pages and then rebuilds the site once. The button is
shown as **Rebuild \*** until all changes have been included in a successful build.

Lists use dedicated controls rather than a single raw-text field. Bullet and
normal enumeration items can be added, removed, and edited, while custom
enumerations expose every item label and multiline body. Whole admonitions
offer an **Add child element** control for nested paragraphs, lists, custom
enumerations, equations, proofs, theorems, and custom admonitions. Nested
objects can also be selected and edited independently in the preview; the
inspector shows their nesting depth and provides a shortcut through parent
elements up to the whole-page source.
The inspector exposes the admonition title and a persistent theme-color preset
(default, blue, green, amber, red, or purple) as structured fields.
Clicking an admonition body selects the complete block and its structured title
and color controls. Clicking the rendered title instead makes the title
directly editable in place; use Save, Rebuild, or `Ctrl+S` to persist the edit.

Generated HTML remains a build artifact: the editor writes changes to the
corresponding file under `source/`; Rebuild regenerates the HTML rather than
leaving edits there for the next build to overwrite. Each save creates an
automatic timestamped backup under `.pytexmd-editor/backups/`. Use the
inspector's Raw tab for complex inline markup or directive-level edits.

The repository keeps the reusable conversion library in `pytexmd/`. The two
applications are separated into `app/PytexmdConverter/` and
`app/PytexmdEditor/`.

The combined **PyTeXmd Desktop** application provides conversion and editing in
one Tauri window, with a bundled Python runtime. Windows installers and Linux
Debian/AppImage packages are built by the Desktop installers workflow. See the
[desktop build and installation guide](app/desktop/README.md).

### LaTeX filter coverage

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
