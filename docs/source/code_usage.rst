Convert an article or book
==========================

Install PyTeXmd with Python 3.11 or newer.

.. code-block:: bash

   python -m pip install pytexmd

Only convert trusted sources. TikZ and optional LaTeX compilation can run
TeX with access to your files and environment. See :doc:`options` for tools.

Command line
------------

Run one command in the folder containing your LaTeX file.

.. code-block:: bash

   pytexmd paper.tex site --article

An article stays on one page. For a book with separate chapter and section
pages, use the following command instead.

.. code-block:: bash

   pytexmd book.tex site --html --latex-numbering --depth 3

Open ``site/build/html/index.html``. The editable MyST sources are in
``site/source/``. Use a separate output folder for each document.

Python
------

.. code-block:: python

   from pytexmd import process_file
   from pytexmd.sphinx_doc import make_html

   process_file("paper.tex", "site", single_page=True)
   make_html("site", raise_on_error=True)

For a book, replace ``single_page=True`` with ``depth=3, latex_numbering=True``.
Skip ``make_html`` if you only need the Sphinx project.

Next steps
----------

* :doc:`verification` explains how to match labels to a PDF build.
* :doc:`hub` combines several repositories into a library.
* :doc:`hosting` publishes a document or library on GitLab Pages.
