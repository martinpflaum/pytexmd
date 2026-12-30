Publish on GitLab Pages
=======================

Choose one job below. Save it as ``.gitlab-ci.yml`` in the root of your GitLab
project. Both examples publish on the default branch and pin PyTeXmd 1.2.8.
Use trusted sources and a runner that can run the Python container.

A hub
-----

Commit the :doc:`hub configuration <hub>` and
:download:`hub job <examples/hub.yml>` together. The runner needs read
access to every source repository. Keep credentials out of ``hub.json``.

.. literalinclude:: examples/hub.yml
   :language: yaml

The job publishes ``public/`` and caches converted documents separately.
To publish a source change, increase that entry's ``version`` in ``hub.json``
and push to the hub project. A missing cache triggers a fresh build.

One article or book
-------------------

Commit the :download:`single-document job <examples/article.yml>` alongside
your LaTeX sources. Replace ``paper.tex`` with the path to your main file.

.. literalinclude:: examples/article.yml
   :language: yaml

For a book, replace the command under ``script`` with
``pytexmd book.tex build/site --html --latex-numbering --depth 3``.

Find the website
----------------

After the pipeline succeeds, open **Deploy → Pages** in the GitLab project
and follow the site URL. If diagrams are missing, check the job log and add
any required TeX packages to the installation step. See :doc:`verification`
for stricter checks.
