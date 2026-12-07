"""Write the synthetic images of the texture-check tests and run texture-check cases on them in one Blender.

    blender --background --factory-startup --python check_textures.py -- --images-dir images --cases cases.json --output summary.json

cases.json is a list of {"name": ..., "args": [texture-check arguments]}. The summary maps every case name to its exit
code, its stderr and the document it wrote (`--output` is added), and records the names of bpy.data.images before and
after all cases.

Images (PNG, written here without Blender's writer, so that the stored values are known exactly); 8 bit and
16 x 16 pixels unless said:

grey128        RGB, every texel 128
dark           RGB, every texel 20
two_value      RGB grey, 32 of 256 texels 40 (the first 2 rows), the others 200
red            RGB, every texel (255, 0, 0)
split          RGBA, left half grey 200 and alpha 255, right half grey 50 and alpha 0
mask_right     grey, 255 in the right half, 0 in the left half
metallic       grey, 20 x 20: 180 texels 0, 40 texels 128, 180 texels 255
roughness      grey 16 bit, 20 x 12: left half 0.2, right half 0.8
orm            RGB (204, 102, 255)
emission       RGB, a quarter of the texels (255, 0, 0), the others black
normal_tilt    RGB 16 bit, every texel the unit normal (0.3, 0.4, sqrt(0.75)), 30 degrees from flat
normal_inverted  the same with the green component negated
normal_short   the tilted normal scaled to the length 0.8
normal_flat    RGB, every texel (128, 128, 255)
normal_mixed   RGB 16 bit, the left half flat (0, 0, 1), the right half tilted like normal_tilt
"""
import argparse
import contextlib
import io
import json
import struct
import sys
import zlib
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import run  # noqa: E402

SIZE = 16
COLOR_TYPES = {1: 0, 2: 4, 3: 2, 4: 6}  # PNG colour type by number of channels
TILT = (0.3, 0.4)


def write_png(path, values, depth):
    """Write (height, width, channels) integers as a PNG of 8 or 16 bits per channel, the top row first."""
    height, width, channels = values.shape
    raw = values.astype(">u2" if depth == 16 else np.uint8)
    rows = b"".join(b"\0" + raw[y].tobytes() for y in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, depth, COLOR_TYPES[channels], 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    )


def solid(width, height, texel):
    return np.tile(np.array(texel), (height, width, 1))


def left_right(width, height, left, right):
    values = solid(width, height, left)
    values[:, width // 2:] = right
    return values


def encode(vectors):
    """Unit normals (..., 3) as 16-bit stored values."""
    return np.round((np.asarray(vectors) + 1.0) / 2.0 * 65535.0).astype(np.int64)


def tilted(sign=1.0, length=1.0):
    return np.array([TILT[0], sign * TILT[1], np.sqrt(1.0 - TILT[0] ** 2 - TILT[1] ** 2)]) * length


def images():
    """Name -> (values, bit depth)."""
    quarter = solid(SIZE, SIZE, (0, 0, 0))
    quarter[: SIZE // 2, : SIZE // 2] = (255, 0, 0)
    two_value = solid(SIZE, SIZE, (200,) * 3)
    two_value[:2] = (40,) * 3
    metallic = np.concatenate([np.zeros(180), np.full(40, 128), np.full(180, 255)]).reshape(20, 20, 1)
    return {
        "grey128": (solid(SIZE, SIZE, (128,) * 3), 8),
        "dark": (solid(SIZE, SIZE, (20,) * 3), 8),
        "two_value": (two_value, 8),
        "red": (solid(SIZE, SIZE, (255, 0, 0)), 8),
        "split": (left_right(SIZE, SIZE, (200, 200, 200, 255), (50, 50, 50, 0)), 8),
        "mask_right": (left_right(SIZE, SIZE, (0,), (255,)), 8),
        "metallic": (metallic, 8),
        "roughness": (left_right(20, 12, (13107,), (52428,)), 16),
        "orm": (solid(SIZE, SIZE, (204, 102, 255)), 8),
        "emission": (quarter, 8),
        "normal_tilt": (solid(SIZE, SIZE, encode(tilted())), 16),
        "normal_inverted": (solid(SIZE, SIZE, encode(tilted(sign=-1.0))), 16),
        "normal_short": (solid(SIZE, SIZE, encode(tilted(length=0.8))), 16),
        "normal_flat": (solid(SIZE, SIZE, (128, 128, 255)), 8),
        "normal_mixed": (left_right(SIZE, SIZE, encode((0, 0, 1)), encode(tilted())), 16),
    }


def run_case(case, output):
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        try:
            code = run.main([*case["args"], "--output", str(output)])
        except SystemExit as exit_request:  # argparse reports a usage error this way
            code = exit_request.code
    return {
        "exit": code,
        "stderr": stderr.getvalue(),
        "result": json.loads(output.read_text(encoding="utf-8")) if output.is_file() else None,
    }


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images-dir", required=True, type=Path)
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)

    args.images_dir.mkdir(parents=True, exist_ok=True)
    for name, (values, depth) in images().items():
        write_png(args.images_dir / f"{name}.png", values, depth)

    before = sorted(bpy.data.images.keys())
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    results = {case["name"]: run_case(case, args.images_dir / f"{case['name']}.json") for case in cases}
    summary = {"cases": results, "images": {"before": before, "after": sorted(bpy.data.images.keys())}}
    args.output.write_text(json.dumps(summary), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
