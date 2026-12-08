import io
import tempfile
import unittest
import warnings
from pathlib import Path

from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace

from pytexmd.filter import core, string_to_tree
from pytexmd.filter.assets import copy_graphics
from pytexmd.filter.file_maker import split_document_to_files
from pytexmd.filter.extended import ConversionWarning, protect_literals
from pytexmd.file_loader import load_tex_file


class ExtendedFilterTests(unittest.TestCase):
    def test_citation_notes_with_nested_latex_are_valid_bibtex_targets(self):
        from sphinxcontrib.bibtex.citation_target import parse_citation_targets
        output = self.convert(r"\cite[Chap.~I, \S\,3, n$^\text{o}$\,3]{GroPTTEN}").to_string()
        import re
        target = re.search(r"\{cite:p\}`([^`]+)`", output).group(1)
        parsed = list(parse_citation_targets(target))
        self.assertEqual(parsed[0].key, "GroPTTEN")
        self.assertEqual(parsed[0].post, "Chap. I, § 3, n^o 3")

    def test_loader_excludes_current_and_previous_generated_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            main = root / "main.tex"
            main.write_text(r"\begin{document}Hello\end{document}", encoding="utf-8")
            previous = root / "previous"
            (previous / "source").mkdir(parents=True)
            (previous / "source" / "conf.py").write_text("", encoding="utf-8")
            (previous / "Makefile").write_text("", encoding="utf-8")
            (previous / "source" / "generated.bib").write_text("", encoding="utf-8")
            current = root / "current"
            current.mkdir()
            (current / "generated.tex").write_text("", encoding="utf-8")
            result = load_tex_file(str(main), exclude_directories=(current,))
            self.assertEqual(set(result.tex_files), {"main"})
            self.assertEqual(result.bib_files, {})

    def test_tikz_setup_accepts_unbraced_and_starred_macro_names(self):
        for definition in (r"\newcommand\para{\par\textbf{A}}",
                           r"\newcommand*\para[1][A]{\textbf{#1}}",
                           r"\newcommand*{\para}[1]{\textbf{#1}}"):
            with self.subTest(definition=definition):
                _, literals = protect_literals(definition + r"\begin{tikzpicture}\node {\para};\end{tikzpicture}")
                self.assertIn(definition, next(iter(literals.values())))

    def test_tikz_renewcommand_setup_uses_real_newline(self):
        source = (r"\renewcommand{\diagramlabel}{Label}"
                  r"\begin{tikzpicture}\node {\diagramlabel};\end{tikzpicture}")
        _, literals = protect_literals(source)
        rendered = next(iter(literals.values()))
        self.assertIn("\\providecommand{\\diagramlabel}{}\n"
                      "\\renewcommand{\\diagramlabel}{Label}", rendered)

    def test_tikz_def_setup_preserves_dependencies_and_parameter_text(self):
        source = (r"\def\objectname{Ob}"
                  r"\def\Ob{\mathop{\mathrm{\objectname}}\nolimits}"
                  r"\def\pair#1#2{#1\to#2}"
                  r"\def\Unused{wrong}"
                  r"\begin{document}$\xymatrix{\Ob(A)\ar[r]^{\pair{f}{g}}&B}$"
                  r"\end{document}")
        output = string_to_tree(source).to_string()
        for definition in (r"\def\objectname{Ob}",
                           r"\def\Ob{\mathop{\mathrm{\objectname}}\nolimits}",
                           r"\def\pair#1#2{#1\to#2}"):
            self.assertIn(definition, output)
            self.assertLess(output.index(definition), output.index(r"\begin{tikzpicture}"))
        self.assertNotIn("Unused", output)

    def test_xy_options_and_twocell_activation_are_scoped_to_xy_drawings(self):
        source = (r"\xyoption{2cell}\UseAllTwocells"
                  r"\begin{document}$\xymatrix{A\rrtwocell^f_g{\alpha}&B}$"
                  r"\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}"
                  r"\end{document}")
        _, xy, ordinary = string_to_tree(source).to_string().split("```{tikz}")
        for setup in (r"\xyoption{2cell}", r"\UseAllTwocells"):
            self.assertIn(setup, xy)
            self.assertLess(xy.index(setup), xy.index(r"\begin{tikzpicture}"))
            self.assertNotIn(setup, ordinary)
        self.assertLess(xy.index(r"\xyoption{2cell}"), xy.index(r"\UseAllTwocells"))
        self.assertIn(r"\rrtwocell^f_g{\alpha}", xy)

    def setUp(self):
        core.USED_LABELS.clear()
        core.LABEL_TO_LABEL_TYPE.clear()
        core.LABEL_TO_RENAME.clear()

    def convert(self, content, preamble=""):
        return string_to_tree(preamble + r"\begin{document}" + content + r"\end{document}")

    def test_simple_def_expands_nested_macros_and_preserves_control_boundaries(self):
        from pytexmd.filter.preprocessor import do_commands
        source = (r"\newcommand{\diff}[1]{\,d#1}"
                  r"\def\dx{\diff{x}}\def\real{\mathbb{R}}"
                  r" $\dx \real{}$ ")
        output = do_commands(source)
        self.assertIn(r"\,dx", output)
        self.assertIn(r"\mathbb{R}", output)
        self.assertNotIn(r"\def\dx", output)

    def test_parameterized_def_is_not_interpreted_as_zero_argument(self):
        from pytexmd.filter.preprocessor import do_commands
        source = r"\def\pair#1#2{#1+#2} \pair{a}{b}"
        self.assertEqual(do_commands(source), source)

    def test_conditional_def_is_not_expanded(self):
        from pytexmd.filter.preprocessor import do_commands
        source = r"\def\finish{\ifhmode A\else B\fi} \finish"
        self.assertEqual(do_commands(source), source)

    def test_mathjax_supports_math_wrappers_from_expanded_macros(self):
        from pytexmd.config import DEFAULT_MATHJAX_MACROS
        self.assertEqual(DEFAULT_MATHJAX_MACROS["ensuremath"], ["{#1}", 1])
        self.assertEqual(DEFAULT_MATHJAX_MACROS["xspace"], "")

    def test_text_ensuremath_and_xspace_after_macro_expansion(self):
        preamble = (r"\def\symbol{\ensuremath{\widehat{\theta}}\xspace}"
                    r"\def\abbr{\textsc{cdf}\xspace}")
        output = self.convert(
            r"The \symbol is here; \symbol, too. \abbr of X; \abbr. "
            r"\ensuremath\varphi and $\ensuremath{x}+\xspace y$.", preamble
        ).to_string()
        self.assertIn(r"$\widehat{\theta}$ is here", output)
        self.assertIn(r"$\widehat{\theta}$, too", output)
        self.assertIn('small-caps">cdf</span> of X', output)
        self.assertIn('small-caps">cdf</span>.', output)
        self.assertIn(r"$\varphi$ and $\ensuremath{x}+\xspace y$", output)

    def test_ensuremath_in_text_preserves_nested_math_and_literals(self):
        output = self.convert(
            r"\ensuremath{\frac{1}{\ensuremath{x+1}}} "
            r"\verb|\ensuremath{x} \xspace|"
        ).to_string()
        self.assertIn(r"$\frac{1}{\ensuremath{x+1}}$", output)
        self.assertIn(r"`\ensuremath{x} \xspace`", output)

    def test_print_column_commands_are_removed_only_from_text(self):
        output = self.convert(r"A\columnbreak[2] B \raggedright C $\columnbreak$").to_string()
        self.assertIn(r"A B  C $\columnbreak$", output)

    def test_empty_ensuremath_does_not_create_display_delimiters(self):
        output = self.convert(r"before\ensuremath{} after").to_string()
        self.assertIn("before after", output)
        self.assertNotIn("$$", output)

    def test_code_is_preserved_before_every_transformation(self):
        content = r"""\begin{lstlisting}[language=Python]
print("{% $x$ <tag> \\section{fake}")
``` embedded fence
\end{lstlisting}
\verb|\ref{raw} % $x$| and \texttt{a_b{c}}
\begin{minted}[linenos]{python}
x = {"a": 1} # 100%
\end{minted}
\begin{verbatim}
\newcommand{\foo}{bar}
\foo
\end{verbatim}
"""
        output = self.convert(content).to_string()
        self.assertIn('print("{% $x$ <tag>', output)
        self.assertIn("````python", output)
        self.assertIn(r"`\ref{raw} % $x$`", output)
        self.assertIn('x = {"a": 1} # 100%', output)
        self.assertIn(r"\newcommand{\foo}{bar}", output)
        self.assertIn("`a_b{c}`", output)

    def test_links_references_and_citations(self):
        output = self.convert(r"""
\href{https://example.org/a?q=100%25}{A \textbf{link}}
\url{https://example.org/a_b}
\begin{figure}\caption{A}\label{fig:a}\end{figure}
\autoref{fig:a}, \nameref{fig:a}, \hyperref[fig:a]{custom}, \cref{fig:a,fig:a}
\citep[see][p. 2]{one,two} \citet{one} \parencite{two} \textcite{two}
""").to_string()
        self.assertIn("[A **link**](<https://example.org/a?q=100%25>)", output)
        self.assertIn("[custom](#fig:a_0)", output)
        self.assertIn("{cite:p}`{see}one,two{p. 2}`", output)
        self.assertIn("{cite:t}`one`", output)
        self.assertNotIn("ERROR_UNDEFINED", output)

    def test_footnotes_use_the_full_filter_pipeline(self):
        output = self.convert(r"""Text\footnote{A \textbf{bold} note with $x^2$.}
Mark\footnotemark[9] here.\footnotetext[9]{Separate \emph{note}.}
""").to_string()
        self.assertIn("[^pytexmd-note-1]", output)
        self.assertIn("[^pytexmd-note-1]: A **bold** note with $x^2$.", output)
        self.assertIn("[^pytexmd-note-9]: Separate *note*.", output)

    def test_formatting_and_nested_description_lists(self):
        output = self.convert(r"""
\begin{description}\item[Term] A \underline{line}, \textsc{Small},
\textsuperscript{up}, \textsubscript{down}, \textcolor{red}{red}.
\begin{itemize}\item Nested\end{itemize}
\item[Next] \colorbox{yellow}{highlight}\end{description}
\begin{quote}A \textbf{quote}\end{quote}
\begin{center}Centered\end{center}
\begin{flushright}Right\end{flushright}
""").to_string()
        for expected in ("**Term**", "**Next**", "Nested", "<u>line</u>", "<sup>up</sup>",
                         "<sub>down</sub>", "color: red", "background-color: yellow",
                         "> A **quote**", "{container} pytexmd-center", "{container} pytexmd-flushright"):
            self.assertIn(expected, output)

    def test_boxed_content_and_presentation_commands(self):
        output = self.convert(r"""\fbox{A \textbf{bold} word} and \fbox{$x$}.
\begin{tabular}{ll}Box & \fbox{?} \\\end{tabular}
\fontsize{7pt}{9pt}\selectfont Small \tiny text. \vfill \LaTeXe.
""").to_string()
        self.assertIn('<span style="border: 1px solid; padding: 0.1em">A **bold** word</span>', output)
        self.assertIn('>$x$</span>', output)
        self.assertIn('>?</span>', output)
        self.assertIn('LaTeX2e', output)
        for command in (r'\fbox', r'\fontsize', r'\tiny', r'\vfill', r'\LaTeXe'):
            self.assertNotIn(command, output)

    def test_tables_spans_widths_and_longtable(self):
        output = self.convert(r"""
\begin{tabularx}{\textwidth}{p{2cm}cr}
\toprule \multicolumn{2}{c}{\textbf{Header}} & Third \\
\multirow{2}{*}{A} & $x$ & B \\
& C & D \\ \bottomrule
\end{tabularx}
\begin{longtable}{ll}\caption{Values}\label{tab:long}\\
H & V \\\endfirsthead H & V \\\endhead
A & B \\\end{longtable}
""").to_string()
        self.assertIn('colspan="2"', output)
        self.assertIn('rowspan="2"', output)
        self.assertIn("**Header**", output)
        self.assertIn("width: 2cm", output)
        self.assertIn("(tab:long_0)=", output)
        self.assertNotIn(r"\endhead", output)

    def test_simple_tables_preserve_explicit_width(self):
        for environment, width, expected in (
            ("tabularx", r"\textwidth", "100%"),
            ("tabular*", r".5\linewidth", "50%"),
            ("tabularx", "8cm", "8cm"),
        ):
            with self.subTest(environment=environment, width=width):
                source = (rf"\begin{{{environment}}}{{{width}}}{{ll}}"
                          r"First & Second \\ Third & Fourth"
                          rf"\end{{{environment}}}")
                output = self.convert(source).to_string()
                self.assertIn(f'<table class="pytexmd-table" style="width: {expected}">', output)
                for cell in ("First", "Second", "Third", "Fourth"):
                    self.assertIn(cell, output)

        output = self.convert(r"\begin{tabular}{ll}A & B\end{tabular}").to_string()
        self.assertIn("{list-table}", output)

    def test_table_repetition_accepts_unbraced_counts(self):
        from pytexmd.filter.tables import columns

        expected = [("left", "")] + [("center", "")] * 6
        for count in ("6", "{6}"):
            with self.subTest(count=count):
                self.assertEqual(columns(r"@{}l*" + count + r"{>{\begin{math}\displaystyle}c<{\end{math}}}@{}"), expected)

    def test_tikz_libraries_styles_options_and_tikzcd(self):
        output = self.convert(r"""
\begin{figure}
\subfloat[First]{\begin{tikzpicture}[scale=2]\node[mine] {$x$};\end{tikzpicture}}
\subfigure[Second]{\begin{tikzcd}A \arrow[r] & B\end{tikzcd}}
\caption{Diagrams}\end{figure}
\tikz[baseline]{\draw (0,0) -- (1,1);}
""", r"\usetikzlibrary{arrows.meta}\tikzset{mine/.style={draw,red}}").to_string()
        self.assertIn(":libs: arrows.meta", output)
        self.assertIn(r"\tikzset{mine/.style={draw,red}}", output)
        self.assertIn(r"\begin{tikzpicture}[scale=2]", output)
        self.assertIn(r"\begin{tikzcd}A \arrow[r] & B\end{tikzcd}", output)
        self.assertIn(r"\tikz[baseline]{\draw (0,0) -- (1,1);}", output)
        self.assertIn("First", output)

    def test_tikzstyle_preamble_is_preserved_in_drawing(self):
        output = string_to_tree(r"""\tikzstyle{vertex} = [draw, fill={red!15}, label={[above]hello}]
\begin{document}\begin{tikzpicture}\node[vertex] {A};\end{tikzpicture}\end{document}""").to_string()
        self.assertIn(r"\tikzstyle{vertex}=[draw, fill={red!15}, label={[above]hello}]", output)
        self.assertIn(r"\node[vertex]", output)

    def test_tikz_3d_coordinates_and_page_color_are_drawing_setup(self):
        output = string_to_tree(r"""\tdplotsetmaincoords{60}{120}
\begin{document}\pagecolor{black}
\begin{tikzpicture}[tdplot_main_coords]\tdplotsetcoord{P}{.8}{55}{60};\end{tikzpicture}
\end{document}""").to_string()
        outside, drawing = output.split("```{tikz}", 1)
        self.assertNotIn("tdplotsetmaincoords", outside)
        self.assertNotIn("pagecolor", outside)
        for setup in (r"\tdplotsetmaincoords{60}{120}", r"\pagecolor{black}"):
            self.assertIn(setup, drawing)
            self.assertLess(drawing.index(setup), drawing.index(r"\begin{tikzpicture}"))
        self.assertNotIn("tdplotsetmaincoords60120", output)
        self.assertNotIn("pagecolorblack", output)

    def test_filecontents_is_embedded_in_only_the_drawing_that_uses_it(self):
        output = string_to_tree("""\\begin{filecontents}{speed1.data}
1\t42.61
2   45.43
\\end{filecontents}
\\begin{document}
\\begin{tikzpicture}\\addplot file {speed1.data};\\end{tikzpicture}
\\begin{tikzpicture}\\draw (0,0)--(1,1);\\end{tikzpicture}
\\end{document}""").to_string()
        outside, *drawings = output.split("```{tikz}")
        self.assertEqual(len(drawings), 2)
        self.assertNotIn("filecontents", outside)
        self.assertIn("\\begin{filecontents}{speed1.data}\n1\t42.61\n2   45.43\n\\end{filecontents}", drawings[0])
        self.assertLess(drawings[0].index("\\begin{filecontents}"), drawings[0].index("\\begin{tikzpicture}"))
        self.assertNotIn("filecontents", drawings[1])

    def test_diagrams_inside_display_math_and_literal_configuration(self):
        output = self.convert(r"""
\begin{verbatim}
\tikzset{fake/.style={blue}}
\end{verbatim}
\begin{equation}\begin{tikzcd}A \arrow[r] & B\end{tikzcd}\label{diag:a}\end{equation}
\ref{diag:a}
""").to_string()
        self.assertNotIn("PYTEXMDLITERAL", output)
        self.assertIn("{tikz}", output)
        self.assertNotIn("{math}", output)
        self.assertEqual(output.count(r"\tikzset{fake/.style={blue}}"), 1)
        self.assertIn("[diagram](#diag:a_0)", output)

    def test_math_text_and_grouped_colors(self):
        output = self.convert(r"""$\texttt{one}+\texttt{two}+\textcolor{red}{x}$
{\color{red}Red} normal \textcolor[RGB]{0,128,255}{Blue}
\chapter{\texttt{Code}}
""").to_string()
        self.assertIn(r"\texttt{one}+\texttt{two}+\textcolor{red}{x}", output)
        self.assertIn('<span style="color: red">Red</span> normal', output)
        self.assertIn("color: #0080ff", output)
        self.assertIn("# `Code`", output)
        self.assertNotIn("PYTEXMDLITERAL", output)

    def test_color_reset_before_para_closes_declaration(self):
        for color in ("red", "blue"):
            with self.subTest(color=color):
                output = self.convert(
                    "\\color{" + color + "} Notice $x$. \\color{black}\n"
                    "\\para Ordinary paragraph."
                ).to_string()
                self.assertIn(f'<span style="color: {color}"> Notice $x$. </span>', output)
                self.assertLess(output.index("</span>"), output.index("{admonition}"))
                self.assertNotIn('color: black', output)

    def test_color_reset_does_not_remove_explicit_colors(self):
        output = self.convert(
            r"\textcolor{black}{Explicit black} "
            r"\colorbox{yellow}{\textcolor{black}{Black on yellow}} "
            r"{\color{red}Red \color{black}Explicit reset text} "
            r"{\color{blue}Blue {\color{black}Nested black} blue again}"
        ).to_string()
        self.assertIn('color: black">Explicit black</span>', output)
        self.assertIn('background-color: yellow"><span style="color: black">Black on yellow</span>', output)
        self.assertIn('color: black">Explicit reset text</span>', output)
        self.assertIn('color: black">Nested black</span>', output)

    def test_color_reset_ignores_nested_groups_and_math(self):
        output = self.convert(
            "\\color{red} $\\color{black}\\para$ "
            "\\textcolor{black}{Explicit black} "
            "\\color{black}\n\\para Ordinary paragraph."
        ).to_string()
        self.assertIn(r'$\color{black}\para$', output)
        self.assertIn('color: black">Explicit black</span>', output)
        self.assertIn('</span> </span>\n', output)
        self.assertLess(output.rindex('</span>'), output.index('{admonition}'))

    def test_footnotes_follow_split_sections(self):
        document = self.convert(r"\section{First}One\footnote{First note.}"
                                r"\section{Second}Two\footnote{Second note.}")
        with tempfile.TemporaryDirectory() as directory:
            split_document_to_files(document, directory)
            first = Path(directory, "first.md").read_text(encoding="utf-8")
            second = Path(directory, "second.md").read_text(encoding="utf-8")
        self.assertIn("[^pytexmd-note-1]: First note.", first)
        self.assertNotIn("Second note.", first)
        self.assertIn("[^pytexmd-note-2]: Second note.", second)
        self.assertNotIn("First note.", second)

    def test_graphics_options_and_resource_copying(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pictures").mkdir()
            (root / "pictures" / "sample.png").write_bytes(b"image")
            source = r"\graphicspath{{pictures/}}\begin{document}\includegraphics[scale=.5,angle=90,trim=1 2 3 4,clip]{sample}\end{document}"
            source = copy_graphics(source, root / "main.tex", root / "output", {})
            self.assertTrue((root / "output/_pytexmd_assets/pictures/sample.png").exists())
            self.assertIn("{/_pytexmd_assets/pictures/sample.png}", source)
            output = string_to_tree(source).to_string()
            self.assertIn(":scale: 50%", output)
            self.assertIn("rotate(-90deg)", output)
            self.assertIn("inset(4pt 3pt 2pt 1pt)", output)

    def test_legacy_subfloat_graphics_and_caption_references(self):
        output = self.convert(r"\begin{figure}\subfloat[Left]{\includegraphics{left.png}\label{fig:left}}"
                              r"\subfigure[Right]{\includegraphics{right.png}}\caption{Both}\end{figure}"
                              r"\nameref{fig:left}").to_string()
        self.assertIn("{image} left.png", output)
        self.assertIn("{image} right.png", output)
        self.assertIn("[Left](#fig:left_0)", output)

    def test_mixed_nested_constructs_are_parsed_from_the_outside(self):
        output = self.convert(r"""
\href{https://example.org}{\includegraphics{linked.png}}
\footnote{Before \begin{itemize}\item A \textcolor{red}{word} and $x$.\end{itemize}}
\begin{tabular}{ll}\textcolor{blue}{Blue} & \verb|a&b| \\\end{tabular}
""").to_string()
        self.assertIn("{image} linked.png", output)
        self.assertIn(":target: https://example.org", output)
        self.assertIn("Before", output)
        self.assertIn("color: red", output)
        self.assertIn("color: blue", output)
        self.assertIn("`a&b`", output)
        self.assertNotIn("brace_error", output)

    def test_diagnostics_exclude_code_math_and_tikz(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConversionWarning)
            document = self.convert(r"\unknown{content} $\alpha$ \verb|\codeonly| "
                                    r"\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}")
        self.assertEqual([item.construct for item in document.diagnostics], [r"\unknown"])
        self.assertEqual(len(caught), 1)

    def test_sphinx_renders_table_cells_notes_and_links(self):
        source = r"""\chapter{Example}
\href{https://example.org}{A \textbf{link}} and note\footnote{A \emph{note}.}
\begin{tabular}{lc}\multicolumn{2}{c}{\textbf{Heading}}\\A & $x$\\\end{tabular}
\begin{center}Centered\end{center}
\citep[see][p. 2]{one,two} \citet{one}
\cite[Chap.~I, \S\,3, n$^\text{o}$\,3]{one}
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "conf.py").write_text("extensions=['myst_parser','sphinxcontrib.bibtex']\nbibtex_bibfiles=['refs.bib']\nmyst_enable_extensions=['colon_fence','dollarmath','deflist']\n", encoding="utf-8")
            (root / "refs.bib").write_text('@book{one,author={Alice Example},title={One},year={2020},publisher={Press}}\n@book{two,author={Bob Example},title={Two},year={2021},publisher={Press}}', encoding="utf-8")
            (root / "index.md").write_text(self.convert(source).to_string() + '\n\n```{bibliography}\n```\n', encoding="utf-8")
            warning = io.StringIO()
            with docutils_namespace():
                app = Sphinx(str(root), str(root), str(root / "html"), str(root / "doctrees"), "html",
                             status=io.StringIO(), warning=warning, freshenv=True)
                app.build(force_all=True)
            output = (root / "html/index.html").read_text(encoding="utf-8")
            self.assertEqual(warning.getvalue(), "")
            self.assertIn("<strong>Heading</strong>", output)
            self.assertIn('colspan="2"', output)
            self.assertIn('class="footnote', output)
            self.assertIn("<strong>link</strong>", output)
            self.assertIn("see", output)
            self.assertIn("p. 2", output)


if __name__ == "__main__":
    unittest.main()
