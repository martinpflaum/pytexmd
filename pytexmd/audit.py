"""Conversion reports and local HTML integrity checks."""
from collections import defaultdict
from contextvars import ContextVar
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

active = ContextVar("conversion_audit", default=None)


class Audit:
    def __init__(self, tex, mode, source_encoding="utf-8"):
        self.tex = Path(tex).resolve()
        self.source_encoding = source_encoding
        self.numbering = {"mode": mode, "status": "off", "predicted": {}, "compared": {}, "differences": {}}
        self.problems = defaultdict(int)
        self.sources = []
        self.locations = {}

    def record(self, construct, message):
        self.problems[construct, message] += 1

    def compare(self, label, predicted, actual):
        self.numbering["predicted"][label] = predicted
        if actual is not None:
            self.numbering["compared"][label] = actual
            if predicted != actual:
                self.numbering["differences"][label] = {"converter": predicted, "latex": actual}

    def locate(self, construct, message):
        if construct in ("reference", "number"):
            token = "{" + message + "}"
            prefix = r"\\label\s*$" if construct == "number" else r"\\[A-Za-z]*ref\*?\s*$"
        else:
            token = construct
            prefix = ""
        if not token:
            return []
        if token not in self.locations:
            self.locations[token] = []
            for path in self.sources:
                try:
                    source = Path(path).read_text(encoding=self.source_encoding, errors="replace")
                except OSError:
                    continue
                if token not in source:
                    continue
                stack = []
                for i, line in enumerate(source.splitlines(), 1):
                    line = re.split(r"(?<!\\)%", line, 1)[0]
                    for match in re.finditer(r"\\(begin|end)\{([^}]+)\}|" + re.escape(token), line):
                        if match[0] == token:
                            self.locations[token].append((line[:match.start()], line[match.end():], {
                                "file": str(path), "line": i, "environment": stack[-1] if stack else None}))
                        elif match[1] == "begin":
                            stack.append(match[2])
                        elif stack:
                            stack.pop()
        citation = re.fullmatch(r"Bibliography entry unavailable: (.+)", message)
        results = []
        for before, after, loc in self.locations[token]:
            if citation:
                keys = re.match(r"\s*(?:\[[^]]*\]\s*)*\{([^{}]*)\}", after)
                if not keys or citation[1] not in [key.strip() or "(empty citation)" for key in keys[1].split(",")]:
                    continue
            if re.search(prefix, before):
                results.append(loc)
        return results

    def write(self, output):
        for label, diff in self.numbering["differences"].items():
            diff["locations"] = self.locate("number", label)
        issues = [{"construct": key, "message": msg, "count": n,
                   "locations": self.locate(key, msg)} for (key, msg), n in self.problems.items()]
        data = {"source": str(self.tex), "numbering": self.numbering, "issues": issues}
        path = Path(output) / "conversion-report.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2), encoding="utf8")
        return path


def record(construct, message):
    audit = active.get()
    if audit is not None:
        audit.record(construct, message)


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []
        self.images = []
        self.numbers = {}
        self.pending = None
        self.title = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids.add(values["id"])
            self.pending = values["id"]
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} or "admonition-title" in (values.get("class") or "").split():
            self.title = self.pending
            self.pending = None
        elif tag not in ("div", "span", "section"):
            self.pending = None
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])
        if tag == "img":
            self.images.append(values.get("src") or "")

    def handle_data(self, data):
        if self.title and data.strip():
            match = re.match(r"\s*(?:[A-Za-z]+\s+)?([A-Z0-9]+(?:\.\d+)*)\b", data)
            if match and any(c.isdigit() for c in match[1]):
                self.numbers[self.title] = match[1]
            self.title = None

def check_html(root, *, inventory=None):
    """Return local broken links, empty images and missing fragments."""
    root = Path(root).resolve()
    pages = {}
    for path in root.rglob("*.html"):
        page = Page()
        page.feed(path.read_text(encoding="utf8"))
        pages[path] = page
        if inventory is not None:
            relative = path.relative_to(root).as_posix()
            inventory["images"].extend(f"{relative}: {url}" for url in page.images)
            inventory["rendered"].update({f"{relative}#{key}": value for key, value in page.numbers.items()})
    failures = []
    for path, page in pages.items():
        for url in page.links + page.images:
            parsed = urlsplit(url)
            if parsed.scheme or parsed.netloc or parsed.path.startswith("/"):
                continue
            target = (path.parent / unquote(parsed.path)).resolve() if parsed.path else path
            if not target.is_relative_to(root):
                continue
            if target.is_dir():
                target /= "index.html"
            if not url or (url in page.images and not parsed.path) or not target.is_file() or not target.stat().st_size:
                failures.append(f"{path.relative_to(root)}: missing or empty target {url!r}")
            elif target in pages and parsed.fragment and unquote(parsed.fragment) not in pages[target].ids:
                failures.append(f"{path.relative_to(root)}: missing anchor {url!r}")
    return sorted(set(failures))


def snapshot(project):
    project = Path(project)
    root = project / "build" / "html"
    if not (root / "index.html").is_file():
        raise ValueError(f"No HTML build in {root}")
    report = json.loads((project / "conversion-report.json").read_text(encoding="utf8"))
    inventory = {"images": [], "rendered": {}}
    broken = check_html(root, inventory=inventory)
    return {"numbers": {**report["numbering"].get("predicted", {}), **report["numbering"]["compared"]},
            "status": report["numbering"]["status"],
            "differences": report["numbering"]["differences"], **inventory,
            "issues": {entry["construct"] + ": " + entry["message"]: entry["count"]
                       for entry in report["issues"]}, "broken": broken}


def regressions(current, previous):
    from collections import Counter
    problems = []
    if previous["status"] in ("compiled", "cached", "provided") and current["status"] in ("off", "unverified"):
        problems.append("Lost LaTeX verification")
    for field in ("numbers", "rendered"):
        for label, number in previous.get(field, {}).items():
            value = current.get(field, {}).get(label)
            if value != number:
                problems.append(f"{label}: {number} -> {value or 'missing'}")
    for item in (Counter(previous["images"]) - Counter(current["images"])).elements():
        problems.append("Lost image: " + item)
    for issue, count in (Counter(current["issues"]) - Counter(previous["issues"])).items():
        problems.append(f"{count} additional occurrences: {issue}")
    for key, value in current["differences"].items():
        if previous["differences"].get(key, {}).get("converter") != value["converter"]:
            problems.append(f"{key}: predicted {value['converter']}, LaTeX {value['latex']}")
    return problems + sorted(set(current["broken"]) - set(previous["broken"]))


def main():
    """Audit generated books or articles against an optional saved snapshot."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    previous = json.loads(args.baseline.read_text(encoding="utf8")) if args.baseline else {}
    results = {}
    failures = []
    for folder in args.projects:
        if folder.name in results:
            parser.error("Use a unique folder name for each project")
        result = results[folder.name] = snapshot(folder)
        print(folder.name, result["status"], len(result["numbers"]), "labels,",
              len(result["images"]), "images,", len(result["broken"]), "broken targets")
        if folder.name in previous:
            problems = regressions(result, previous[folder.name])
        else:
            problems = result["broken"] + list(result["differences"])
        failures.extend(f"{folder.name}: {problem}" for problem in problems)
    failures.extend(f"Missing project: {name}" for name in previous.keys() - results.keys())
    if args.save:
        args.save.write_text(json.dumps(results, indent=2, sort_keys=True), encoding="utf8")
    if failures:
        parser.exit(1, "\n".join(failures) + "\n")


if __name__ == "__main__":
    main()
