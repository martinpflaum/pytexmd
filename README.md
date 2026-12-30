# PyTeXmd

Turn LaTeX articles and books into HTML with Sphinx and MyST Markdown.
Publish one document or build a **hub** where readers can browse several projects.

[Documentation](https://pytexmd.readthedocs.io/en/latest/) ·
[Mathematical examples](https://pytexmd.readthedocs.io/en/latest/showcase.html) ·
[PyPI](https://pypi.org/project/pytexmd/)

## Convert a document

With Python 3.11 or newer, run the commands for your document in its source folder.
Use trusted sources only. Rendering TikZ can run TeX with access to local files.

```bash
python -m pip install pytexmd
pytexmd paper.tex site --article
```

For a book, replace the last command with `pytexmd book.tex site --html --latex-numbering --depth 3`.
Open the generated site at `site/build/html/index.html`.

## Build a hub

1. Install Git and PyTeXmd. Copy [hub.json](https://github.com/martinpflaum/pytexmd/blob/main/docs/source/examples/hub.json) into a new folder.
2. Set `repository` to your Git URL and `main_tex` to the file path inside that repository.
3. In the new folder, run the following commands.

```bash
pytexmd-hub-build hub.json --output public
python -m http.server 8000 --bind 127.0.0.1 --directory public
```

Open [localhost:8000](http://localhost:8000/). Increase an entry's `version` to
refresh that document, or `hub.version` to refresh everything.

[Hub setup](https://pytexmd.readthedocs.io/en/latest/hub.html) ·
[GitLab Pages](https://pytexmd.readthedocs.io/en/latest/hosting.html) ·
[Python and CLI](https://pytexmd.readthedocs.io/en/latest/code_usage.html)
