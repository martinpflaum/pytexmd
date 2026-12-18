import tempfile
import unittest
from pathlib import Path

from pybtex.database import parse_string

from pytexmd.file_loader import load_tex_file
from pytexmd.core import process_file
from pytexmd.external_refs import load_pdf_labels
from pytexmd.filter.bibtex.core import convert_bbl_to_bib
from pytexmd.filter.file_maker import split_document_to_files, string_to_tree


class BookConversionTests(unittest.TestCase):
    def test_equations_diagrams_figures_and_tables_keep_distinct_counters(self):
        source = r"""\documentclass{book}
\begin{document}
\chapter{Numbers}
\begin{equation}a=1\label{first}\end{equation}
\begin{equation}\label{diagram}
\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}
\end{equation}
\begin{equation}\tag{D}\label{tagged}
\begin{tikzpicture}\draw (0,0)--(1,0);\end{tikzpicture}
\end{equation}
\begin{align}
b &= \begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}\label{row-a}\\
c &= 3\notag\\
d &= 4\label{row-b}
\end{align}
\begin{figure}\caption{Drawing}\label{fig}\end{figure}
\begin{longtable}{l}Header\\\end{longtable}
\begin{table}\caption{Values}\label{tab}\begin{tabular}{c}Value\\\end{tabular}\end{table}
\begin{longtable}{l}\caption{Long table}\label{long}\\ Value\\\end{longtable}
See \eqref{tagged}, \eqref{row-b}, \ref{fig}, and \ref{tab}.
\end{document}"""
        document = string_to_tree(source, latex_numbering=True)
        expected = {"first": "1.1", "diagram": "1.2", "tagged": "D",
                    "row-a": "1.3", "row-b": "1.4", "fig": "1.1", "tab": "1.2", "long": "1.3"}
        self.assertEqual({key: document.label_registry.names[document.label_registry.targets[key][0]]
                          for key in expected}, expected)
        output = document.to_string()
        for caption in ("{tikz} (1.2)", "{tikz} (D)", "Figure 1.1: Drawing",
                        "Table 1.2: Values", "Table 1.3: Long table"):
            self.assertIn(caption, output)
        self.assertIn(r"\text{(1.3)}", output)
        self.assertIn(r"\text{(1.4)}", output)
        self.assertIn("[(D)](#tagged_0), [(1.4)](#row-b_0), [1.1](#fig_0), and [1.2](#tab_0)", output)

    def test_pdf_aux_numbers_override_matching_web_labels(self):
        source = r"""\documentclass{book}
\begin{document}
\chapter{A chapter}\label{chapter}
\begin{equation}\label{equation}x=1\end{equation}
See \ref{chapter} and \eqref{equation}.
\end{document}"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            aux = root / "book.aux"
            aux.write_text(r"\@input{chapter.aux}" + "\n", encoding="utf-8")
            (root / "chapter.aux").write_text(
                r"\newlabel{chapter}{{{X.7}}{42}}" + "\n"
                + r"\newlabel{equation}{{X.7.3}{43}}" + "\n", encoding="utf-8"
            )
            output = string_to_tree(source, latex_numbering=True, pdf_labels=load_pdf_labels(aux)).to_string()
        self.assertIn("X.7 A chapter", output)
        self.assertIn(r"\tag{X.7.3}", output)
        self.assertIn("[X.7](#chapter_0)", output)
        self.assertIn("[(X.7.3)](#equation_0)", output)

    def test_appendix_chapters_are_numbered_and_grouped_outside_the_last_part(self):
        source = r"""\documentclass{book}
\begin{document}
\frontmatter
\chapter{Preface}Before.
\mainmatter
\part{Main text}\chapter{Body}Main.
\appendix
\chapter{First appendix}\label{app:first}
\section{Details}First.
\chapter{Second appendix}\label{app:second}
\section{Details}See \ref{app:first} and \ref{app:second}.
\backmatter
\chapter{Afterword}Closing text.
\end{document}"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            document = string_to_tree(source, latex_numbering=True)
            split_document_to_files(document, directory, depth=2, include_bibliography=True, project_title="Book")
            toc = (root / "index.md").read_text(encoding="utf-8")
            self.assertIn(":caption: Front Matter\n\npreface", toc)
            self.assertIn(":caption: Main Matter\n\nmain_text", toc)
            self.assertIn("# Preface", (root / "preface.md").read_text(encoding="utf-8"))
            self.assertIn("# 1 Body", (root / "body.md").read_text(encoding="utf-8"))
            self.assertIn(":caption: Appendices\n\nfirst_appendix\nsecond_appendix", toc)
            self.assertIn(":caption: Back Matter\n\nafterword\nreferences", toc)
            part = (root / "main_text.md").read_text(encoding="utf-8")
            self.assertNotIn("first_appendix", part)
            self.assertIn("# A First appendix", (root / "first_appendix.md").read_text(encoding="utf-8"))
            self.assertIn("# B Second appendix", (root / "second_appendix.md").read_text(encoding="utf-8"))
            self.assertIn("# A.1 Details", (root / "details.md").read_text(encoding="utf-8"))
            second = (root / "details_2.md").read_text(encoding="utf-8")
            self.assertIn("# B.1 Details", second)
            self.assertIn("[A](#app:first_0) and [B](#app:second_0)", second)

    def test_manual_appendix_part_keeps_its_numbered_child_toctree(self):
        source = r"""\documentclass{book}
\begin{document}
\part{Main text}\chapter{Body}Main.
\renewcommand\thechapter{A.\arabic{chapter}}
\setcounter{chapter}{3}
\part*{Appendix A. Mathematical Toolbox}
\chapter{$C^{\ast}$-Algebras}
\section{Infinite tensor products}An appendix section.
\part*{Back Matter}Closing text.
\end{document}"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            document = string_to_tree(source, latex_numbering=True)
            split_document_to_files(document, directory, depth=3, include_bibliography=False, project_title="Book")
            index = (root / "index.md").read_text(encoding="utf-8")
            self.assertIn(":caption: Appendices\n\nappendix_a_mathematical_toolbox", index)
            parent = (root / "appendix_a_mathematical_toolbox.md").read_text(encoding="utf-8")
            self.assertIn("# Appendix A. Mathematical Toolbox", parent)
            self.assertIn("\ncast_algebras\n", parent)
            self.assertNotIn(":caption: Appendices", parent)
            chapter = (root / "cast_algebras.md").read_text(encoding="utf-8")
            self.assertIn(r"# A.4 $C^{\ast}$-Algebras", chapter)
            self.assertIn("\ninfinite_tensor_products\n", chapter)
            section = (root / "infinite_tensor_products.md").read_text(encoding="utf-8")
            self.assertIn("# A.4.1 Infinite tensor products", section)

    def test_appendix_counter_formats_match_the_print_edition(self):
        source = r"""\documentclass{book}
\renewcommand\thesection{\arabic{chapter}.\arabic{section}}
\begin{document}
\chapter{Body}\section{Details}
\appendix\chapter{Supplement}\section{Details}
\end{document}"""
        output = string_to_tree(
            source, latex_numbering=True,
            appendix_counter_formats={"section": r"\thechapter.\arabic{section}"},
        ).to_string()
        self.assertIn("1.1 Details", output)
        self.assertIn("A.1 Details", output)

    def test_inline_math_references_in_footnote_definitions(self):
        source = r"""\newtheorem{lemma}{Lemma}[section]
\begin{document}\section{First}
\begin{lemma}\label{local}Local.\end{lemma}
Text\footnote{See $\ref{local}$ and \(\ref{later}\).
Also $x_{\ref{later}}$ and $y_{\eqref{eq:later}}$;
unknown $\ref{missing}$ and escaped $x_{\\ref{local}}$.}
\section{Second}\begin{lemma}\label{later}Later.\end{lemma}
\begin{equation}\label{eq:later}x=1\end{equation}
\end{document}"""
        document = string_to_tree(source, latex_numbering=True)
        whole = document.to_string()
        with tempfile.TemporaryDirectory() as directory:
            split_document_to_files(document, directory, depth=2, include_bibliography=False)
            first = (Path(directory) / "first.md").read_text(encoding="utf-8")
            second = (Path(directory) / "second.md").read_text(encoding="utf-8")
        for output in (whole, first):
            self.assertIn("[1.1](#local_0) and [2.1](#later_0)", output)
            self.assertIn(r"$x_{\text{2.1}}$ and $y_{\text{(1)}}$", output)
            self.assertIn(r"$\ref{missing}$", output)
            self.assertIn(r"$x_{\\ref{local}}$", output)
        self.assertIn(":name: later_0", second)
        self.assertIn("(eq:later_0)=", second)
        self.assertNotIn("[^pytexmd-note-1]:", second)

    def test_inline_math_references_use_document_numbers_across_pages(self):
        source = r"""\newtheorem{lemma}{Lemma}[section]
\begin{document}\section{First}
\begin{lemma}\label{local}Statement.\end{lemma}
In $x_{\ref{local}} + y^{\ref{later}}$ and \(z_{\eqref{eq:later}}\).
Standalone $\ref{local}$ and $\ref{later}$.
Unresolved $x_{\ref{missing}}$ and escaped $x_{\\ref{local}}$.
\section{Second}\begin{lemma}\label{later}Later.\end{lemma}
\begin{equation}\label{eq:later}x=1\end{equation}
\end{document}"""
        document = string_to_tree(source, latex_numbering=True)
        with tempfile.TemporaryDirectory() as directory:
            split_document_to_files(document, directory, depth=2, include_bibliography=False)
            first = (Path(directory) / "first.md").read_text(encoding="utf-8")
            second = (Path(directory) / "second.md").read_text(encoding="utf-8")
        self.assertIn(r"$x_{\text{1.1}} + y^{\text{2.1}}$", first)
        self.assertIn(r"$z_{\text{(1)}}$", first)
        self.assertIn("Standalone [1.1](#local_0) and [2.1](#later_0)", first)
        self.assertIn(r"$x_{\ref{missing}}$", first)
        self.assertIn(r"$x_{\\ref{local}}$", first)
        self.assertIn(":name: later_0", second)
        self.assertIn("(eq:later_0)=", second)

    def test_equation_ref_and_eqref_have_distinct_parentheses(self):
        source = r"""\newtheorem{lemma}[subsection]{Lemma}
\numberwithin{equation}{subsection}
\begin{document}\section{Categories}
See (\ref{equation-compose}) and \eqref{equation-compose}.
\begin{lemma}\label{lemma-first}Statement.\end{lemma}
\begin{equation}\label{equation-compose}x=1\end{equation}
\begin{lemma}\label{lemma-next}Next.\end{lemma}
\ref{lemma-first}, \ref{lemma-next}.\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        self.assertIn("([1.1.1](#equation-compose_0))", output)
        self.assertIn("[(1.1.1)](#equation-compose_0)", output)
        self.assertIn("[1.1](#lemma-first_0), [1.2](#lemma-next_0)", output)

    def test_multicols_heading_and_content_are_linearized_before_splitting(self):
        source = r"""\begin{document}\section{First}Text.
\begin{multicols}{2}[\section{Other chapters}][1cm]
\begin{enumerate}\item One.\item Two.\end{enumerate}
\end{multicols}\end{document}"""
        document = string_to_tree(source)
        with tempfile.TemporaryDirectory() as directory:
            split_document_to_files(document, directory, depth=2, include_bibliography=False)
            output = (Path(directory) / "other_chapters.md").read_text(encoding="utf-8")
        self.assertIn("One.", output)
        self.assertIn("Two.", output)
        self.assertNotIn("multicols", output)
        self.assertNotIn("1cm", output)

    def test_unresolved_cross_chapter_reference_keeps_key(self):
        output = string_to_tree(r"\begin{document}See \ref{algebra-lemma-example}.\end{document}").to_string()
        self.assertIn("[unresolved: algebra-lemma-example]", output)

    def test_multicols_normalization_preserves_math_and_unclosed_input(self):
        from pytexmd.filter.extended import linearize_multicols
        math = r"$\begin{multicols}{2}x\end{multicols}$"
        malformed = r"\begin{multicols}{2}unfinished"
        self.assertEqual(linearize_multicols(math + malformed), math + malformed)

    def test_math_primes_and_tildes_are_not_rewritten_as_prose(self):
        source = r"""\begin{document}$P'' \sim Q~x$
\begin{equation}x''=y~z\end{equation}
“Prose” and ``quotes''.\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertIn(r"$P'' \sim Q~x$", output)
        self.assertIn("x''=y~z", output)
        self.assertIn("“quotes”", output)

    def test_math_spaces_and_hook_arrows_survive_labeled_displays(self):
        source = r"""\begin{document}
$ f \circ s \ $
\begin{equation}\label{hook}X\lhook\!\longrightarrow Y\end{equation}
\textbf{to do:}By definition.
\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertIn(r"$f \circ s \,$", output)
        self.assertIn(r"X\hookrightarrow Y", output)
        self.assertIn("<strong>to do:</strong>By definition.", output)

    def test_rebuild_removes_obsolete_pages_but_preserves_user_notes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            main, output = root / "main.tex", root / "site"
            main.write_text(r"\begin{document}\section{Old title}Content.\end{document}", encoding="utf-8")
            process_file(str(main), str(output))
            notes = output / "source/notes.md"
            notes.write_text("# User notes", encoding="utf-8")
            stale_html = output / "build/html/old_title.html"
            stale_html.parent.mkdir(parents=True)
            stale_html.write_text("Old page", encoding="utf-8")
            main.write_text(r"\begin{document}\section{New title}Content.\end{document}", encoding="utf-8")
            process_file(str(main), str(output))
            self.assertTrue((output / "source/new_title.md").is_file())
            self.assertFalse((output / "source/old_title.md").exists())
            self.assertFalse(stale_html.exists())
            self.assertEqual(notes.read_text(encoding="utf-8"), "# User notes")

    def test_case_distinct_latex_labels_keep_distinct_sphinx_targets(self):
        source = r"""\begin{document}
\section{First}\label{case:Ab}First.
\section{Second}\label{case:AB}Second.
See \ref{case:Ab} and \ref{case:AB}.\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        self.assertIn("[1](#case:Ab_0)", output)
        self.assertIn("[2](#case:AB_1)", output)

    def test_math_macro_expansion_preserves_tokens_and_simple_conditionals(self):
        source = r"""\renewcommand{\P}{\mathbb{P}}
\newcommand{\inner}[1]{\langle #1 \rangle}
\newcommand{\field}[1]{\ifx k#1 \Bbbk\else \mathbb{#1}\fi}
\begin{document}$\P$, $\inner{z,w}w$, $\field{k}$, $\field{R}$\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertIn(r"$\mathbb{P}$", output)
        self.assertIn(r"$\langle z,w \rangle w$", output)
        self.assertIn(r"$\Bbbk$", output)
        self.assertIn(r"$\mathbb{R}$", output)
        self.assertNotIn(r"\ifx", output)

    def test_resumed_axioms_honor_counter_adjustments(self):
        source = r"""\begin{document}
\begin{enumerate}[label=(A\arabic*)]\setcounter{enumi}{-1}
\item\label{a0}Zero.\item\label{a1}First.\end{enumerate}
\begin{enumerate}[label=(A\arabic*)$^\circ$,resume]
\addtocounter{enumi}{-1}\item\label{a1dual}First dual.\end{enumerate}
\begin{enumerate}[label=(A\arabic*),resume]\item\label{a2}Second.\end{enumerate}
See \ref{a1dual} and \ref{a2}.\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertIn("(A0)\n: Zero.", output)
        self.assertIn("(A1)\n: First.", output)
        self.assertIn(r"[(A1)$^\circ$](#a1dual_0)", output)
        self.assertIn("[(A2)](#a2_0)", output)

    def test_typed_labels_and_math_list_labels_are_valid_references(self):
        source = r"""\newtheorem{theorem}{Theorem}[section]
\begin{document}\section{Measure theory}\label[section]{sec:measure}
\begin{theorem}\label[theorem]{thm:measure}Statement.\end{theorem}
\begin{enumerate}[label={($\sigma_{\arabic*}$)},ref={A\arabic*}]
\item\label{ax:one}First axiom.
\item Second axiom\label{ax:two}.
\end{enumerate}
See \ref{thm:measure}, \ref{sec:measure}, \ref{ax:one}, and \ref{ax:two}.\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        self.assertIn("[1.1](#thm:measure_0)", output)
        self.assertIn("[1](#sec:measure_0)", output)
        self.assertIn(r"($\sigma_{1}$)", output)
        self.assertIn("Second axiom.", output)
        self.assertIn("[A1](#ax:one_0)", output)
        self.assertIn("[A2](#ax:two_0)", output)
        self.assertNotIn("[theorem]", output)

    def test_nested_enumeration_references_follow_latex_prefixes(self):
        source = r"""\documentclass{book}
\begin{document}
\begin{enumerate}\item One
\begin{enumerate}\item Two
\begin{enumerate}\item Three\label{third}
\begin{enumerate}\item Four\label{fourth}\end{enumerate}
\end{enumerate}\end{enumerate}\end{enumerate}
See \ref{third} and \ref{fourth}.
\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        self.assertIn("[1(a)i](#third_0) and [1(a)iA](#fourth_0)", output)

    def test_depth_formatting_keeps_spaces_outside_emphasis(self):
        output = string_to_tree(
            r"\begin{document}A \textbf{maximal } sequence and \emph{ regular } element.\end{document}"
        ).to_string()
        self.assertIn("A **maximal**  sequence and  *regular*  element.", output)
        self.assertNotIn("maximal **", output)

    def test_missing_citations_keep_keys_and_notes_instead_of_empty_brackets(self):
        source = r"\begin{document}\cite[see][p. 7]{known,absent} \cite{absent}\end{document}"
        with self.assertWarnsRegex(UserWarning, "Bibliography entry unavailable: absent"):
            document = string_to_tree(source, available_citation_keys={"known"})
            output = document.to_string()
        self.assertIn("{cite:p}`{see}known`", output)
        self.assertIn("[absent, p. 7]", output)
        self.assertEqual(document.missing_citations, {"absent"})
        self.assertNotIn("[]", output)

    def test_prose_accents_do_not_consume_command_prefixes(self):
        document = string_to_tree(r"""\begin{document}
Fran\c{c}ois and G{\v{o}}del, \textsf{a typeface} and \S 16.
\cite{one}\end{document}""")
        output = document.to_string()
        self.assertIn("François and Gǒdel, a typeface and § 16.", output)
        self.assertIn("{cite:p}`one`", output)

    def test_book_counters_follow_latex_order_and_keep_references_local(self):
        source = r"""
\documentclass{book}
\numberwithin{equation}{section}
\newtheorem{thm}[subsection]{Theorem}
\newcommand\para{\par\refstepcounter{subsection}\textbf{\thesubsection}\space}
\begin{document}
\frontmatter
\chapter{Preface}
\mainmatter
\chapter{Analysis}\label{chapter}
\section{Functions}
\para First paragraph.
\begin{thm}\label{thm:one}Here is a statement.\end{thm}
\subsection{Limits}
\begin{align}
x &= 1\label{eq:first}\\
y &= 2\notag\\
z &= 3\label{eq:last}
\end{align}
See \ref{thm:one} and \eqref{eq:last}.
\end{document}
"""
        first = string_to_tree(source, latex_numbering=True)
        second = string_to_tree(source, latex_numbering=True)
        for document in (first, second):
            output = document.to_string()
            self.assertIn("# Preface", output)
            self.assertIn("# 1 Analysis", output)
            self.assertIn("{admonition} Paragraph 1.1.1", output)
            self.assertIn("{admonition} Theorem 1.1.2", output)
            self.assertIn("### 1.1.3 Limits", output)
            self.assertIn(r"x &= 1\tag{1.1.1}", output)
            self.assertIn(r"z &= 3\tag{1.1.2}", output)
            self.assertIn("[1.1.2](#thm:one_0)", output)
            self.assertIn("[(1.1.2)](#eq:last_0)", output)

    def test_parts_are_numbered_in_front_and_back_matter(self):
        source = r"""\documentclass{book}
\begin{document}
\frontmatter\part{Front}\chapter{Preface}
\mainmatter\part{Main}\chapter{Body}
\backmatter\part{Back}\chapter{Afterword}
\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        for expected in ("I Front", "II Main", "III Back", "1 Body"):
            self.assertIn(expected, output)
        self.assertIn("# Preface", output)
        self.assertIn("# Afterword", output)

    def test_book_class_without_chapter_still_uses_chapter_counters(self):
        source = r"""\documentclass{book}
\newtheorem{thm}{Theorem}[section]
\begin{document}\section{First}
\begin{thm}\label{t}Statement.\end{thm}
\begin{equation}x=1\label{e}\end{equation}
See \ref{t} and \eqref{e}.\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        self.assertIn("0.1 First", output)
        self.assertIn("Theorem 0.1.1", output)
        self.assertIn(r"x=1\tag{1}", output)
        self.assertIn("[(1)](#e_0)", output)

    def test_empty_theorem_advances_shared_counter_and_resets(self):
        source = r"""\newtheorem{thm}{Theorem}[section]
\newtheorem{definition}[thm]{Definition}
\begin{document}\section{First}
\begin{thm}\end{thm}
\begin{definition}\label{d}A definition.\end{definition}
\section{Second}\begin{thm}\label{t}A theorem.\end{thm}
\ref{d}, \ref{t}.\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        self.assertIn("Theorem 1.1", output)
        self.assertIn("Definition 1.2", output)
        self.assertIn("Theorem 2.1", output)
        self.assertIn("[1.2](#d_0)", output)
        self.assertIn("[2.1](#t_0)", output)

    def test_equation_tags_suppression_and_section_resets(self):
        source = r"""\numberwithin{equation}{section}
\begin{document}\section{First}
\begin{align}a&=1\label{a}\\ b&=2\tag{X}\label{b}\\
 c&=3\notag\\ d&=4\label{d}\end{align}
\section{Second}\begin{equation}e=5\label{e}\end{equation}
\eqref{a}, \eqref{b}, \eqref{d}, \eqref{e}.\end{document}"""
        output = string_to_tree(source, latex_numbering=True).to_string()
        for expected in (r"a&=1\tag{1.1}", r"b&=2\tag{X}",
                         r"d&=4\tag{1.2}", r"e=5\tag{2.1}",
                         "[(1.1)](#a_0)", "[(X)](#b_0)",
                         "[(1.2)](#d_0)", "[(2.1)](#e_0)"):
            self.assertIn(expected, output)

    def test_display_with_row_spacing_does_not_swallow_following_content(self):
        document = string_to_tree(r"""\begin{document}
\[\begin{array}{r}x\\[1mm]y\end{array}\]
The next paragraph uses \(z^2\).
\end{document}""")
        output = document.to_string()
        self.assertIn(r"x\\[1mm]y", output)
        self.assertIn(":::\n\nThe next paragraph uses $z^2$.", output)

    def test_legacy_inline_diagram_does_not_turn_prose_into_math(self):
        source = r"""\begin{document}
The sequence $\xymatrix@1{A \ar[r] & B}$ is exact.
\[\xymatrix{A \ar[r] & B}\quad\xymatrix{B \ar[r] & C}.\]
\end{document}"""
        output = string_to_tree(source).to_string()
        self.assertEqual(output.count("```{tikz}"), 2)
        self.assertIn(r"\xymatrix@1{A \ar[r] & B}", output)
        self.assertIn(r"\quad\xymatrix{B \ar[r] & C}", output)
        self.assertNotIn("$```", output)

    def test_print_metadata_is_removed_and_nested_list_labels_are_preserved(self):
        document = string_to_tree(r"""
\newenvironment{axioms}[1][A]{\begin{enumerate}[label=(#1\arabic*)]}{\end{enumerate}}
\begin{document}
\addcontentsline{toc}{section}{Opening}\ihead{Print header}
\begin{axioms}
\item First item.
\begin{enumerate}
\def\labelenumii{\alph{enumii}.}
\setcounter{enumii}{1}
\item Nested item.
\end{enumerate}
\item Second item.
\end{axioms}
\end{document}""")
        output = document.to_string()
        self.assertNotIn("Print header", output)
        self.assertNotIn("addcontentsline", output)
        self.assertIn("(A1)\n: First item.", output)
        self.assertIn("   b.\n   : Nested item.", output)
        self.assertIn("(A2)\n: Second item.", output)

    def test_loader_selects_one_conditional_branch_and_resolves_nested_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "chapters").mkdir()
            (root / "main.tex").write_text(
                r"""\IfFileExists{chapters/first}{\input{chapters/first}}{\input{fallback}}
% \input{fallback}
\input{chapters/first}""", encoding="utf-8")
            (root / "chapters/first.tex").write_text(r"\input{second}", encoding="utf-8")
            (root / "chapters/second.tex").write_text("Nested text", encoding="utf-8")
            (root / "fallback.tex").write_text("Incorrect branch", encoding="utf-8")
            result = load_tex_file(str(root / "main.tex")).content
        self.assertEqual(result.count("Nested text"), 2)
        self.assertNotIn("Incorrect branch", result)

    def test_split_book_has_unique_paths_and_an_unnumbered_license_page(self):
        document = string_to_tree(r"""\begin{document}
\chapter{First}
\section{Repeated}First text.
\chapter{Second}
\section{Repeated}Second text.
\chapter*{License}License text.
\end{document}""", latex_numbering=True)
        with tempfile.TemporaryDirectory() as directory:
            split_document_to_files(document, directory, depth=2, include_bibliography=False,
                                    project_title="Example")
            root = Path(directory)
            self.assertIn("First text.", (root / "repeated.md").read_text(encoding="utf-8"))
            self.assertIn("Second text.", (root / "repeated_2.md").read_text(encoding="utf-8"))
            self.assertIn("# License", (root / "license.md").read_text(encoding="utf-8"))

    def test_legacy_bibliography_handles_multiple_inverted_authors(self):
        result = convert_bbl_to_bib(r"""
\begin{thebibliography}{}
\bibitem{key}
Steen, L.~A. \& Seebach, Jr., J.~A. (1995).
\newblock {\em Counterexamples in topology}.
\newblock Dover.
\end{thebibliography}
""")
        entry = parse_string(result, "bibtex").entries["key"]
        self.assertEqual([person.last_names[0] for person in entry.persons["author"]], ["Steen", "Seebach"])
        self.assertEqual(entry.fields["note"], "Dover.")

    def test_inline_bibliography_is_rendered_in_the_article(self):
        from pytexmd.sphinx_doc import make_html

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "paper.tex"
            (root / "unused.bib").write_text("@misc{unrelated, title={Unrelated work}}", encoding="utf-8")
            source.write_text(r"""\documentclass{article}
\begin{document}
See \cite{cited}.
\begin{thebibliography}{9}
\bibitem{cited} A. Author. \emph{The cited book}. Example Press.
\bibitem{other} B. Author. Another reference.
\end{thebibliography}
\end{document}""", encoding="utf-8")
            output = root / "site"
            process_file(str(source), str(output), single_page=True)
            html = make_html(str(output), raise_on_error=True)
            page = (html / "index.html").read_text(encoding="utf-8")
            self.assertIn("The cited book", page)
            self.assertIn("Another reference", page)
            self.assertIn('href="#id', page)
            self.assertNotIn("unresolved", page)
            self.assertNotIn("bibitem", page)
            self.assertNotIn("Unrelated work", page)

    def test_bibtex_metadata_takes_precedence_over_compiled_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "article.tex"
            source.write_text(r"""\begin{document}
See \cite{same,fallback}.
\bibliography{catalog}
\end{document}""", encoding="utf-8")
            (root / "catalog.bib").write_text(
                "@misc{same, title={Original Title}, author={Jane Author}, year={2026}}",
                encoding="utf-8",
            )
            (root / "article.bbl").write_text(r"""\begin{thebibliography}{9}
\bibitem{same} Old compiled text.
\bibitem{fallback} A reference supplied only by the compiled bibliography.
\end{thebibliography}""", encoding="utf-8")
            output = root / "site"
            process_file(str(source), str(output), single_page=True)
            bibliography = (output / "source" / "article.bbl.bib").read_text(encoding="utf-8")
            self.assertIn("fallback", bibliography)
            self.assertNotIn("Old compiled text", bibliography)
            self.assertIn("Original Title", (output / "source" / "catalog.bib").read_text(encoding="utf-8"))
