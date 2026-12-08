import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from pytexmd.oklch import (
    create_dark_variant,
    darken_png,
    darken_svg,
    invert_luminance,
    invert_rgb,
    srgb_to_oklch,
)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def chunk(kind, payload):
    checksum = zlib.crc32(kind)
    checksum = zlib.crc32(payload, checksum) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)


def make_png(width, height, color_type, rows, *, bit_depth=8, interlace=0, extra=()):
    header = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, interlace)
    scanlines = b"".join(bytes([filter_type]) + row for filter_type, row in rows)
    return b"".join(
        [
            PNG_SIGNATURE,
            chunk(b"IHDR", header),
            *extra,
            chunk(b"IDAT", zlib.compress(scanlines)),
            chunk(b"IEND", b""),
        ]
    )


def png_parts(data):
    self_end = len(data)
    offset = len(PNG_SIGNATURE)
    parts = []
    while offset < self_end:
        length = struct.unpack_from(">I", data, offset)[0]
        kind = data[offset + 4 : offset + 8]
        payload = data[offset + 8 : offset + 8 + length]
        parts.append((kind, payload))
        offset += length + 12
    return parts


def decoded_rows(data):
    parts = png_parts(data)
    width, height, bit_depth, color_type, _, _, _ = struct.unpack(
        ">IIBBBBB", next(payload for kind, payload in parts if kind == b"IHDR")
    )
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    row_bytes = (width * channels * bit_depth + 7) // 8
    decoded = zlib.decompress(b"".join(payload for kind, payload in parts if kind == b"IDAT"))
    return [
        (decoded[offset], decoded[offset + 1 : offset + 1 + row_bytes])
        for offset in range(0, len(decoded), row_bytes + 1)
    ]


class OKLCHTests(unittest.TestCase):
    def test_black_white_and_alpha(self):
        black_l, black_c, _ = srgb_to_oklch(0.0, 0.0, 0.0)
        white_l, white_c, _ = srgb_to_oklch(1.0, 1.0, 1.0)
        self.assertAlmostEqual(black_l, 0.0)
        self.assertAlmostEqual(black_c, 0.0)
        self.assertAlmostEqual(white_l, 1.0)
        self.assertAlmostEqual(white_c, 0.0)
        self.assertEqual(invert_rgb(0, 0, 0), (255, 255, 255))
        self.assertEqual(invert_rgb(255, 255, 255), (0, 0, 0))
        self.assertIn('fill="#ffffff80"', darken_svg('<rect fill="#00000080">'))
        self.assertIn('fill="#00000000"', darken_svg('<rect fill="#fff0">'))

    def test_lightness_hue_and_chroma_use_oklch(self):
        original = (0.2, 0.4, 0.6)
        lightness, chroma, hue = srgb_to_oklch(*original)
        converted = invert_luminance(*original, chroma=1.0)
        new_lightness, new_chroma, new_hue = srgb_to_oklch(*converted)
        self.assertAlmostEqual(new_lightness, 1.0 - lightness, places=5)
        self.assertAlmostEqual(new_chroma, chroma, places=5)
        self.assertAlmostEqual(new_hue, hue, places=5)
        more_colorful = invert_luminance(*original, chroma=1.35)
        self.assertNotEqual(converted, more_colorful)

    def test_rgba_png_roundtrip_preserves_dimensions_filters_and_alpha(self):
        # Black/transparent, white/half-transparent, and an unfiltered row.
        original = make_png(
            3,
            1,
            6,
            [(0, bytes([0, 0, 0, 0, 255, 255, 255, 128, 255, 0, 0, 255]))],
        )
        converted = darken_png(original)
        width, height, depth, color_type, _, _, interlace = struct.unpack(
            ">IIBBBBB", next(payload for kind, payload in png_parts(converted) if kind == b"IHDR")
        )
        self.assertEqual((width, height, depth, color_type, interlace), (3, 1, 8, 6, 0))
        rows = decoded_rows(converted)
        self.assertEqual(rows[0][0], 0)
        self.assertEqual(rows[0][1][:8], bytes([255, 255, 255, 0, 0, 0, 0, 128]))
        self.assertEqual(rows[0][1][3], 0)
        self.assertEqual(rows[0][1][7], 128)
        self.assertEqual(rows[0][1][11], 255)
        self.assertNotEqual(converted, original)

    def test_sixteen_bit_rgb_and_sub_filter(self):
        sixteen_bit = make_png(
            2,
            1,
            2,
            [(0, bytes([0, 0, 0, 0, 0, 0, 255, 255, 255, 255, 255, 255]))],
            bit_depth=16,
        )
        converted = decoded_rows(darken_png(sixteen_bit))[0][1]
        self.assertEqual(converted, bytes([255, 255, 255, 255, 255, 255, 0, 0, 0, 0, 0, 0]))

        first = (10, 20, 30)
        second = (40, 60, 80)
        filtered = bytes([*first, *[(second[index] - first[index]) % 256 for index in range(3)]])
        sub = make_png(2, 1, 2, [(1, filtered)])
        filter_type, converted_filtered = decoded_rows(darken_png(sub))[0]
        self.assertEqual(filter_type, 1)
        reconstructed = bytearray()
        for index, value in enumerate(converted_filtered):
            left = reconstructed[index - 3] if index >= 3 else 0
            reconstructed.append((value + left) & 0xFF)
        expected = bytes([*invert_rgb(*first), *invert_rgb(*second)])
        self.assertEqual(bytes(reconstructed), expected)

    def test_grayscale_and_palette_alpha(self):
        grayscale = make_png(2, 1, 0, [(0, bytes([0, 255]))])
        self.assertEqual(decoded_rows(darken_png(grayscale))[0][1], bytes([255, 0]))
        packed = make_png(2, 1, 0, [(0, bytes([0b01000000]))], bit_depth=1)
        self.assertEqual(decoded_rows(darken_png(packed))[0][1], bytes([0b10000000]))

        palette = chunk(b"PLTE", bytes([0, 0, 0, 255, 255, 255]))
        alpha = chunk(b"tRNS", bytes([0, 128]))
        indexed = make_png(2, 1, 3, [(0, bytes([0, 1]))], extra=(palette, alpha))
        converted = darken_png(indexed)
        parts = png_parts(converted)
        self.assertEqual(next(payload for kind, payload in parts if kind == b"PLTE"), bytes([255, 255, 255, 0, 0, 0]))
        self.assertEqual(next(payload for kind, payload in parts if kind == b"tRNS"), bytes([0, 128]))
        self.assertEqual(decoded_rows(converted)[0][1], bytes([0, 1]))

    def test_unsupported_png_does_not_replace_destination(self):
        unsupported = make_png(1, 1, 6, [(0, bytes([0, 0, 0, 255]))], interlace=1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "diagram.png"
            destination = root / "diagram.dark.png"
            source.write_bytes(unsupported)
            destination.write_bytes(b"existing destination")
            self.assertFalse(create_dark_variant(source, destination))
            self.assertEqual(source.read_bytes(), unsupported)
            self.assertEqual(destination.read_bytes(), b"existing destination")

    def test_svg_hex_rgb_named_styles_and_url_references(self):
        source = """<svg xmlns="http://www.w3.org/2000/svg">
<rect fill="#000" stroke="rgb(255 255 255 / 40%)" style="fill: #fff8; stroke: black"/>
<circle fill="white" stroke="red"/><path fill="url(#bed)"/>
<style>.a { stop-color: #00000080; fill: navy; } .b { fill: url(#bed); }</style>
</svg>"""
        converted = darken_svg(source)
        self.assertIn('fill="#ffffff"', converted)
        self.assertIn('stroke="rgba(0, 0, 0, 40%)"', converted)
        self.assertIn("fill: #00000088", converted)
        self.assertIn("stroke: #ffffff", converted)
        self.assertIn('fill="#000000"', converted)
        expected_red = "#" + "".join(f"{channel:02x}" for channel in invert_rgb(255, 0, 0))
        self.assertIn(f'stroke="{expected_red}"', converted)
        self.assertIn("stop-color: #ffffff80", converted)
        expected_navy = "#" + "".join(f"{channel:02x}" for channel in invert_rgb(0, 0, 128))
        self.assertIn(f"fill: {expected_navy}", converted)
        self.assertEqual(converted.count("url(#bed)"), 2)


if __name__ == "__main__":
    unittest.main()
