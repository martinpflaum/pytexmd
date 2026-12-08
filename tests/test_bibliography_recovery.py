import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from pybtex.database import parse_file

from pytexmd import process_file
from pytexmd.sphinx_doc import make_html


class BibliographyRecoveryTests(unittest.TestCase):
    def test_undefined_string_warns_and_builds_real_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            main = root / "main.tex"
            main.write_text(
                r"\documentclass{book}\begin{document}\chapter{Test}"
                r"Citations \cite{before,broken,after,missing}.\end{document}",
                encoding="utf-8",
            )
            original = (
                '@article{before, title={Before}, author={One, A}}\n'
                '@article{broken, title={Broken}, author={Two, B}, '
                'journal=j-INFO-PROC-LETT}\n'
                '@article{after, title={After}, author={Three, C}}\n'
            )
            (root / "book.bib").write_text(original, encoding="utf-8")
            output = root / "output"
            log = io.StringIO()
            with contextlib.redirect_stdout(log):
                process_file(str(main), str(output))
                built = make_html(str(output), raise_on_error=True)

            self.assertTrue((built / "index.html").is_file())
            self.assertIn("Warning:", log.getvalue())
            self.assertIn("j-INFO-PROC-LETT", log.getvalue())
            self.assertIn("book.bib", log.getvalue())
            self.assertEqual((root / "book.bib").read_text(encoding="utf-8"), original)
            parsed = parse_file(str(output / "source" / "book.bib"), encoding="utf-8")
            self.assertEqual(set(parsed.entries), {"before", "broken", "after"})
            self.assertNotIn("missing", parsed.entries)


if __name__ == "__main__":
    unittest.main()
