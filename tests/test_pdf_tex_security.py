import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

from pytexmd.filter.assets import render_pdf_tex


class PdfTexSecurityTests(unittest.TestCase):
    def test_default_does_not_run_tex_and_uses_companion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "figure.pdf_tex").write_text("untrusted", encoding="utf-8")
            (root / "figure.svg").write_text("<svg/>", encoding="utf-8")
            with patch("pytexmd.filter.assets.subprocess.run") as run, warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                result = render_pdf_tex(r"\input{figure.pdf_tex}", root / "main.tex", root / "out")
            run.assert_not_called()
            self.assertIn("TeX compilation disabled", str(caught[0].message))
            self.assertIn("companion image only", result)
            self.assertIn("figure.svg", result)

    def test_trusted_opt_in_runs_tex(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "figure.pdf_tex").write_text("overlay", encoding="utf-8")

            def execute(command, cwd, **kwargs):
                if command[0] == "pdftocairo":
                    (Path(cwd) / "figure.svg").write_text("<svg/>", encoding="utf-8")
                return unittest.mock.Mock(returncode=0)

            with patch("pytexmd.filter.assets.shutil.which", side_effect=lambda name: name), \
                    patch("pytexmd.filter.assets.subprocess.run", side_effect=execute) as run:
                result = render_pdf_tex(r"\input{figure.pdf_tex}", root / "main.tex", root / "out",
                                        allow_pdf_tex_compile=True)
            self.assertEqual(run.call_count, 2)
            self.assertIn("-no-shell-escape", run.call_args_list[0].args[0])
            self.assertIn("/_pytexmd_assets/pdf_tex/", result)

    def test_failed_tex_does_not_run_converter_or_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "figure.pdf_tex").write_text("overlay", encoding="utf-8")
            failure = unittest.mock.Mock(returncode=1, stdout=b"TeX failed")
            with patch("pytexmd.filter.assets.shutil.which", side_effect=lambda name: name), \
                    patch("pytexmd.filter.assets.subprocess.run", return_value=failure) as run, \
                    warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                result = render_pdf_tex(r"\input{figure.pdf_tex} \input{figure.pdf_tex}",
                                        root / "main.tex", root / "out", allow_pdf_tex_compile=True)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(len(caught), 1)
            self.assertIn("TeX failed", str(caught[0].message))
            self.assertEqual(result.count("PDF+LaTeX overlay unavailable"), 2)

    def test_cli_flags_forward_opt_in(self):
        from pytexmd import cli
        from app.PytexmdConverter import cli as html_cli

        for module, target in ((cli, "process_file"), (html_cli, "generate_html")):
            for enabled in (False, True):
                argv = ["converter", "main.tex", "output"]
                if enabled:
                    argv.append("--allow-pdf-tex-compile")
                with self.subTest(module=module.__name__, enabled=enabled), \
                        patch.object(sys, "argv", argv), \
                        patch.object(module, target, return_value=Path("index.html")) as convert:
                    module.main()
                    self.assertEqual(convert.call_args.kwargs["allow_pdf_tex_compile"], enabled)

    def test_api_forwards_opt_in(self):
        from app.PytexmdConverter.cli import generate_html

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.tex").write_text("", encoding="utf-8")
            (root / "index.html").write_text("", encoding="utf-8")
            with patch("app.PytexmdConverter.cli.process_file") as process, \
                    patch("app.PytexmdConverter.cli.make_html", return_value=root):
                generate_html(str(root / "main.tex"), str(root / "out"))
                self.assertIs(process.call_args.kwargs["allow_pdf_tex_compile"], False)
                generate_html(str(root / "main.tex"), str(root / "out"), allow_pdf_tex_compile=True)
                self.assertIs(process.call_args.kwargs["allow_pdf_tex_compile"], True)

    def test_process_file_forwards_opt_in(self):
        from pytexmd.core import process_file

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.tex"
            source.write_text(r"\begin{document}\input{figure.pdf_tex}\end{document}", encoding="utf-8")
            with patch("pytexmd.filter.assets.render_pdf_tex", side_effect=lambda text, *args, **kwargs: text) as render, \
                    patch("pytexmd.core.create_sphinx_documentation"), \
                    patch("pytexmd.core.create_config_file"), \
                    patch("pytexmd.core.process_string", return_value={}), \
                    patch("pytexmd.core._update_generated_pages"):
                process_file(str(source), str(root / "out"))
                self.assertIs(render.call_args.kwargs["allow_pdf_tex_compile"], False)
                process_file(str(source), str(root / "out"), allow_pdf_tex_compile=True)
                self.assertIs(render.call_args.kwargs["allow_pdf_tex_compile"], True)


if __name__ == "__main__":
    unittest.main()
