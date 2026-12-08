"""Dependency-free OKLCH dark variants for PNG and SVG diagrams.

Colors are interpreted as sRGB.  The transform inverts OKLab lightness, keeps
OKLCH hue, scales chroma, and leaves alpha untouched.  Values outside the sRGB
gamut are clipped when converted back to 8-bit (or integer) sRGB.
"""

from __future__ import annotations

import math
import os
import re
import struct
import tempfile
import zlib
from pathlib import Path

DEFAULT_CHROMA = 1.35
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _validate_chroma(chroma: float) -> float:
    value = float(chroma)
    if not math.isfinite(value) or value < 0:
        raise ValueError("chroma must be a finite, non-negative number")
    return value


def _srgb_to_linear(value: float) -> float:
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(value: float) -> float:
    converted = 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055
    return min(1.0, max(0.0, converted))


def srgb_to_oklab(red: float, green: float, blue: float) -> tuple[float, float, float]:
    """Convert three sRGB channels in the 0..1 range to OKLab."""
    red_linear = _srgb_to_linear(red)
    green_linear = _srgb_to_linear(green)
    blue_linear = _srgb_to_linear(blue)

    l = 0.4122214708 * red_linear + 0.5363325363 * green_linear + 0.0514459929 * blue_linear
    m = 0.2119034982 * red_linear + 0.6806995451 * green_linear + 0.1073969566 * blue_linear
    s = 0.0883024619 * red_linear + 0.2817188376 * green_linear + 0.6299787005 * blue_linear
    l_root = math.cbrt(l)
    m_root = math.cbrt(m)
    s_root = math.cbrt(s)
    return (
        0.2104542553 * l_root + 0.7936177850 * m_root - 0.0040720468 * s_root,
        1.9779984951 * l_root - 2.4285922050 * m_root + 0.4505937099 * s_root,
        0.0259040371 * l_root + 0.7827717662 * m_root - 0.8086757660 * s_root,
    )


def oklab_to_srgb(lightness: float, a: float, b: float) -> tuple[float, float, float]:
    """Convert OKLab to clipped sRGB channels in the 0..1 range."""
    l_root = lightness + 0.3963377774 * a + 0.2158037573 * b
    m_root = lightness - 0.1055613458 * a - 0.0638541728 * b
    s_root = lightness - 0.0894841775 * a - 1.2914855480 * b
    l = l_root**3
    m = m_root**3
    s = s_root**3

    red_linear = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    green_linear = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    blue_linear = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return (
        _linear_to_srgb(red_linear),
        _linear_to_srgb(green_linear),
        _linear_to_srgb(blue_linear),
    )


def srgb_to_oklch(red: float, green: float, blue: float) -> tuple[float, float, float]:
    """Convert sRGB channels in the 0..1 range to OKLCH (hue in radians)."""
    lightness, a, b = srgb_to_oklab(red, green, blue)
    return lightness, math.hypot(a, b), math.atan2(b, a)


def oklch_to_srgb(lightness: float, chroma: float, hue: float) -> tuple[float, float, float]:
    """Convert OKLCH (hue in radians) to clipped sRGB channels in 0..1."""
    return oklab_to_srgb(lightness, chroma * math.cos(hue), chroma * math.sin(hue))


def invert_luminance(
    red: float,
    green: float,
    blue: float,
    *,
    chroma: float = DEFAULT_CHROMA,
) -> tuple[float, float, float]:
    """Invert OKLab lightness while preserving hue and scaling chroma."""
    multiplier = _validate_chroma(chroma)
    lightness, a, b = srgb_to_oklab(red, green, blue)
    if math.hypot(a, b) < 1e-12:
        a = b = 0.0
    else:
        a *= multiplier
        b *= multiplier
    return oklab_to_srgb(1.0 - lightness, a, b)


def _invert_rgb_values(red: int, green: int, blue: int, chroma: float) -> tuple[int, int, int]:
    converted = invert_luminance(red / 255.0, green / 255.0, blue / 255.0, chroma=chroma)
    return tuple(int(round(channel * 255.0)) for channel in converted)  # type: ignore[return-value]


def invert_rgb(red: int, green: int, blue: int, *, chroma: float = DEFAULT_CHROMA) -> tuple[int, int, int]:
    """Invert an 8-bit sRGB color, returning integer channels in 0..255."""
    return _invert_rgb_values(red, green, blue, _validate_chroma(chroma))


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    checksum = zlib.crc32(chunk_type)
    checksum = zlib.crc32(data, checksum) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", checksum)


def _parse_png(data: bytes) -> tuple[tuple[int, int, int, int], list[tuple[bytes, bytes]]]:
    if not data.startswith(_PNG_SIGNATURE):
        raise ValueError("not a PNG image")
    chunks: list[tuple[bytes, bytes]] = []
    offset = len(_PNG_SIGNATURE)
    while offset < len(data):
        if offset + 12 > len(data):
            raise ValueError("truncated PNG chunk")
        length = struct.unpack_from(">I", data, offset)[0]
        chunk_type = data[offset + 4 : offset + 8]
        end = offset + 12 + length
        if len(chunk_type) != 4 or end > len(data):
            raise ValueError("truncated PNG chunk data")
        payload = data[offset + 8 : offset + 8 + length]
        expected_crc = struct.unpack_from(">I", data, offset + 8 + length)[0]
        actual_crc = zlib.crc32(chunk_type)
        actual_crc = zlib.crc32(payload, actual_crc) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise ValueError("PNG checksum mismatch")
        chunks.append((chunk_type, payload))
        offset = end
        if chunk_type == b"IEND":
            if payload or offset != len(data):
                raise ValueError("invalid data after PNG IEND")
            break
    if not chunks or chunks[-1][0] != b"IEND" or chunks[0][0] != b"IHDR":
        raise ValueError("incomplete PNG image")
    if len(chunks[0][1]) != 13:
        raise ValueError("invalid PNG header")
    width, height, bit_depth, color_type, compression, filtering, interlace = struct.unpack(
        ">IIBBBBB", chunks[0][1]
    )
    if not width or not height or compression != 0 or filtering != 0 or interlace != 0:
        raise ValueError("unsupported PNG dimensions, compression, or interlacing")
    allowed_depths = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}
    if color_type not in allowed_depths or bit_depth not in allowed_depths[color_type]:
        raise ValueError("unsupported PNG color type or bit depth")
    if any(chunk[0] in {b"acTL", b"fcTL", b"fdAT"} for chunk in chunks):
        raise ValueError("animated PNG is unsupported")
    known_critical = {b"IHDR", b"PLTE", b"IDAT", b"IEND"}
    if any(chunk_type[0] & 0x20 == 0 and chunk_type not in known_critical for chunk_type, _ in chunks):
        raise ValueError("unknown critical PNG chunk")
    if not any(chunk_type == b"IDAT" for chunk_type, _ in chunks):
        raise ValueError("PNG has no image data")
    return (width, height, bit_depth, color_type), chunks


def _paeth(a: int, b: int, c: int) -> int:
    prediction = a + b - c
    distance_a = abs(prediction - a)
    distance_b = abs(prediction - b)
    distance_c = abs(prediction - c)
    if distance_a <= distance_b and distance_a <= distance_c:
        return a
    return b if distance_b <= distance_c else c


def _decode_scanlines(
    compressed: bytes,
    width: int,
    height: int,
    bit_depth: int,
    channels: int,
) -> tuple[int, list[tuple[int, bytearray]]]:
    row_bytes = (width * channels * bit_depth + 7) // 8
    expected_size = height * (row_bytes + 1)
    decompressor = zlib.decompressobj()
    decoded = decompressor.decompress(compressed, expected_size + 1)
    if (
        len(decoded) != expected_size
        or decompressor.unconsumed_tail
        or decompressor.unused_data
        or not decompressor.eof
    ):
        raise ValueError("invalid or unsupported PNG image data")
    bytes_per_pixel = max(1, (channels * bit_depth + 7) // 8)
    rows: list[tuple[int, bytearray]] = []
    previous = bytes(row_bytes)
    offset = 0
    for _ in range(height):
        filter_type = decoded[offset]
        filtered = decoded[offset + 1 : offset + 1 + row_bytes]
        offset += row_bytes + 1
        if filter_type > 4:
            raise ValueError("unknown PNG row filter")
        row = bytearray(row_bytes)
        for index, value in enumerate(filtered):
            left = row[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
            above = previous[index]
            upper_left = previous[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
            if filter_type == 0:
                predictor = 0
            elif filter_type == 1:
                predictor = left
            elif filter_type == 2:
                predictor = above
            elif filter_type == 3:
                predictor = (left + above) // 2
            else:
                predictor = _paeth(left, above, upper_left)
            row[index] = (value + predictor) & 0xFF
        rows.append((filter_type, row))
        previous = row
    return row_bytes, rows


def _filter_row(filter_type: int, row: bytearray, previous: bytes, bytes_per_pixel: int) -> bytes:
    filtered = bytearray(len(row))
    for index, value in enumerate(row):
        left = row[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
        above = previous[index]
        upper_left = previous[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
        if filter_type == 0:
            predictor = 0
        elif filter_type == 1:
            predictor = left
        elif filter_type == 2:
            predictor = above
        elif filter_type == 3:
            predictor = (left + above) // 2
        else:
            predictor = _paeth(left, above, upper_left)
        filtered[index] = (value - predictor) & 0xFF
    return bytes([filter_type]) + bytes(filtered)


def _sample_transform(maximum: int, chroma: float):
    cache: dict[tuple[int, int, int], tuple[int, int, int]] = {}

    def transform(red: int, green: int, blue: int) -> tuple[int, int, int]:
        key = (red, green, blue)
        if key not in cache:
            converted = invert_luminance(
                red / maximum,
                green / maximum,
                blue / maximum,
                chroma=chroma,
            )
            cache[key] = tuple(int(round(channel * maximum)) for channel in converted)  # type: ignore[assignment]
        return cache[key]

    return transform


def _transform_pixels(
    rows: list[tuple[int, bytearray]],
    width: int,
    bit_depth: int,
    color_type: int,
    chroma: float,
) -> None:
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    maximum = (1 << bit_depth) - 1
    transform = _sample_transform(maximum, chroma)
    if bit_depth in {8, 16}:
        sample_bytes = bit_depth // 8
        pixel_bytes = channels * sample_bytes
        for _, row in rows:
            for pixel_offset in range(0, width * pixel_bytes, pixel_bytes):
                samples = [
                    int.from_bytes(row[pixel_offset + index * sample_bytes : pixel_offset + (index + 1) * sample_bytes], "big")
                    for index in range(channels)
                ]
                if color_type in {0, 4}:
                    converted = (*transform(samples[0], samples[0], samples[0])[:1], *samples[1:])
                else:
                    converted = (*transform(*samples[:3]), *samples[3:])
                for index, sample in enumerate(converted):
                    start = pixel_offset + index * sample_bytes
                    row[start : start + sample_bytes] = sample.to_bytes(sample_bytes, "big")
        return

    # Packed grayscale rows (1, 2, and 4 bits per sample).
    mask = maximum
    for _, row in rows:
        for pixel in range(width):
            bit_offset = pixel * bit_depth
            byte_offset = bit_offset // 8
            shift = 8 - bit_depth - bit_offset % 8
            sample = (row[byte_offset] >> shift) & mask
            converted = transform(sample, sample, sample)[0]
            row[byte_offset] = (row[byte_offset] & ~(mask << shift)) | (converted << shift)


def _transform_transparency(data: bytes, bit_depth: int, color_type: int, chroma: float) -> bytes:
    if color_type not in {0, 2}:
        return data
    expected_length = 2 if color_type == 0 else 6
    if len(data) != expected_length:
        raise ValueError("invalid PNG transparency chunk")
    maximum = (1 << bit_depth) - 1
    transform = _sample_transform(maximum, chroma)
    samples = [int.from_bytes(data[index : index + 2], "big") for index in range(0, len(data), 2)]
    if any(sample > maximum for sample in samples):
        raise ValueError("invalid PNG transparent color")
    if color_type == 0:
        converted = (transform(samples[0], samples[0], samples[0])[0],)
    else:
        converted = transform(*samples)
    return b"".join(sample.to_bytes(2, "big") for sample in converted)


def darken_png(data: bytes, *, chroma: float = DEFAULT_CHROMA) -> bytes:
    """Return a dark variant of a supported non-interlaced PNG byte string."""
    multiplier = _validate_chroma(chroma)
    (width, height, bit_depth, color_type), chunks = _parse_png(data)
    compressed = b"".join(payload for chunk_type, payload in chunks if chunk_type == b"IDAT")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    row_bytes, rows = _decode_scanlines(compressed, width, height, bit_depth, channels)
    replacement_idat: bytes | None = None
    replacement_palette: bytes | None = None
    replacement_transparency: bytes | None = None

    if color_type == 3:
        palettes = [payload for chunk_type, payload in chunks if chunk_type == b"PLTE"]
        if len(palettes) != 1 or not palettes[0] or len(palettes[0]) % 3 or len(palettes[0]) > 768:
            raise ValueError("invalid or missing PNG palette")
        if len(palettes[0]) // 3 > 1 << bit_depth:
            raise ValueError("PNG palette has too many entries for its bit depth")
        transform = _sample_transform(255, multiplier)
        palette = bytearray()
        for offset in range(0, len(palettes[0]), 3):
            converted = transform(*palettes[0][offset : offset + 3])
            palette.extend(converted)
        replacement_palette = bytes(palette)
        # Palette alpha is stored separately in tRNS and remains byte-identical.
    else:
        _transform_pixels(rows, width, bit_depth, color_type, multiplier)
        bytes_per_pixel = max(1, (channels * bit_depth + 7) // 8)
        previous = bytes(row_bytes)
        encoded = bytearray()
        for filter_type, row in rows:
            encoded.extend(_filter_row(filter_type, row, previous, bytes_per_pixel))
            previous = row
        replacement_idat = zlib.compress(bytes(encoded), 9)
        transparencies = [payload for chunk_type, payload in chunks if chunk_type == b"tRNS"]
        if transparencies:
            if len(transparencies) != 1:
                raise ValueError("multiple PNG transparency chunks")
            replacement_transparency = _transform_transparency(
                transparencies[0], bit_depth, color_type, multiplier
            )

    output = bytearray(_PNG_SIGNATURE)
    wrote_replacement_idat = False
    for chunk_type, payload in chunks:
        if chunk_type == b"PLTE" and replacement_palette is not None:
            payload = replacement_palette
        elif chunk_type == b"tRNS" and replacement_transparency is not None:
            payload = replacement_transparency
        elif chunk_type == b"IDAT" and replacement_idat is not None:
            if wrote_replacement_idat:
                continue
            payload = replacement_idat
            wrote_replacement_idat = True
        output.extend(_png_chunk(chunk_type, payload))
    return bytes(output)


# CSS Color 4 named colors, excluding transparent and currentColor, whose
# special semantics should not be rewritten.  Keeping the table here avoids a
# dependency on a browser, Tk, or an external color package.
_NAMED_COLOR_DATA = """
aliceblue:f0f8ff antiquewhite:faebd7 aqua:00ffff aquamarine:7fffd4 azure:f0ffff
beige:f5f5dc bisque:ffe4c4 black:000000 blanchedalmond:ffebcd blue:0000ff
blueviolet:8a2be2 brown:a52a2a burlywood:deb887 cadetblue:5f9ea0 chartreuse:7fff00
chocolate:d2691e coral:ff7f50 cornflowerblue:6495ed cornsilk:fff8dc crimson:dc143c
cyan:00ffff darkblue:00008b darkcyan:008b8b darkgoldenrod:b8860b darkgray:a9a9a9
darkgrey:a9a9a9 darkgreen:006400 darkkhaki:bdb76b darkmagenta:8b008b
darkolivegreen:556b2f darkorange:ff8c00 darkorchid:9932cc darkred:8b0000
darksalmon:e9967a darkseagreen:8fbc8f darkslateblue:483d8b darkslategray:2f4f4f
darkslategrey:2f4f4f darkturquoise:00ced1 darkviolet:9400d3 deeppink:ff1493
deepskyblue:00bfff dimgray:696969 dimgrey:696969 dodgerblue:1e90ff firebrick:b22222
floralwhite:fffaf0 forestgreen:228b22 fuchsia:ff00ff gainsboro:dcdcdc ghostwhite:f8f8ff
gold:ffd700 goldenrod:daa520 gray:808080 grey:808080 green:008000 greenyellow:adff2f
honeydew:f0fff0 hotpink:ff69b4 indianred:cd5c5c indigo:4b0082 ivory:fffff0
khaki:f0e68c lavender:e6e6fa lavenderblush:fff0f5 lawngreen:7cfc00 lemonchiffon:fffacd
lightblue:add8e6 lightcoral:f08080 lightcyan:e0ffff lightgoldenrodyellow:fafad2
lightgray:d3d3d3 lightgrey:d3d3d3 lightgreen:90ee90 lightpink:ffb6c1 lightsalmon:ffa07a
lightseagreen:20b2aa lightskyblue:87cefa lightslategray:778899 lightslategrey:778899
lightsteelblue:b0c4de lightyellow:ffffe0 lime:00ff00 limegreen:32cd32 linen:faf0e6
magenta:ff00ff maroon:800000 mediumaquamarine:66cdaa mediumblue:0000cd
mediumorchid:ba55d3 mediumpurple:9370db mediumseagreen:3cb371 mediumslateblue:7b68ee
mediumspringgreen:00fa9a mediumturquoise:48d1cc mediumvioletred:c71585
midnightblue:191970 mintcream:f5fffa mistyrose:ffe4e1 moccasin:ffe4b5 navajowhite:ffdead
navy:000080 oldlace:fdf5e6 olive:808000 olivedrab:6b8e23 orange:ffa500
orangered:ff4500 orchid:da70d6 palegoldenrod:eee8aa palegreen:98fb98
paleturquoise:afeeee palevioletred:db7093 papayawhip:ffefd5 peachpuff:ffdab9
peru:cd853f pink:ffc0cb plum:dda0dd powderblue:b0e0e6 purple:800080
rebeccapurple:663399 red:ff0000 rosybrown:bc8f8f royalblue:4169e1 saddlebrown:8b4513
salmon:fa8072 sandybrown:f4a460 seagreen:2e8b57 seashell:fff5ee sienna:a0522d
silver:c0c0c0 skyblue:87ceeb slateblue:6a5acd slategray:708090 slategrey:708090
snow:fffafa springgreen:00ff7f steelblue:4682b4 tan:d2b48c teal:008080
thistle:d8bfd8 tomato:ff6347 turquoise:40e0d0 violet:ee82ee wheat:f5deb3
white:ffffff whitesmoke:f5f5f5 yellow:ffff00 yellowgreen:9acd32
"""
_NAMED_COLORS = {
    name: tuple(int(hex_color[index : index + 2], 16) for index in (0, 2, 4))
    for token in _NAMED_COLOR_DATA.split()
    for name, hex_color in [token.split(":", 1)]
}
_COLOR_PROPERTIES = (
    "fill|stroke|color|stop-color|flood-color|lighting-color|solid-color|viewport-fill|"
    "background-color|outline-color|text-decoration-color|caret-color|accent-color"
)
_COLOR_ATTRIBUTE_RE = re.compile(
    rf"(?P<prefix>(?<![\w:.-])(?:{_COLOR_PROPERTIES})\s*=\s*)(?P<quote>['\"])(?P<value>.*?)(?P=quote)",
    re.IGNORECASE | re.DOTALL,
)
_STYLE_ATTRIBUTE_RE = re.compile(
    r"(?P<prefix>(?<![\w:.-])style\s*=\s*)(?P<quote>['\"])(?P<value>.*?)(?P=quote)",
    re.IGNORECASE | re.DOTALL,
)
_STYLE_ELEMENT_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style\s*>)", re.IGNORECASE | re.DOTALL)
_CSS_DECLARATION_RE = re.compile(
    rf"(?P<prefix>(?<![\w.-])(?:{_COLOR_PROPERTIES})\s*:\s*)(?P<value>[^;}}]+)",
    re.IGNORECASE,
)
_HEX_COLOR_RE = re.compile(r"(?<![\w#])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![\w])")
_RGB_COLOR_RE = re.compile(r"(?<![\w.-])rgba?\(\s*([^()]*?)\s*\)", re.IGNORECASE)
_NAMED_COLOR_RE = re.compile(
    r"(?<![\w#.-])(" + "|".join(sorted(_NAMED_COLORS, key=len, reverse=True)) + r")(?![\w.-])",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"(url\(\s*[^)]*\))", re.IGNORECASE)


def _rgb_channel(token: str) -> int:
    token = token.strip()
    if token.endswith("%"):
        value = float(token[:-1]) * 255.0 / 100.0
    else:
        value = float(token)
    return int(round(min(255.0, max(0.0, value))))


def _transform_rgb_function(match: re.Match[str], chroma: float) -> str:
    body = match.group(1).strip()
    alpha: str | None = None
    try:
        if "/" in body:
            channels, alpha_text = body.split("/", 1)
            alpha = alpha_text.strip()
            if not alpha or "/" in alpha_text:
                return match.group(0)
        else:
            channels = body
        if "," in channels:
            parts = [part.strip() for part in channels.split(",")]
            if alpha is None and len(parts) == 4:
                alpha = parts.pop()
            if len(parts) != 3 or any(not part for part in parts):
                return match.group(0)
        else:
            parts = channels.split()
            if len(parts) != 3:
                return match.group(0)
        red, green, blue = (_rgb_channel(part) for part in parts)
    except (ValueError, TypeError):
        return match.group(0)
    converted = _invert_rgb_values(red, green, blue, chroma)
    if alpha is not None:
        return f"rgba({converted[0]}, {converted[1]}, {converted[2]}, {alpha})"
    return "#" + "".join(f"{channel:02x}" for channel in converted)


def _transform_hex_color(match: re.Match[str], chroma: float) -> str:
    value = match.group(0)[1:]
    if len(value) in {3, 4}:
        value = "".join(character * 2 for character in value)
    red, green, blue = (int(value[index : index + 2], 16) for index in (0, 2, 4))
    converted = _invert_rgb_values(red, green, blue, chroma)
    suffix = value[6:] if len(value) == 8 else ""
    return "#" + "".join(f"{channel:02x}" for channel in converted) + suffix.lower()


def _transform_named_color(match: re.Match[str], chroma: float) -> str:
    converted = _invert_rgb_values(*_NAMED_COLORS[match.group(1).lower()], chroma)
    return "#" + "".join(f"{channel:02x}" for channel in converted)


def _transform_color_fragment(value: str, chroma: float) -> str:
    value = _HEX_COLOR_RE.sub(lambda match: _transform_hex_color(match, chroma), value)
    value = _RGB_COLOR_RE.sub(lambda match: _transform_rgb_function(match, chroma), value)
    return _NAMED_COLOR_RE.sub(lambda match: _transform_named_color(match, chroma), value)


def _transform_color_value(value: str, chroma: float) -> str:
    # A fragment identifier such as url(#bed) is not the three-digit hex color
    # #bed.  Transform only the tokens outside URL references.
    pieces = _URL_RE.split(value)
    for index in range(0, len(pieces), 2):
        pieces[index] = _transform_color_fragment(pieces[index], chroma)
    return "".join(pieces)


def _transform_css(value: str, chroma: float) -> str:
    return _CSS_DECLARATION_RE.sub(
        lambda match: match.group("prefix") + _transform_color_value(match.group("value"), chroma),
        value,
    )


def darken_svg(source: str, *, chroma: float = DEFAULT_CHROMA) -> str:
    """Transform SVG presentation attributes and inline/style-element colors."""
    multiplier = _validate_chroma(chroma)

    def color_attribute(match: re.Match[str]) -> str:
        quote = match.group("quote")
        return (
            match.group("prefix")
            + quote
            + _transform_color_value(match.group("value"), multiplier)
            + quote
        )

    def style_attribute(match: re.Match[str]) -> str:
        quote = match.group("quote")
        return match.group("prefix") + quote + _transform_css(match.group("value"), multiplier) + quote

    def style_element(match: re.Match[str]) -> str:
        return match.group(1) + _transform_css(match.group(2), multiplier) + match.group(3)

    source = _STYLE_ATTRIBUTE_RE.sub(style_attribute, source)
    source = _COLOR_ATTRIBUTE_RE.sub(color_attribute, source)
    return _STYLE_ELEMENT_RE.sub(style_element, source)


def _atomic_write(destination: Path, data: bytes) -> None:
    descriptor, temporary_name = tempfile.mkstemp(prefix=destination.name + ".", dir=destination.parent)
    try:
        with os.fdopen(descriptor, "wb") as temporary:
            temporary.write(data)
        os.replace(temporary_name, destination)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


def create_dark_variant(
    source: str | os.PathLike[str],
    destination: str | os.PathLike[str],
    *,
    chroma: float = DEFAULT_CHROMA,
) -> bool:
    """Create a PNG/SVG dark variant atomically; return False on any failure.

    Existing source and destination files are left untouched if reading,
    parsing, conversion, or writing fails.
    """
    source_path = Path(source)
    destination_path = Path(destination)
    try:
        if source_path.resolve() == destination_path.resolve() or not source_path.is_file():
            return False
        if not destination_path.parent.is_dir():
            return False
        multiplier = _validate_chroma(chroma)
        data = source_path.read_bytes()
        if source_path.suffix.lower() == ".png" and data.startswith(_PNG_SIGNATURE):
            converted = darken_png(data, chroma=multiplier)
        elif source_path.suffix.lower() == ".svg" and not data.startswith(_PNG_SIGNATURE):
            converted = darken_svg(data.decode("utf-8-sig"), chroma=multiplier).encode("utf-8")
        else:
            return False
        _atomic_write(destination_path, converted)
        return True
    except (OSError, UnicodeError, ValueError, TypeError, OverflowError, struct.error, zlib.error):
        return False
