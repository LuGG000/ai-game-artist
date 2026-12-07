"""A small PNG reader for tests, so that pixels can be asserted without any image library.

Reads 8-bit, non-interlaced greyscale, RGB and RGBA files, which is what Blender writes.
"""
import struct
import zlib

CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}


class Image:
    """Pixels as (r, g, b) or (r, g, b, a) tuples, row 0 at the top."""

    def __init__(self, width, height, rows):
        self.width = width
        self.height = height
        self.rows = rows

    def pixel(self, x, y):
        return self.rows[y][x]

    def count(self, rgb, tolerance=3):
        """Number of pixels whose colour channels are all within tolerance of rgb."""
        return sum(
            all(abs(channel - wanted) <= tolerance for channel, wanted in zip(pixel, rgb))
            for row in self.rows
            for pixel in row
        )


def read_png(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    position, header, compressed = 8, None, b""
    while position < len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        body = data[position + 8:position + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            compressed += body
        position += 12 + length
    width, height, depth, colour_type, _, _, interlace = header
    assert depth == 8 and interlace == 0 and colour_type in CHANNELS, f"unsupported PNG: {header}"

    channels = CHANNELS[colour_type]
    stride = width * channels
    raw = zlib.decompress(compressed)
    previous = bytearray(stride)
    rows = []
    for y in range(height):
        kind = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        _unfilter(kind, line, previous, channels)
        previous = line
        rows.append([tuple(line[x * channels:(x + 1) * channels]) for x in range(width)])
    return Image(width, height, rows)


def _unfilter(kind, line, previous, step):
    for i in range(len(line)):
        left = line[i - step] if i >= step else 0
        up = previous[i]
        upper_left = previous[i - step] if i >= step else 0
        if kind == 1:
            line[i] = (line[i] + left) & 255
        elif kind == 2:
            line[i] = (line[i] + up) & 255
        elif kind == 3:
            line[i] = (line[i] + (left + up) // 2) & 255
        elif kind == 4:
            estimate = left + up - upper_left
            from_left, from_up, from_upper_left = abs(estimate - left), abs(estimate - up), abs(estimate - upper_left)
            if from_left <= from_up and from_left <= from_upper_left:
                predictor = left
            elif from_up <= from_upper_left:
                predictor = up
            else:
                predictor = upper_left
            line[i] = (line[i] + predictor) & 255
