import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pytexmd import process_file
from pytexmd.audit import check_html, regressions
from pytexmd.auxiliary import resolve_numbers


class NumberingAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tex = self.root / "main.tex"
        self.tex.write_text(r"""\documentclass{article}
\newtheorem{thm}{Theorem}
\begin{document}
\section{Heading}\label{intro}
\begin{thm}\label{statement}Text\end{thm}
\ref{missing} and \ref{missing}
\end{document}""", encoding="utf8")
        self.site = self.root / "site"

    def report(self):
        return json.loads((self.site / "conversion-report.json").read_text(encoding="utf8"))

    def test_strict_detects_disagreement_before_override(self):
        with patch("pytexmd.auxiliary._compile", return_value=(
                {"statement": "2", "intro": "1"}, {self.tex}, False)):
            with self.assertRaisesRegex(RuntimeError, "numbering differences"):
                process_file(str(self.tex), str(self.site), aux_mode="strict")
        data = self.report()
        diff = data["numbering"]["differences"]["statement"]
        self.assertEqual(diff["converter"], "1")
        self.assertEqual(diff["latex"], "2")
        self.assertEqual(diff["locations"][0]["line"], 5)
        self.assertIn("Theorem 2", "".join(p.read_text(encoding="utf8")
                                         for p in (self.site / "source").glob("*.md")))

    def test_failure_modes(self):
        with patch("pytexmd.auxiliary.shutil.which", return_value=None):
            with self.assertWarnsRegex(UserWarning, "unverified"):
                process_file(str(self.tex), str(self.site), aux_mode="auto")
            self.assertEqual(self.report()["numbering"]["status"], "unverified")
            with self.assertRaisesRegex(RuntimeError, "unverified"):
                process_file(str(self.tex), str(self.site), aux_mode="strict")
        with patch("pytexmd.auxiliary._compile") as compile_tex:
            process_file(str(self.tex), str(self.site))
            compile_tex.assert_not_called()
        issue = next(item for item in self.report()["issues"] if item["construct"] == "reference")
        self.assertEqual(issue["count"], 2)
        self.assertEqual(issue["locations"][0]["line"], 6)
        with self.assertRaises(ValueError):
            process_file(str(self.tex), str(self.site), aux_mode="auto", pdf_aux_file="old.aux")

    def test_include_and_aux_changes_invalidate_cache(self):
        included = self.root / "chapter.tex"
        included.write_text("A")
        def fake_build(tex, paths, output):
            (output / "main.aux").write_text(r"\newlabel{intro}{{1}{1}}")
            return {"intro": "1"}, {tex, included}, True
        with patch("pytexmd.auxiliary._compile", side_effect=fake_build) as build:
            state = {}
            for expected in ("compiled", "cached", "compiled", "compiled"):
                resolve_numbers(self.tex, self.site, [], "auto", state)
                self.assertEqual(state["status"], expected)
                if build.call_count == 1 and expected == "cached":
                    included.write_text("B")
                elif build.call_count == 2:
                    (self.site / ".pytexmd-aux/main.aux").write_text("")
            self.assertEqual(build.call_count, 3)

    def test_rendered_targets_and_baseline(self):
        (self.root / "index.html").write_text(
            '<a href="part.html#valid">ok</a><a href="#gone">wrong</a><img src="a.png">')
        (self.root / "part.html").write_text('<p id="valid">Text</p>')
        (self.root / "a.png").touch()
        self.assertEqual(len(check_html(self.root)), 2)
        old = dict(status="off", numbers={"sec": "1"}, issues={"known": 4}, images=["a.png"],
                   broken=[], differences={})
        new = dict(old, numbers={"sec": "2"}, issues={"known": 4, "new": 1}, images=[])
        self.assertEqual(len(regressions(new, old)), 3)

    def test_empty_numbered_paragraph_before_statement(self):
        self.tex.write_text(r"""\documentclass{article}
\newcommand\para{\par\refstepcounter{subsection}\textbf{\thesubsection}\space}
\newtheorem{definition}[subsection]{Definition}
\begin{document}
\section{Bundles}
\para
\begin{definition}\label{bundle}Text\end{definition}
\end{document}""")
        process_file(str(self.tex), str(self.site), latex_numbering=True)
        self.assertEqual(self.report()["numbering"]["predicted"]["bundle"], "1.2")


    def test_published_number_changes_are_detected(self):
        from pytexmd.audit import snapshot
        process_file(str(self.tex), str(self.site), latex_numbering=True)
        root = self.site / "build/html"
        root.mkdir(parents=True)
        page = root / "index.html"
        html = '<div id="statement-0"><p class="admonition-title">Theorem 1</p></div>'
        page.write_text(html)
        first = snapshot(self.site)
        page.write_text(html.replace("Theorem 1", "Theorem 4"))
        self.assertIn("index.html#statement-0: 1 -> 4", regressions(snapshot(self.site), first))

    def test_rejected_site_preserves_last_publication(self):
        from pytexmd.hub_pipeline import build_hub
        config = self.root / "hub.json"
        config.write_text(json.dumps({"hub": {"version": 1}, "repositories": {
            "book": {"repository": "example", "main_tex": "main.tex", "version": 1}}}))
        output = self.root / "public"
        output.mkdir()
        (output / ".pytexmd-hub.json").write_text("{}")
        (output / "index.html").write_text("previous site")
        def broken(inputs, staged, **kwargs):
            (staged / "index.html").write_text('<img src="missing.png">')
        with patch("pytexmd.hub_pipeline._build_book", return_value=self.site), patch(
                "pytexmd.hub_pipeline.generate_hub", side_effect=broken):
            with self.assertRaisesRegex(RuntimeError, "missing.png"):
                build_hub(config, output, self.root / "cache")
        self.assertEqual((output / "index.html").read_text(), "previous site")
