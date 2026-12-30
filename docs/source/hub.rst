Build a hub
===========

A hub gives several books or articles one home page. Each document keeps its
own navigation and a link back to the library. You can start with one book.

1. Create a folder
------------------

Use Python 3.11 or newer and Git. Open a terminal in a new folder and run
``python -m pip install pytexmd``. Only build repositories you trust.
Rendering diagrams can run TeX with access to local files.

2. Add hub.json
---------------

Save :download:`hub.json <examples/hub.json>` in the folder.
Replace the example URL with a repository you can clone. Set ``main_tex``
to its entry file, relative to the repository root, such as ``src/book.tex``.

.. literalinclude:: examples/hub.json
   :language: json

The first title names the library. The second names the book.
The key ``notes`` becomes part of the address, ``books/notes/``.

3. Preview the site
-------------------

.. code-block:: bash

   pytexmd-hub-build hub.json --output public
   python -m http.server 8000 --bind 127.0.0.1 --directory public

Open `localhost:8000 <http://localhost:8000/>`_ and select **Lecture notes**.
Press Ctrl+C to stop the server. Publish only ``public/``.

Add or update documents
-----------------------

* **Add a book.** Copy the ``notes`` entry inside ``repositories``, separate
  entries with a comma and give each a unique key using lowercase letters,
  digits and single hyphens. Update its URL, file path and title.
* **Add an article.** Add ``"single_page": true`` to its entry.
* **Refresh one document.** Increase its ``version`` and rerun the build.
  A new source commit alone can leave the cached copy in place.
* **Refresh everything.** Increase ``hub.version``. Keep ``.pytexmd-cache/``
  between builds to reuse unchanged documents.

Ready to share? Follow :doc:`hosting`. For logos, shared LaTeX files or
custom MathJax commands, see :doc:`options`.
