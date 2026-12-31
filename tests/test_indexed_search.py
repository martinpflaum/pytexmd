import unittest
from unittest.mock import patch

from pytexmd.filter import core, equations, file_maker, splitting, text
from pytexmd.filter.search import DocumentSource, SearchPlan


class IndexedSearchTests(unittest.TestCase):
    def test_view_matches_safe_splits_at_every_boundary(self):
        for delimiter in ("", " ", "\n", "\t", "{", "1", "@", "_", "*", "ü", "x", "\\"):
            with self.subTest(delimiter=delimiter):
                fragment = r"\emphasis \\emph" + delimiter
                source = DocumentSource("pre" + fragment + "tail")
                view = source.view(3, 3 + len(fragment))
                offset = splitting.position_of(fragment, r"\emph")
                expected = (view.end, -1) if offset < 0 else (3 + offset, 0)
                self.assertEqual(view.first_command({r"\emph": 0}), expected)

    def test_cached_matches_and_misses_expire_on_rewrite(self):
        rule = core.JunkSearcher(r"\ref")
        missing = core.JunkSearcher(r"\cite")
        plan = SearchPlan([rule, missing, text.Emph], {text.Emph: r"\emph"}, (core.JunkSearcher,))
        source = r"\emph{a} \ref{b}"
        cursor = plan.cursor(source)
        with patch.object(rule, "position", wraps=rule.position) as search:
            self.assertIs(cursor.next_rule(source), text.Emph)
            self.assertIs(cursor.next_rule(r" \ref{b}"), rule)
            self.assertEqual(search.call_count, 1)
            self.assertIs(cursor.next_rule(r"\cite{b}"), missing)
            self.assertIsNone(cursor.next_rule("{b}"))

    def test_last_registered_rule_wins_across_groups(self):
        indexed = core.JunkSearcher(r"\emph")
        cached = core.GuardianSearcher(r"\emph")
        dynamic = core.JunkSearcher(r"\emph")
        for rules in ([cached, dynamic, indexed], [indexed, dynamic, cached], [cached, indexed, dynamic]):
            plan = SearchPlan(rules, {indexed: r"\emph"}, (core.GuardianSearcher,))
            source = r"\emph{word}"
            self.assertIs(plan.cursor(source).next_rule(source), rules[-1])

    def test_every_suffix_agrees_with_legacy_search(self):
        para = text.ParaSearcher([])
        rules = [para, text.Emph, text.Textbf, text.EqRef, text.Proof,
                 *equations.get_all_filters(latex_numbering=True)]
        source = (r"\paragraph{Title} \\emph{a} \eqrefX \eqref{b} "
                  r"\begin{align*}x&=1\end{align*} \[a\] $$b$$ \textbf{c}")
        cursor = file_maker._content_plan(rules, para).cursor(source)
        for i in range(len(source) + 1):
            rest = source[i:]
            matches = core.find_nearest_classes(rest, rules)
            self.assertIs(cursor.next_rule(rest), matches[0] if matches else None, rest)

    def test_nested_and_context_sensitive_splits(self):
        source = r"""\begin{document}
\newcommand{\unused}{x}
\begin{proof}Outer \begin{proof}Inner \emph{word}\end{proof}
\footnote{A \textbf{nested {argument}}.}
\begin{equation}x=\text{if } y\label{key}\end{equation}
See \eqref{key} and $\ref{key}$.
\end{proof}
\end{document}"""
        for numbered in (False, True):
            actual = file_maker.string_to_tree(source, latex_numbering=numbered).to_string()
            with patch.object(file_maker, "_content_plan", lambda rules, para: rules):
                expected = file_maker.string_to_tree(source, latex_numbering=numbered).to_string()
            self.assertEqual(actual, expected)
