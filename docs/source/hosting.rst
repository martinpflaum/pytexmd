Hosting on GitLab Pages
=======================

Commit a ``.gitlab-ci.yml`` at the root of your GitLab project. These examples
publish on the default branch. The TeX packages installed by the job support
typical TikZ diagrams. Add any extra packages your sources require.

.. contents:: On this page
   :local:
   :depth: 1

Standalone article or book
--------------------------

The job builds an article and publishes its HTML directly to Pages.

.. code-block:: yaml

   deploy:
     image: python:3.12-bookworm
     before_script:
       - apt-get update
       - apt-get install -y --no-install-recommends ghostscript poppler-utils dvisvgm texlive-latex-extra texlive-pictures texlive-science
       - python -m pip install --upgrade pytexmd
     script:
       - pytexmd paper.tex build/site --article
     pages:
       publish: build/site/build/html
     rules:
       - if: '$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH'

For a book with separate chapter and section pages, replace the ``script``
command with:

.. code-block:: bash

   pytexmd book.tex build/site --depth 3 --latex-numbering --html --project_name "My Book"

For shared LaTeX files or bibliographies, add
``--latex-search-path path/to/shared-files`` for each checked-out directory.
See the `GitLab Pages publishing options <https://docs.gitlab.com/ci/yaml/#pagespublish>`_
for the ``pages.publish`` setting.

Article and book hubs
---------------------

Put the hub configuration in ``hub.json``. Each article uses
``"single_page": true``. Book entries can set a ``depth`` to control how many
heading levels get their own page.

.. code-block:: json

   {
     "hub": {"version": 1, "title": "Research Library"},
     "repositories": {
       "my-article": {
         "version": 1,
         "repository": "https://gitlab.com/example/article.git",
         "main_tex": "paper.tex",
         "title": "My Article",
         "single_page": true
       },
       "my-book": {
         "version": 1,
         "repository": "https://gitlab.com/example/book.git",
         "main_tex": "book.tex",
         "title": "My Book",
         "depth": 3
       }
     }
   }

The runner needs read access to each repository in the manifest. Increase an
entry's version to rebuild it, or increase the hub version to rebuild every
entry.

.. code-block:: yaml

   deploy:
     image: python:3.12-bookworm
     cache:
       key: pytexmd-books
       paths:
         - .pytexmd-cache/
     before_script:
       - apt-get update
       - apt-get install -y --no-install-recommends git ghostscript poppler-utils dvisvgm texlive-latex-extra texlive-pictures texlive-science
       - python -m pip install --upgrade pytexmd
     script:
       - pytexmd-hub-build hub.json --output public
     pages:
       publish: public
     rules:
       - if: '$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH'
