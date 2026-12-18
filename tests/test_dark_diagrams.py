import re
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from pytexmd.hub import generate_hub

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def chunk(kind, payload):
    checksum = zlib.crc32(kind)
    checksum = zlib.crc32(payload, checksum) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)


def rgba_png():
    header = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    return b"".join(
        [
            PNG_SIGNATURE,
            chunk(b"IHDR", header),
            chunk(b"IDAT", zlib.compress(bytes([0, 0, 0, 0, 200]))),
            chunk(b"IEND", b""),
        ]
    )


PAGE = """<!doctype html>
<html><head><title>Book</title></head><body data-theme="auto">
<div class="content">
<img id="png" alt="Figure made with TikZ" src="_images/diagram.png" srcset="_images/diagram.png 1x, _images/diagram@2x.png 2x">
<img id="svg" alt="A drawing" src="_images/tikz-vector.svg">
<img id="alt-only" alt="Figure made with TikZ" src="_images/alt-diagram.png">
<img id="ordinary" alt="Ordinary image" src="_images/plain.png">
<img id="broken" alt="Figure made with TikZ" src="_images/tikz-broken.png">
</div></body></html>
"""


def make_project(parent):
    root = parent / "Book"
    html = root / "build" / "html"
    images = html / "_images"
    images.mkdir(parents=True)
    (html / "_static").mkdir()
    (html / "index.html").write_text(PAGE, encoding="utf-8")
    for name in ("diagram.png", "diagram@2x.png", "alt-diagram.png", "plain.png"):
        (images / name).write_bytes(rgba_png())
    (images / "tikz-vector.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><path fill="black" stroke="#ffffff"/></svg>',
        encoding="utf-8",
    )
    (images / "tikz-broken.png").write_bytes(b"not a PNG")
    return root


def image_tag(page, identifier):
    match = re.search(rf'<img id="{re.escape(identifier)}"[^>]*>', page)
    if match is None:
        raise AssertionError(f"missing image {identifier}")
    return match.group(0)


class DarkDiagramHubTests(unittest.TestCase):
    def test_enabled_generates_only_tikz_variants_and_annotates_fallbacks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = make_project(root)
            original = (project / "build" / "html" / "_images" / "diagram.png").read_bytes()
            output = root / "website"
            generate_hub(
                [project],
                output,
                config={"dark_diagrams": {"enabled": True, "chroma": 1.35, "default_mode": "dark"}},
            )
            book = output / "books" / "book"
            images = book / "_images"
            for name in (
                "diagram.dark.png",
                "diagram@2x.dark.png",
                "alt-diagram.dark.png",
                "tikz-vector.dark.svg",
            ):
                self.assertTrue((images / name).is_file(), name)
            self.assertFalse((images / "plain.dark.png").exists())
            self.assertFalse((images / "tikz-broken.dark.png").exists())
            self.assertEqual((images / "diagram.png").read_bytes(), original)
            self.assertEqual(
                (project / "build" / "html" / "_images" / "diagram.png").read_bytes(), original
            )

            page = (book / "index.html").read_text(encoding="utf-8")
            png = image_tag(page, "png")
            self.assertIn('data-light-src="_images/diagram.png"', png)
            self.assertIn('data-dark-src="_images/diagram.dark.png"', png)
            self.assertIn("data-light-srcset=", png)
            self.assertIn(
                'data-dark-srcset="_images/diagram.dark.png 1x, _images/diagram@2x.dark.png 2x"',
                png,
            )
            self.assertIn('data-dark-src="_images/tikz-vector.dark.svg"', image_tag(page, "svg"))
            self.assertIn('data-dark-src="_images/alt-diagram.dark.png"', image_tag(page, "alt-only"))
            ordinary = image_tag(page, "ordinary")
            self.assertNotIn("data-light-src", ordinary)
            self.assertNotIn("data-dark-src", ordinary)
            broken = image_tag(page, "broken")
            self.assertIn('src="_images/tikz-broken.png"', broken)
            self.assertNotIn("data-dark-src", broken)
            self.assertIn(
                '<nav class="pytexmd-hub-nav" aria-label="Library navigation" data-dark-diagrams="dark">',
                page,
            )
            self.assertNotIn("data-dark-diagrams-toggle", page)
            self.assertNotIn("Dark diagrams:", page)
            self.assertNotIn("data-nav-hidden", page)

            dark_svg = (images / "tikz-vector.dark.svg").read_text(encoding="utf-8")
            self.assertIn('fill="#ffffff"', dark_svg)
            self.assertIn('stroke="#000000"', dark_svg)
            self.assertIn('fill="black"', (images / "tikz-vector.svg").read_text(encoding="utf-8"))

    def test_default_disabled_generates_no_variants_or_automatic_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = make_project(root)
            output = root / "website"
            generate_hub([project], output)
            page = (output / "books" / "book" / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("data-dark-diagrams=", page)
            self.assertNotIn("data-dark-diagrams-toggle", page)
            self.assertNotIn("Dark diagrams:", page)
            self.assertNotIn("data-dark-src", page)
            self.assertNotIn("data-light-src", page)
            self.assertFalse(list((output / "books").rglob("*.dark.png")))
            self.assertFalse(list((output / "books").rglob("*.dark.svg")))

    def test_light_default_keeps_originals_without_control(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = make_project(root)
            output = root / "website"
            generate_hub(
                [project],
                output,
                config={"dark_diagrams": {"enabled": True, "default_mode": "light"}},
            )
            page = (output / "books" / "book" / "index.html").read_text(encoding="utf-8")
            self.assertIn('data-dark-diagrams="light"', page)
            self.assertNotIn("data-dark-diagrams-toggle", page)
            self.assertNotIn("Dark diagrams:", page)
            self.assertNotIn("aria-pressed", page)
            self.assertIn('data-dark-src="_images/diagram.dark.png"', image_tag(page, "png"))

    def test_static_runtime_synchronizes_theme_sources_and_css_backing(self):
        templates = Path(__file__).parents[1] / "pytexmd" / "templates"
        script = (templates / "hub-book.js").read_text(encoding="utf-8")
        self.assertNotIn('localStorage.getItem("dark-diagrams")', script)
        self.assertNotIn('localStorage.setItem("dark-diagrams"', script)
        self.assertIn("navigation.dataset.darkDiagrams", script)
        self.assertIn('var useDark = diagramMode === "dark" && effectiveTheme() === "dark";', script)
        self.assertIn('if (theme === "light") return "light";', script)
        self.assertIn('image.setAttribute("srcset", darkSrcset)', script)
        self.assertIn('image.setAttribute("srcset", lightSrcset)', script)
        self.assertIn('attributeFilter: ["data-theme"]', script)
        self.assertIn('colorScheme.addEventListener("change", updateDiagrams)', script)
        self.assertIn('image.removeAttribute("data-dark-diagram-active")', script)
        self.assertNotIn("diagramButton", script)

        css = (templates / "hub-book.css").read_text(encoding="utf-8")
        self.assertEqual(css.count(":not([data-dark-diagram-active])"), 6)
        self.assertEqual(css.count("background: #f4f7fa;"), 2)
        self.assertNotIn(".pytexmd-hub-dark-diagrams-toggle", css)

    def test_static_navigation_auto_hides_with_accessible_fallbacks(self):
        templates = Path(__file__).parents[1] / "pytexmd" / "templates"
        script = (templates / "pytexmd-navigation.js").read_text(encoding="utf-8")
        self.assertIn("var topThreshold = 80;", script)
        self.assertIn("if (delta !== 0)", script)
        self.assertIn("setNavigationHidden(delta > 0);", script)
        self.assertIn("currentY <= topThreshold", script)
        self.assertIn("var focused = document.activeElement;", script)
        self.assertIn('navigation.contains(focused) && focused.matches(":focus-visible")', script)
        self.assertIn('navigation.addEventListener("focusin", showNavigation);', script)
        self.assertIn('window.addEventListener("scroll", onScroll, { passive: true });', script)
        self.assertIn("window.requestAnimationFrame(updateNavigation);", script)
        self.assertIn("showNavigation();", script)

        css = (templates / "hub-book.css").read_text(encoding="utf-8")
        reading_css = (templates / "pytexmd-reading.css").read_text(encoding="utf-8")
        self.assertIn("height: auto;", reading_css)
        self.assertIn("min-height: 100%;", reading_css)
        self.assertIn("transform: translateY(0);", css)
        self.assertIn("transition: transform 180ms ease;", css)
        self.assertIn('.pytexmd-hub-nav[data-nav-hidden="true"]', css)
        self.assertIn("transform: translateY(calc(-100% - 1px));", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn(".pytexmd-hub-nav { transition: none; }", css)


if __name__ == "__main__":
    unittest.main()
