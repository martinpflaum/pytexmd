import base64
import tempfile
import unittest
from pathlib import Path

from app.PytexmdEditor.editor import SphinxProject, apply_visual_changes, parse_editable_blocks


class StructuredEditingTests(unittest.TestCase):
    def test_equation_block_span_includes_directive_fences_for_delete_and_duplicate(self):
        source = 'Before.\n\n```{math}\n:label: eq-example\n\nx^2\n```\n\nAfter.\n'
        block = self.block(source, "equation")
        start, end = block.metadata["block_span"]
        lines = source.split("\n")
        self.assertEqual(lines[start], "```{math}")
        self.assertEqual(lines[end - 1], "```")
        del lines[start:end]
        remaining = "\n".join(lines)
        self.assertNotIn("equation", [item.kind for item in parse_editable_blocks(remaining)])
        self.assertIn("Before.", remaining)
        self.assertIn("After.", remaining)

    def block(self, text, kind):
        return next(block for block in parse_editable_blocks(text) if block.kind == kind)

    def test_code_fences_do_not_parse_their_contents_as_directives(self):
        source = '````python\n```{math}\nx = 1\n```\n````\n\n# Real heading\n'
        blocks = parse_editable_blocks(source)
        self.assertEqual([block.kind for block in blocks], ["code", "page", "heading"])
        code = self.block(source, "code")
        self.assertIn("```{math}", code.metadata["content"])
        output = apply_visual_changes(source, [{"kind":"code", "index":0, "fields":{"language":"javascript", "content":"`````\nconst x = 1;"}}])
        self.assertIn("``````javascript", output)
        self.assertIn("# Real heading", output)

    def test_directive_code_preserves_options_and_fence_nesting(self):
        source = '::::{code-block} python\n:linenos:\n:caption: Example\n\n:::{math}\nx\n:::\n::::\n'
        output = apply_visual_changes(source, [{"kind":"code", "index":0, "fields":{"language":"text", "content":":::::\nexample"}}])
        self.assertIn("::::::{code-block} text", output)
        self.assertIn(":linenos:", output)
        self.assertNotIn("equation", [block.kind for block in parse_editable_blocks(source)])

    def test_image_and_figure_fields_preserve_targets_and_unknown_options(self):
        source = ':::{figure} old.png\n:name: fig-example\n:class: custom\n:width: 40%\n\nOriginal **caption**.\n:::\n'
        output = apply_visual_changes(source, [{"kind":"figure", "index":0, "fields":{"path":"new.png", "alt":"A diagram", "width":"80%", "caption":"Updated *caption*."}}])
        self.assertIn("{figure} new.png", output)
        self.assertIn(":name: fig-example", output)
        self.assertIn(":class: custom", output)
        self.assertIn(":width: 80%", output)
        self.assertIn("Updated *caption*.", output)
        with self.assertRaisesRegex(ValueError, "Invalid image width"):
            apply_visual_changes(source, [{"kind":"figure", "index":0, "fields":{"width":"unsafe\n:new: option"}}])

    def test_table_cells_rows_and_headers(self):
        source = ':::{list-table} Values\n:header-rows: 1\n:widths: 30 70\n\n* - Name\n  - Value\n* - First\n  - $x$\n:::\n'
        table = self.block(source, "table")
        self.assertTrue(table.metadata["structured"])
        self.assertEqual(table.metadata["rows"][1], ["First", "$x$"])
        output = apply_visual_changes(source, [{"kind":"table", "index":0, "fields":{"rows":[["Name", "Value"], ["Second", "**2**"], ["Third", "3"]], "caption":"New values", "header_rows":1}}])
        self.assertIn(":widths: 30 70", output)
        self.assertIn("* - Third\n  - 3", output)
        with self.assertRaisesRegex(ValueError, "same number"):
            apply_visual_changes(source, [{"kind":"table", "index":0, "fields":{"rows":[["One"],["Two", "Three"]]}}])

    def test_merged_tables_are_raw_editable(self):
        source = '<table>\n<tr><td colspan="2">Merged</td></tr>\n</table>\n'
        self.assertFalse(self.block(source, "table").metadata["structured"])
        output = apply_visual_changes(source, [{"kind":"table", "index":0, "value":source.replace("Merged", "Changed")}])
        self.assertIn('colspan="2">Changed', output)

    def test_footnote_content_preserves_identifier_and_paragraphs(self):
        source = 'Reference[^a].\n\n[^a]: A **note**.\n\n    Second paragraph.\n\nAfter.\n'
        self.assertIn("Second paragraph", self.block(source, "footnote").metadata["content"])
        output = apply_visual_changes(source, [{"kind":"footnote", "index":0, "fields":{"content":"New note.\n\nAnother paragraph."}}])
        self.assertIn("Reference[^a].", output)
        self.assertIn("[^a]: New note.\n\n    Another paragraph.", output)
        self.assertIn("After.", output)

    def test_draft_composition_preserves_prior_child_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source").mkdir()
            (root / "source/conf.py").write_text("")
            path = root / "source/index.md"
            original = ':::{admonition} Before\n\nOriginal body.\n:::\n'
            path.write_text(original)
            project = SphinxProject(root)
            first = project.preview_source("index.md", original, [{"kind":"paragraph", "index":0, "value":"Edited body."}])
            second = project.preview_source("index.md", first["markdown"], [{"kind":"admonition", "index":0, "admonition_title":"After", "admonition_color":"tip"}])
            self.assertIn("Edited body.", second["markdown"])
            self.assertIn("{admonition} After", second["markdown"])
            self.assertEqual(path.read_text(), original)

    def test_external_changes_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source").mkdir()
            (root / "source/conf.py").write_text("")
            file = root / "source/index.md"
            file.write_text("# Original\n")
            project = SphinxProject(root)
            revision = project.read_page("index.md")["revision"]
            file.write_text("# External change\n")
            with self.assertRaisesRegex(ValueError, "changed outside"):
                project.save_visual_batch([{"path":"index.md", "base_revision":revision, "changes":[{"kind":"page", "index":0, "value":"# Editor change"}]}])
            self.assertEqual(file.read_text(), "# External change\n")

    def test_imported_images_remain_inside_the_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "source").mkdir()
            (root / "source/conf.py").write_text("")
            project = SphinxProject(root)
            result = project.import_image("../../outside.png", base64.b64encode(b"image bytes").decode())
            self.assertTrue(result["path"].startswith("/_editor_assets/"))
            self.assertEqual((project.source / result["path"].lstrip("/")).read_bytes(), b"image bytes")
            with self.assertRaises(ValueError):
                project.import_image("program.exe", base64.b64encode(b"bad").decode())


if __name__ == "__main__":
    unittest.main()
