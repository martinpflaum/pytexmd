Configuration options
=====================

Hub settings
------------

Start with :doc:`hub`. Paths to local assets are relative to ``hub.json``.

* **Inside hub** use ``title``, ``tagline``, ``logo``, ``stylesheet``, ``footer``,
  ``source_url`` and ``source_label`` to customize the library.
* **Inside each repository** use ``author``, ``description``, ``subject`` and
  ``order`` for the listing. Set ``depth`` for book navigation or
  ``single_page`` for articles. Use ``repository_pdf`` for a PDF in the checkout.
* **Source selection** defaults to the repository's HEAD. Use ``ref`` for a
  branch, tag or commit. Increase the entry's version when changing the
  source, ref, macros or depth.

For example, replace the ``notes`` entry's value with this article configuration.

.. code-block:: json

   {
     "repository": "https://gitlab.com/example/notes.git",
     "main_tex": "paper.tex",
     "title": "Lecture notes",
     "single_page": true,
     "mathjax_macros": {"RR": "\\mathbb{R}"},
     "version": 2
   }

Shared LaTeX files
------------------

Add ``latex_search_paths`` at the top level of ``hub.json`` or within a single
repository. The following example shows just the extra field.

.. code-block:: json

   {
     "latex_search_paths": [
       "local-tex",
       {
         "repository": "https://gitlab.com/LibriScientiae/LiSciTools.git",
         "paths": ["liscistyle", "lmlib"]
       }
     ]
   }

PyTeXmd searches the document's own files first, then its repository paths,
then shared paths. Use a relative filename to resolve ambiguous matches.
On the CLI repeat ``--latex-search-path folder`` for each local directory.
For older manuscripts use ``--source-encoding mac_roman`` or the
``source_encoding`` field in Python or JSON. UTF-8 is the default.

For includes such as ``\input{../Companion/intro}``, put
``"source_dependencies": {"Companion": {"repository": "https://gitlab.com/example/companion.git"}}``
in the book entry. This checks out the dependency beside the book.

Graphics
--------

For TikZ, install MiKTeX with TikZ on Windows or TeX Live with TikZ and
Ghostscript on Linux. PDF images use ``pdftocairo`` from Poppler.
For trusted Inkscape PDF+LaTeX overlays use ``--allow-pdf-tex-compile``.
TeX can read and write local files even with shell escape disabled.

Existing Sphinx sites
---------------------

Use ``pytexmd-hub path/to/sites --output website`` to combine existing HTML
builds. This command skips LaTeX conversion. To use the theme in an
individual Sphinx project, install PyTeXmd and set the following in ``conf.py``.

.. code-block:: python

   html_theme = "pytexmd"

Set ``html_theme_options = {"pytexmd_preview_seasons": True}`` to preview all
seasonal designs year-round.
