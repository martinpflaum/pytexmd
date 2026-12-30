"""Reduced examples from the article conversion audit."""

import tempfile
import unittest
from pathlib import Path

from pytexmd import process_file
from pytexmd.file_loader import load_tex_file, convert_bbl_to_bib
from pytexmd.filter.file_maker import string_to_tree
from pytexmd.filter.preprocessor import do_commands


def convert(source, preamble=""):
    return string_to_tree(
        preamble + r"\begin{document}" + source + r"\end{document}",
        latex_numbering=True,
    ).to_string()


class ArticleConversionTests(unittest.TestCase):
    def test_plain_tex_equation_number(self):
        output = convert(r"$$x=y\eqno (4.2)$$")
        self.assertIn(r"\tag{4.2}", output)
        self.assertNotIn(r"\eqno", output)

    def test_intertext_implicit_and_explicit_breaks(self):
        output = convert(r"""
\begin{align}
a&=b
\intertext{and}
c&=d\\[2pt]
\intertext{finally}
e&=f
\end{align}""")
        self.assertEqual(output.count(r"\tag{"), 3)
        self.assertIn(r"a&=b\tag{1}", output)
        self.assertIn(r"e&=f\tag{3}", output)

    def test_blank_align_rows_advance_counter(self):
        output = convert(r"""
\begin{align}a&=b\notag\\[-6pt]\\c&=d\notag\\\end{align}
\begin{equation}x=y\label{after}\end{equation}
See \eqref{after}.""")
        self.assertIn("[(3)](#after_0)", output)

    def test_duplicate_equations_share_reference_selection(self):
        output = convert(r"""
\begin{equation}a=b\label{again}\end{equation}
\begin{equation}c=d\label{again}\end{equation}
See \eqref{again}.""", r"\mathtoolsset{showonlyrefs}")
        self.assertIn("[(2)](#again_0)", output)

    def test_selective_diagram_does_not_consume_a_number(self):
        output = convert(r"""
\begin{equation}\begin{tikzcd}A\arrow[r]&B\end{tikzcd}\label{unused_diagram}\end{equation}
\begin{equation}\begin{tikzcd}C\arrow[r]&D\end{tikzcd}\label{used_diagram}\end{equation}
\begin{equation}x=y\label{after}\end{equation}
See \eqref{used_diagram} and \eqref{after}.""", r"\mathtoolsset{showonlyrefs}")
        self.assertIn("[(1)](#used_diagram_0)", output)
        self.assertIn("[(2)](#after_0)", output)

    def test_elsarticle_appendix(self):
        output = convert(r"""
\section{Results}\begin{equation}x=y\end{equation}
\appendix\section{Details}\begin{equation}a=b\end{equation}
""", r"\documentclass{elsarticle}")
        self.assertIn(r"\tag{1}", output)
        self.assertIn(r"\tag{A.1}", output)

    def test_format_inside_heading_wrapper(self):
        output = convert(r"""
\section{Results}\begin{equation}x=y\end{equation}
\subsection{Details}\begin{equation}a=b\end{equation}
""", r"""
\renewcommand{\section}{\renewcommand{\theequation}{\thesection.\arabic{equation}}\oldsection}
\renewcommand{\subsection}{\renewcommand{\theequation}{\thesubsection.\arabic{equation}}\oldsubsection}""")
        self.assertIn(r"\tag{1.1}", output)
        self.assertIn(r"\tag{1.1.2}", output)

    def test_inactive_displays_and_parameterized_suppression(self):
        output = convert(r"""
\if0
\begin{equation}x=y\end{equation}
\fi
\begin{align}
a&=b\hideid{draft}\\
c&=d\label{visible}
\end{align}
See \eqref{visible}.""", r"\def\hideid#1{\notag}")
        self.assertIn("[(1)](#visible_0)", output)
        self.assertEqual(output.count(r"\tag{"), 1)

    def test_local_class_equation_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "journal.cls").write_text(r"\numberwithin{equation}{section}", encoding="utf8")
            source = root / "paper.tex"
            source.write_text(r"""\documentclass{journal}
\begin{document}
\section{Results}
\begin{equation}a=b\end{equation}
\end{document}""", encoding="utf8")
            loaded = load_tex_file(str(source)).content
            self.assertIn(r"\tag{1.1}", string_to_tree(loaded, latex_numbering=True).to_string())

    def test_delimited_display_definition(self):
        output = convert(r"""
\display{key}
$$x=y$$
See \eqref{key}.""", r"\def\display#1$$#2$$" r"{\begin{equation}\label#1#2\end{equation}}")
        self.assertIn("[(1)](#key_0)", output)

    def test_equation_register_shared_with_theorem(self):
        output = convert(r"""
\section{Results}
\begin{thm}First.\end{thm}
\begin{equation}x=y\end{equation}
\begin{thm}Next.\end{thm}
\begin{equation}y=z\end{equation}
""", r"""
\newtheorem{thm}{Theorem}[section]
\makeatletter\let\c@equation\c@thm\makeatother
\numberwithin{equation}{section}""")
        self.assertIn(r"\tag{1.2}", output)
        self.assertIn(r"\tag{1.4}", output)

    def test_selective_equation_numbering(self):
        body = r"""
\begin{align}
a&=b\label{unused}\\
c&=d\label{used}
\end{align}
\begin{equation}x=y\end{equation}
See \eqref{used}."""
        for preamble in (r"\mathtoolsset{showonlyrefs}", r"\usepackage{autonum}"):
            output = convert(body, preamble)
            self.assertEqual(output.count(r"\tag{"), 1)
            self.assertIn("[(1)](#used_0)", output)
        self.assertEqual(convert(body, r"\mathtoolsset{showonlyrefs=false}").count(r"\tag{"), 3)

    def test_manual_step_and_nested_tag(self):
        output = convert(r"""
\begin{align*}x&=y\stepcounter{equation}\tag{\theequation}\label{first}\end{align*}
\begin{equation}a=b\tag{\mathsf{A}}\end{equation}
\begin{equation}c=d\end{equation}
See \eqref{first}.""")
        self.assertIn("[(1)](#first_0)", output)
        self.assertIn(r"\tag{2}", output)
        self.assertEqual(output.count(r"\tag{"), 3)

    def test_appendix_counter_reset_and_format(self):
        for environment in ("appendix", "appendices"):
            output = convert(r"""
\def\theequation{\thesection.\arabic{equation}}
\section{Main}
\begin{equation}a=b\end{equation}
\begin{ENV}\section{Details}
\begin{equation}c=d\end{equation}
\end{ENV}""".replace("ENV", environment), r"\counterwithin*{equation}{section}")
            self.assertIn(r"\tag{1.1}", output)
            self.assertIn(r"\tag{A.1}", output)

    def test_longtable_target_stays_out_of_math_columns(self):
        output = convert(r"""
\newcolumntype{L}{>{$}l<{$}}
\begin{longtable}{Lr}
\caption{Values}\label{tab:values}\\
x & 2\\
\end{longtable}
See \ref{tab:values}.""")
        self.assertIn("[1](#tab:values_0)", output)
        self.assertIn("(tab:values_0)=", output)
        self.assertNotIn(r"$\label", output)

    def test_inactive_label_cannot_shadow_an_equation(self):
        output = convert(r"""
\begin{equation}\label{active}a=b\end{equation}
\iffalse\begin{equation}\label{active}x=y\end{equation}\fi
See \eqref{active}.""")
        self.assertIn("[(1)](#active_0)", output)
        self.assertNotIn("duplicate", output)

    def test_braced_cleveref_keys_can_contain_commas(self):
        output = convert(r"\section{Start}\label{a,b}\section{End}\label{c}\cref{{a,b}, {c}}")
        self.assertIn("[1](#a,b_0), [2](#c_0)", output)

    def test_theorem_label_alias_and_math_wrapped_item_label(self):
        output = convert(r"""
\section{Start}
\begin{thm}\thlabel{result}Statement.\end{thm}
\begin{enumerate}\item$\label{part}$ Value.\end{enumerate}
See \ref{result} and \ref{part}.
""", r"\newtheorem{thm}{Theorem}[section]")
        self.assertIn("[1.1](#result_0)", output)
        self.assertIn("[1](#part_0)", output)

    def test_local_style_wrappers_number_equations_and_theorems(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "defs.sty").write_text(r"""
\newtheorem{claim}{Claim}
\newcommand{\statement}[3]{\newtheorem{#1}{#2}[#3]}
\statement{result}{Result}{section}
\newcommand{\shared}[3]{\newaliascnt{#1}{#3}\newtheorem{#1}[#1]{#2}}
\shared{observation}{Observation}{result}
\numberwithin{equation}{section}
\newcommand{\lbl}[1]{\label{#1}}
\newcommand{\omitnumber}{\nonumber}
\newcommand{\eq}[1]{\begin{equation}#1\end{equation}}
\endinput
\newtheorem{unused}{Unused}""", encoding="utf8")
            source = root / "main.tex"
            source.write_text(r"""\usepackage{defs}
\begin{document}
\section{Results}
\begin{align}x&=y\omitnumber\end{align}
\eq{\lbl{foo}x=1}
\begin{claim}\label{claim}Test.\end{claim}
See \eqref{foo} and \ref{claim}.
\end{document}""", encoding="utf8")
            loaded = load_tex_file(str(source)).content
            self.assertNotIn("Unused", loaded)
            self.assertIn(r"\newtheorem{result}{Result}[section]", loaded)
            self.assertIn(r"\newtheorem{observation}[result]{Observation}", loaded)
            output = string_to_tree(loaded, latex_numbering=True).to_string()
            self.assertIn("[(1.1)](#foo_0)", output)
            self.assertIn("[1](#claim_0)", output)

    def test_title_label_with_comma_is_a_single_reference(self):
        output = convert(r"\section{Objects\label{sec:(x,y)}}See \ref{sec:(x,y)}.")
        self.assertIn("(sec:(x,y)_0)=\n## 1 Objects", output)
        self.assertIn("[1](#sec:(x,y)_0)", output)

    def test_label_placeholders_and_discarded_drafts_do_not_rename_real_targets(self):
        output = convert(r"\section{Start}\first{one}\second{two}See \ref{one} and \ref{two}.",
                         r"\newcommand{\first}[1]{\section{A}\label{#1}}"
                         r"\newcommand{\second}[1]{\section{B}\label{#1}}")
        self.assertIn("[2](#one_0) and [3](#two_0)", output)
        repeated = convert(r"\section{Draft}\label{draft}\end{document}\section{Old}\label{draft}")
        self.assertIn("(draft_0)=", repeated)

    def test_unbraced_citation_does_not_consume_punctuation(self):
        output = convert(r"\cite B, \cite{DP} and \cite P.")
        self.assertIn("{cite:p}`B`, {cite:p}`DP` and {cite:p}`P`.", output)

    def test_emphasis_does_not_capture_display_fences(self):
        output = convert(r"\emph{See\begin{equation}\label{eq}a=b\end{equation}}")
        self.assertIn("*See*\n(eq_0)=\n:::{math}", output)
        self.assertNotIn(":::</em>", output)
        self.assertNotIn(":::*", output)

    def test_display_after_custom_item_marker_has_an_independent_anchor(self):
        output = convert(r"\begin{itemize}\item[(ii)]\begin{equation}\label{x}a=b\end{equation}\end{itemize}")
        self.assertIn("(ii)\n\n(x_0)=\n:::{math}", output)

    def test_escaped_dollar_and_math_after_line_break(self):
        output = convert(r"Price \$5.\\$x_i$ and $y_j$.")
        self.assertIn(r"Price \$5.", output)
        self.assertIn("$x_i$", output)
        self.assertNotIn("BACKSLASHDOLLAR", output)

    def test_comment_environment_does_not_add_figures(self):
        output = convert(r"""\begin{comment}
\begin{figure}\includegraphics{old.eps}\caption{Hidden}\end{figure}
\end{comment}
\begin{figure}\caption{Active}\end{figure}""")
        self.assertNotIn("old.eps", output)
        self.assertNotIn("Hidden", output)
        self.assertIn("Figure 1: Active", output)

    def test_natural_width_multirow_accepts_bare_star(self):
        output = convert(r"\begin{tabular}{cc}\multirow{2}*{group}&A\\&B\end{tabular}")
        self.assertIn('rowspan="2"', output)
        self.assertEqual(output.count("group"), 1)

    def test_external_url_forms(self):
        output = convert(r"\url{{https://example.org/a}} \url{bit.ly/test} \url{DOI:10.1234/abc}")
        for target in ("https://example.org/a", "https://bit.ly/test", "https://doi.org/10.1234/abc"):
            self.assertIn(f"(<{target}>)", output)

    def test_biblatex_thesis_and_journal_fields_in_generated_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "paper.tex"
            source.write_text(r"\begin{document}\cite{th,art}\bibliography{refs}\end{document}", encoding="utf8")
            bib = root / "refs.bib"
            bib.write_text("""@thesis{th, type={phdthesis}, author={Doe, A}, title={Work},
                institution={University}, date={2008-07}, url={1234567,1234.56789}}
                @article{art, title={Study}, journaltitle={Journal}, date={2010}}""", encoding="utf8")
            process_file(str(source), str(root / "site"), single_page=True)
            from pybtex.database import parse_file
            entries = parse_file(str(next((root / "site/source").glob("*.bib")))).entries
            self.assertEqual(entries["th"].type, "phdthesis")
            self.assertEqual(entries["th"].fields["school"], "University")
            self.assertEqual(entries["th"].fields["year"], "2008")
            self.assertIn("1234567,1234.56789", entries["th"].fields["note"])
            self.assertNotIn("url", entries["th"].fields)
            self.assertEqual(entries["art"].fields["journal"], "Journal")
            self.assertIn("@thesis", bib.read_text(encoding="utf8"))

    def test_commented_bibliography_entries_are_not_imported(self):
        bib = convert_bbl_to_bib(r"""\begin{thebibliography}{1}
  %\bibitem{}{Disabled}
  \bibitem{visible}Active.
  % \bibitem{old}Obsolete
\end{thebibliography}""")
        self.assertIn("Active", bib)
        self.assertNotIn("Disabled", bib)
        self.assertNotIn("Obsolete", bib)

    def test_text_command_consumes_one_unbraced_token(self):
        self.assertIn("<u>T</u>est", convert(r"\underline Test"))

    def test_custom_list_labels_leave_nested_equations_out_of_code_blocks(self):
        output = convert(r"""
\begin{itemize}\item[Case A] First
\begin{itemize}\item[Case B] Second
\begin{equation}x=1\label{eq}\end{equation}
\end{itemize}\end{itemize}""")
        self.assertIn("\n(eq_0)=\n:::{math}", output)

    def test_separate_footnotes_follow_source_order_across_theorems(self):
        output = convert(r"""
\begin{theorem}A\footnotemark\end{theorem}
\footnotetext{Alpha}B\footnotemark\footnotetext{Beta}
""", r"\newtheorem{theorem}{Theorem}")
        for i, (letter, text) in enumerate((("A", "Alpha"), ("B", "Beta")), 1):
            self.assertIn(f"{letter}[^pytexmd-note-{i}]", output)
            self.assertIn(f"[^pytexmd-note-{i}]: {text}", output)

    def test_gnuplot_setup_stays_in_the_drawing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.tex").write_text(r"\begin{document}\input{plot}\end{document}", encoding="utf8")
            (root / "plot.tex").write_text(r"""% GNUPLOT: LaTeX picture with Postscript
\begingroup
\providecommand\color[2][]{}
\begin{picture}(10,10)\put(0,0){Axis}\end{picture}
\endgroup""", encoding="utf8")
            output = string_to_tree(load_tex_file(str(root / "main.tex")).content).to_string()
            self.assertIn("{tikz}", output)
            self.assertIn(r"\put(0,0){Axis}", output)

    def test_explicit_encoding_for_manuscript_and_included_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "paper.tex"
            source.write_text(r"\begin{document}\section{Café}\input{example}\end{document}",
                              encoding="mac_roman")
            (root / "example.tex").write_text("The author’s example.", encoding="mac_roman")
            process_file(str(source), str(root / "out"), single_page=True, source_encoding="mac_roman")
            output = (root / "out/source/index.md").read_text(encoding="utf-8")
            self.assertIn("Café", output)
            self.assertIn("The author’s example.", output)

    def test_bibliography_fallback_keeps_the_native_link(self):
        output = convert(r"\providecommand{\href}[2]{#2}\href{https://example.org/a%20b}{Source}")
        self.assertIn("[Source](<https://example.org/a%20b>)", output)
        self.assertNotIn("#2", output)

    def test_repeated_section_labels_do_not_attach_to_the_next_definition(self):
        output = convert(r"""
\section{Measure spaces}\label{measure}
\label{measure}\label{alias}
\begin{definition}\label{def}Here.\end{definition}
See \ref{measure}, \ref{alias}, and \ref{def}.
""", r"\newtheorem{definition}{Definition}[section]")
        self.assertIn("(measure_0)=\n(alias_0)=\n## 1 Measure spaces", output)
        self.assertIn("[1](#measure_0), [1](#alias_0), and [1.1](#def_0)", output)

    def test_subfigures_use_parent_number_and_reset_letters(self):
        output = convert(r"""
\begin{figure}
\begin{subfigure}{.3\textwidth}A\caption{Red}\label{left}\end{subfigure}
\begin{subfigure}{.3\textwidth}B\caption{Blue}\label{right}\end{subfigure}
\caption{Both}\end{figure}
\begin{figure}\caption{Next}
\begin{subfigure}{.3\textwidth}C\caption{Green}\label{last}\end{subfigure}
\end{figure}
\ref{left}, \ref{right}, \ref{last}.
""", r"\usepackage{subcaption}")
        self.assertIn("[1a](#left_0), [1b](#right_0), [2a](#last_0)", output)
        for caption in ("(a) Red", "(b) Blue", "(a) Green", "Figure 1: Both", "Figure 2: Next"):
            self.assertIn(caption, output)

    def test_legacy_subfigure_uses_parenthesized_reference(self):
        output = convert(r"""
\begin{figure}\subfigure[Red]{A\label{left}}\subfigure[Blue]{B\label{right}}
\caption{Both}\label{both}\end{figure}
\ref{left}, \ref{right}, \ref{both}.
""", r"\usepackage{subfigure}")
        self.assertIn("[1(a)](#left_0), [1(b)](#right_0), [1](#both_0)", output)

    def test_tikz_nodes_are_shared_only_with_sibling_drawings_that_need_them(self):
        output = convert(r"""
\begin{figure}
\begin{tikzpicture}\node (x) at (0,0) {};\node (y) at (1,1) {};\end{tikzpicture}
\begin{tikzpicture}\node (y) at (2,2) {};\draw (x) -- (y);\end{tikzpicture}
\end{figure}
\begin{figure}\begin{tikzpicture}\draw (x) -- (y);\end{tikzpicture}\end{figure}
""")
        self.assertEqual(output.count(r"\node (x) at (0,0)"), 2)
        self.assertEqual(output.count(r"\node (y) at (1,1)"), 1)
        self.assertEqual(output.count(r"\begin{scope}[overlay,opacity=0]"), 1)

    def test_newif_switches_respect_source_order_and_skipped_assignments(self):
        output = convert(r"""
\iffalse\showplottrue\fi
\ifshowplot\begin{figure}\caption{Hidden}\end{figure}\else Plain.\fi
\iftrue\showplottrue\fi
\ifshowplot\begin{figure}\caption{Visible}\label{shown}\end{figure}\fi
\showplotfalse\ifshowplot Also hidden.\fi
See \ref{shown}.
""", r"\newif\ifshowplot")
        self.assertIn("Plain.", output)
        self.assertNotIn("hidden", output.lower())
        self.assertIn("Figure 1: Visible", output)
        self.assertIn("[1](#shown_0)", output)

    def test_newif_assignments_follow_macro_calls_and_groups(self):
        output = convert(r"""
\ifshowplot Hidden before.\fi
{\enableplot\ifshowplot Local plot.\fi}
\ifshowplot Hidden after.\fi
\enableplot\ifshowplot Last plot.\fi
""", r"\newif\ifshowplot\newcommand{\enableplot}{\showplottrue}")
        self.assertNotIn("Hidden", output)
        self.assertIn("Local plot.", output)
        self.assertIn("Last plot.", output)

    def test_inactive_figures_do_not_change_numbering(self):
        output = convert(r"""
\iffalse
\begin{figure}\caption{Hidden}\end{figure}
\iftrue ignored\else ignored\fi
\else
\begin{figure}\caption{Visible}\label{fig:visible}\end{figure}
\fi
\begin{table}\caption{Data}\label{tab:data}\end{table}
See \ref{fig:visible} and \ref{tab:data}.
""")
        self.assertNotIn("Hidden", output)
        self.assertIn("Figure 1: Visible", output)
        for label, kind in (("fig:visible", "figure"), ("tab:data", "table")):
            self.assertRegex(output, r"\(" + label + r"_0\)=\n:+\{container\} pytexmd-" + kind)
            self.assertIn(f"[1](#{label}_0)", output)

    def test_literal_conditionals_preserve_math_and_verbatim(self):
        output = convert(r"""
\iftrue $a\iff b$ \else hidden\fi
\verb|\iffalse literal\fi|
\iffalse \ifx\a\b ignored\else ignored\fi \else visible\fi
""")
        self.assertIn(r"$a\iff b$", output)
        self.assertIn(r"\iffalse literal\fi", output)
        self.assertIn("visible", output)
        self.assertNotIn("hidden", output)
        self.assertNotIn("ignored", output)

    def test_delimited_math_macro_counts_rows_and_respects_groups(self):
        output = convert(r"\startalign a&=b\\c&=d\stopalign \begin{equation}x=y\end{equation}",
                         r"\def\startalign#1\stopalign{\begin{align}#1\end{align}}")
        for number in range(1, 4):
            self.assertIn(r"\tag{" + str(number) + "}", output)
        self.assertEqual(do_commands(r"\def\foo#1\stop{[#1]}\foo{\stop} x\stop"), r"[{\stop} x]")

    def test_float_algorithm_has_an_independent_counter(self):
        output = convert(r"""
\section{Method}
\begin{algorithm}[ht]\caption{Update}
\begin{algorithmic}\label{alg:update}
\FOR{$k$ steps}\STATE{Adjust $x$.}\ENDFOR
\end{algorithmic}\end{algorithm}
See \ref{alg:update}.
""", r"\usepackage{algorithm}")
        self.assertIn("Algorithm 1: Update", output)
        self.assertIn("[1](#alg:update_0)", output)
        self.assertIn("**for**", output)
        self.assertIn("Adjust $x$.", output)
        self.assertNotIn(r"\STATE", output)

    def test_resized_tabulary_preserves_rows_and_column_alignment(self):
        output = convert(r"""
\resizebox{\linewidth}{!}{\begin{tabulary}{\linewidth}{L|C|R}
Name & Value & Units\tabularnewline
\specialrule{1pt}{-1pt}{0pt}
Length & $x$ & cm\\
\end{tabulary}}
""")
        self.assertEqual(output.count("<tr>"), 2)
        self.assertIn("text-align: center", output)
        self.assertIn("text-align: right", output)
        self.assertNotIn(r"\resizebox", output)

    def test_bare_domain_url_and_relative_href(self):
        output = convert(r"\url{github.com} \href{guide.html}{Guide}")
        self.assertIn("[github.com](<https://github.com>)", output)
        self.assertIn("[Guide](<guide.html>)", output)

    def test_strut_before_multirow_and_in_body_column_definition(self):
        output = convert(r"""
\newcolumntype{Y}[1]{p{#1}}
\begin{tabular}{Y{2cm}c}
\hline\rule{0pt}{2.0ex}\multirow{2}{*}{Group} & One\\
 & Two\\
\end{tabular}
""")
        self.assertIn('rowspan="2"', output)
        self.assertIn('width: 2cm', output)
        self.assertNotIn(r"\newcolumntype", output)
        self.assertNotIn(r"\rule", output)
