Check numbering and links
=========================

Add ``--check-html`` to check local links, fragments and images. Review
``conversion-report.json`` and ``sphinx-warnings.log`` in the output folder.

Match a PDF
-----------

If you already have the matching LaTeX build, pass ``--pdf-aux-file paper.aux``
or ``pdf_aux_file="paper.aux"`` in Python. Only labeled items can be checked.

To generate the auxiliary file, install latexmk, Perl and the manuscript's
TeX packages. Only compile trusted sources. TeX can access local files.

.. code-block:: bash

   pytexmd book.tex build/book --latex-numbering --aux-mode auto --check-html
   pytexmd paper.tex build/paper --article --aux-mode strict

The Python equivalent is :code:`process_file("book.tex", "build/book", aux_mode="auto")`.

* **off** (default) skips full-document compilation.
* **auto** runs latexmk with pdfLaTeX. It reuses labels when the recorded
  input hashes and search settings match. Failure produces an unverified
  build with local counters. Inspect :file:`.pytexmd-aux/latexmk.log` in the
  project output for compiler details.
* **strict** stops on compilation failure or differences between predicted
  numbers and printable LaTeX labels. It checks local links and images when
  building HTML from the CLI. The Python converter alone generates sources.

Compare releases
----------------

Save a snapshot after reviewing the diagnostics. Rebuild the same projects
and compare them before publishing:

.. code-block:: bash

   python -m pytexmd.audit build/book build/paper --save baseline.json
   python -m pytexmd.audit build/book build/paper --baseline baseline.json

Use unique folder names. The comparison reports changed or missing numbered
labels, lost image references, new broken local targets and increases in grouped
diagnostics. Review intentional renumbering before updating the snapshot.
A snapshot records predicted numbers even without a LaTeX build. Check
the status before treating a result as verified. This check does not inspect
image pixels or execute MathJax.

Hub checks
----------

Set ``aux_mode`` in ``hub`` or on an individual repository. The repository
setting takes precedence. Install latexmk and Perl on the runner. Both
``auto`` and ``strict`` require LaTeX numbering and cannot be combined with
``pdf_aux_file``.

Hub builds check local links, fragments and images before publishing.
Set ``"require_tikz": true`` in ``hub`` to reject diagram fallbacks.
Each completed cache entry contains ``build-inputs.json`` with source
revisions, ``conversion-report.json`` and any Sphinx warning log.
Keep the cache private.
