# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, copy_metadata, collect_entry_point

root = Path(SPECPATH).parents[2]
datas = [(str(root / "pytexmd/templates"), "pytexmd/templates"),
         (str(root / "app/PytexmdEditor/editor_assets"), "app/PytexmdEditor/editor_assets")]
binaries = []
hiddenimports = []
for package in ("sphinx", "docutils", "furo", "sphinx_basic_ng", "alabaster", "myst_parser", "pybtex", "pybtex_docutils",
                "latexcodec", "sphinxcontrib.tikz", "sphinxcontrib.bibtex",
                "sphinxcontrib.applehelp", "sphinxcontrib.devhelp", "sphinxcontrib.htmlhelp",
                "sphinxcontrib.qthelp", "sphinxcontrib.serializinghtml", "sphinxcontrib.jsmath"):
    package_data, package_binaries, imports = collect_all(package)
    datas += package_data
    binaries += package_binaries
    hiddenimports += imports
for distribution in ("sphinx", "docutils", "myst-parser", "furo", "pybtex", "pybtex-docutils",
                     "sphinxcontrib-bibtex", "sphinxcontrib-tikz"):
    datas += copy_metadata(distribution, recursive=True)
for group in ("pygments.styles", "sphinx.html_themes"):
    plugin_data, plugin_imports = collect_entry_point(group)
    datas += plugin_data
    hiddenimports += plugin_imports
analysis = Analysis([str(Path(SPECPATH) / "backend_entry.py")], pathex=[str(root)],
                    binaries=binaries, datas=datas, hiddenimports=hiddenimports,
                    excludes=["tkinter", "pytest", "IPython", "matplotlib", "numpy"])
archive = PYZ(analysis.pure)
exe = EXE(archive, analysis.scripts, analysis.binaries, analysis.datas, [],
          name="pytexmd-backend", console=True, debug=False, strip=False, upx=False)
