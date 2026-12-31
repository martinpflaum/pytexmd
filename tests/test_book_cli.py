"""Exercise the same relative-path book command on Windows and Linux CI."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class BookCliTests(unittest.TestCase):
    def test_book_with_shared_search_paths(self):
        with tempfile.TemporaryDirectory(prefix="book cli ") as tmp:
            root = Path(tmp)
            book = root / "librimath/FANCyProject"
            book.mkdir(parents=True)
            (book / "FANCyProject.tex").write_text(r"""
\documentclass{book}
\begin{document}
\chapter{Analysis}
\section{Spaces}
\input{stylesample}
\input{librarysample}
\input{pluralnotice}
\input{singlenotice}
\begin{equation}x=y\label{identity}\end{equation}
See \eqref{identity}.
\end{document}
""", encoding="utf-8")
            command = [
                sys.executable, "-m", "pytexmd.cli",
                "librimath/FANCyProject/FANCyProject.tex", "build/FANCyProject",
                "--depth", "3", "--latex-numbering", "--check-html",
                "--project_name", "The FANCy Project",
            ]
            samples = {"liscistyle": "stylesample", "lmlib": "librarysample",
                       "licenses": "pluralnotice", "license": "singlenotice"}
            for folder, name in samples.items():
                relative = f"build/lisci-audit-dependencies/{folder}"
                target = root / relative
                target.mkdir(parents=True)
                (target / f"{name}.tex").write_text(f"Loaded {name}.\n", encoding="utf-8")
                command.extend(["--latex-search-path", relative])

            env = os.environ.copy()
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
            result = subprocess.run(command, cwd=root, env=env, capture_output=True,
                                    text=True, errors="replace", timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            site = root / "build/FANCyProject/build/html"
            self.assertTrue((site / "index.html").is_file())
            pages = "\n".join(p.read_text(encoding="utf-8") for p in site.rglob("*.html"))
            for name in samples.values():
                self.assertIn(f"Loaded {name}.", pages)
            self.assertIn(r"\tag{1.1}", pages)
