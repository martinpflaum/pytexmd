import random
import unittest

from pytexmd.filter.splitting import begin_end_split, position_of, split_on_next


def original(string, begin_name, end_name, save_split=False):
    if not isinstance(string, str):
        raise ValueError("Input must be a string")
    if not isinstance(begin_name, str):
        raise ValueError("begin_name must be a string")
    if not isinstance(end_name, str):
        raise ValueError("end_name must be a string")
    pre, xanda = split_on_next(string, begin_name, save_split)
    begin_num = 1
    middle = ""
    while True:
        posbegin = position_of(xanda, begin_name, save_split)
        posend = position_of(xanda, end_name, save_split)
        if posbegin != -1 and posbegin < posend:
            ptmp, xtmp = split_on_next(xanda, begin_name, save_split)
            middle += ptmp + begin_name
            xanda = xtmp
            begin_num += 1
        else:
            ptmp, xtmp = split_on_next(xanda, end_name, save_split)
            begin_num -= 1
            if begin_num == 0:
                middle += ptmp
                return pre, middle, xtmp
            middle += ptmp + end_name
            xanda = xtmp


def outcome(function, args):
    try:
        return ("return", function(*args))
    except Exception as exc:
        return ("error", type(exc), str(exc))


class BeginEndDifferentialTests(unittest.TestCase):
    def test_explicit_edge_cases(self):
        cases = [
            ("aaaabaaa", "aa", "aaa", False),
            ("abababa", "ab", "ba", False),
            ("abcabc", "abc", "abc", False),
            ("[x[y]z", "[", "]", False),
            ("[x[y[z]", "[", "]", False),
            (r"\foo2\foo{\foobar\foo!\end", r"\foo", r"\end", True),
            ("\\foo\t\\foo\n\\end", r"\foo", r"\end", True),
            ("anything", "missing", "end", False),
            ("abc", "", "x", False),
            ("abc", "a", "", False),
            ("abc", "", "", True),
            (None, None, None, False),
            ("abc", None, None, False),
            ("abc", "a", None, False),
        ]
        for args in cases:
            with self.subTest(args=args):
                self.assertEqual(outcome(begin_end_split, args), outcome(original, args))

    def test_randomized(self):
        rng = random.Random(893710)
        tokens = ["a", "aa", "ab", "ba", "aba", "[", "]", r"\foo",
                  r"\foo*", r"\foobar", r"\end", "\\", "{", "$"]
        fragments = tokens + ["", "x", "2", " ", "\t", "\n", "!", "}"]
        for _ in range(20000):
            begin, end = rng.choices(tokens, k=2)
            source = "".join(rng.choices(fragments, k=rng.randrange(25)))
            args = (source, begin, end, rng.choice((True, False)))
            self.assertEqual(outcome(begin_end_split, args), outcome(original, args), args)


if __name__ == "__main__":
    unittest.main()
