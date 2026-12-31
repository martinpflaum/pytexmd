"""Per-fragment search positions for the LaTeX content pass."""
from dataclasses import dataclass
import re

from . import splitting


# No command can contain another backslash. In particular a failed match
# at the first slash of a double slash must not consume the second one.
_COMMAND = re.compile(r"\\(?:begin\{[^{}\\]*\}|[A-Za-z]+)")
_ENVIRONMENT = re.compile(r"\\begin\{[^{}\\]*\}")


@dataclass(frozen=True, slots=True)
class DocumentSource:
    """Immutable text shared by all suffixes of one parser fragment."""

    text: str

    def view(self, start=0, end=None):
        end = len(self.text) if end is None else end
        if not 0 <= start <= end <= len(self.text):
            raise ValueError("Invalid source range")
        return SourceView(self, start, end)


@dataclass(frozen=True, slots=True)
class SourceView:
    """Half-open range. Search results use absolute source offsets."""

    source: DocumentSource
    start: int
    end: int

    def first_command(self, commands):
        """Find the first registered opener using the safe split boundary."""
        text = self.source.text
        for match in _COMMAND.finditer(text, self.start, self.end):
            token = match[0]
            if token not in commands:
                continue
            if token.endswith("}") or splitting.command_boundary(text, match.end(), self.end):
                return match.start(), commands[token]
        return self.end, -1


class SearchPlan:
    """Group literal commands while preserving original registration order.

    Only explicitly suffix-stable rules may cache positions. Rules with
    lookbehind, math exclusions or other context keep their original search.
    """

    def __init__(self, rules, literals, stable_types):
        self.rules = tuple(rules)
        self.commands = {}
        self.stable = []
        self.dynamic = []
        for rank, rule in enumerate(self.rules):
            token = literals.get(rule)
            if token and (re.fullmatch(r"\\[A-Za-z]+", token) and token != r"\begin"
                          or _ENVIRONMENT.fullmatch(token)):
                self.commands[token] = rank
            elif type(rule) in stable_types:
                self.stable.append((rank, rule))
            else:
                self.dynamic.append((rank, rule))

    def cursor(self, text):
        return Cursor(self, text)


class Cursor:
    """Cache only the next hit per rule, never all hits in a manuscript."""

    def __init__(self, plan, text):
        self.plan = plan
        self.reset(text)

    def reset(self, text):
        self.source = DocumentSource(text)
        self.start = 0
        self.command = (-1, -1)
        self.positions = [-1] * len(self.plan.stable)

    def next_rule(self, remaining):
        # Legacy splitters return strings. Some rewrite the tail, so length
        # alone cannot establish that the previous offsets are still valid.
        text = self.source.text
        start = len(text) - len(remaining)
        if start < self.start or (remaining is not text and not text.endswith(remaining)):
            self.reset(remaining)
            start = 0
            text = remaining
        self.start = start
        end = len(text)
        if self.command[0] < start:
            self.command = self.source.view(start).first_command(self.plan.commands)
        best, winner = self.command
        for i, (rank, rule) in enumerate(self.plan.stable):
            pos = self.positions[i]
            if pos < start:
                offset = rule.position(remaining)
                pos = self.positions[i] = end if offset == -1 else start + offset
            if pos < best or (pos == best and rank > winner and pos < end):
                best, winner = pos, rank
        for rank, rule in self.plan.dynamic:
            offset = rule.position(remaining)
            if offset != -1:
                pos = start + offset
                if pos < best or (pos == best and rank > winner):
                    best, winner = pos, rank
        return self.plan.rules[winner] if winner >= 0 else None
