"""A minimal PNG reader for the tests: 8-bit grey, RGB or RGBA, not interlaced. Standard library only."""
import struct
import zlib

CHANNELS_BY_COLOR_TYPE = {0: 1, 2: 3, 6: 4}


def _paeth(left, up, up_left):
    estimate = left + up - up_left
    distances = (abs(estimate - left), abs(estimate - up), abs(estimate - up_left))
    return (left, up, up_left)[distances.index(min(distances))]


def read_png(path):
    """Return (width, height, channels, rows) where rows[y][x] is a tuple of 0..255 values; row 0 is the top."""
    with open(path, "rb") as file:
        data = file.read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG file"
    position, header, compressed = 8, None, b""
    while position < len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        body = data[position + 8:position + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            compressed += body
        position += length + 12
    width, height, depth, color_type, _, _, interlace = header
    assert depth == 8 and interlace == 0 and color_type in CHANNELS_BY_COLOR_TYPE, f"unsupported PNG {header}"
    channels = CHANNELS_BY_COLOR_TYPE[color_type]
    stride = width * channels
    raw = zlib.decompress(compressed)
    previous = bytearray(stride)
    rows = []
    for y in range(height):
        filter_type = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up = previous[i]
            up_left = previous[i - channels] if i >= channels else 0
            line[i] = (line[i] + (0, left, up, (left + up) // 2, _paeth(left, up, up_left))[filter_type]) & 0xFF
        previous = line
        rows.append([tuple(line[x * channels:(x + 1) * channels]) for x in range(width)])
    return width, height, channels, rows


def pixel(path, u, v):
    """The pixel at a UV coordinate; V runs from the bottom of the image up."""
    width, height, _, rows = read_png(path)
    return rows[height - 1 - min(int(v * height), height - 1)][min(int(u * width), width - 1)]
