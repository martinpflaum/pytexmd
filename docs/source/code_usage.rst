Using PyTeXmd in code
=====================

Install the package with ``pip install pytexmd``.

Python
------

.. code-block:: python

   from pytexmd.core import process_file
   from pytexmd.sphinx_doc import make_html

   process_file("book.tex", "build/book", depth=3, project_name="My Book",
                latex_numbering=True)
   make_html("build/book", raise_on_error=True)

   process_file("paper.tex", "build/paper", single_page=True)
   make_html("build/paper", raise_on_error=True)

Article mode keeps the text, cross-references, and bibliography on one content
page. It uses LaTeX numbering and takes the title from the source when you
leave the project name at its default. Pass ``pdf_aux_file="paper.aux"`` to
read literal reference numbers from the matching PDF build. For a book,
enable ``latex_numbering=True`` when supplying an auxiliary file.

Command line
------------

.. code-block:: bash

   pytexmd paper.tex build/paper --article
   pytexmd book.tex build/book --depth 3 --latex-numbering --html --project_name "My Book"

Pass ``--pdf-aux-file paper.aux`` to use reference numbers from a matching
LaTeX build. The generated site starts at ``build/paper/build/html/index.html``
or ``build/book/build/html/index.html``.

Use the PyTeXmd theme in an existing Sphinx project
-----------------------------------------------------

Install PyTeXmd in the Sphinx build environment and select the theme in
``conf.py``.

.. code-block:: python

   html_theme = "pytexmd"
   html_theme_options = {"pytexmd_page_outline": True}

PyTeXmd inherits Furo's templates. The option above shows Furo's page outline.
Set ``pytexmd_preview_seasons`` to ``True`` to make every seasonal design
selectable throughout the year.
