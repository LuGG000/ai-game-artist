"""Write the reference images of the reference tests into a directory.

    blender --background --factory-startup scene.blend --python make_reference_images.py -- --output-dir images

cube_flat.png is a render of Cube_Clean from the front on a flat background, cube_alpha.png the same with a
transparent background. square_alpha.png and square_flat.png show a filled square with unequal margins,
wide_alpha.png a rectangle twice as wide as it is high, blank.png nothing at all.
"""
import argparse
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import capture, diagnostics  # noqa: E402

CUBE_SIZE = 256
SQUARE_IMAGE = 160
SQUARE_BOX = (20, 40, 120, 140)  # left, bottom, right, top in pixels: 100 x 100 with unequal margins
BACKGROUND_CHANGE = 0.05  # A pixel that differs from the corner pixel by more than this is part of the cube.


def write_cube_images(directory):
    result = diagnostics.render_diagnostics(
        bpy.data.objects["Cube_Clean"], ["face_orientation"], ["front"], directory, size=CUBE_SIZE
    )
    flat = Path(result["files"]["face_orientation"][0]).replace(directory / "cube_flat.png")
    pixels = capture.read_image(flat)
    cube = np.abs(pixels[..., :3] - pixels[0, 0, :3]).max(axis=2) > BACKGROUND_CHANGE
    rgba = np.round(np.dstack([pixels[..., :3], cube]) * 255).astype(np.uint8)
    capture.write_png(directory / "cube_alpha.png", rgba)


def write_square_images(directory):
    left, bottom, right, top = SQUARE_BOX
    alpha = np.zeros((SQUARE_IMAGE, SQUARE_IMAGE, 4), np.uint8)
    alpha[bottom:top, left:right] = (200, 60, 60, 255)
    capture.write_png(directory / "square_alpha.png", alpha)
    flat = np.full((SQUARE_IMAGE, SQUARE_IMAGE, 4), 255, np.uint8)
    flat[bottom:top, left:right] = (30, 30, 30, 255)
    capture.write_png(directory / "square_flat.png", flat)
    wide = np.zeros((SQUARE_IMAGE, SQUARE_IMAGE, 4), np.uint8)
    wide[40:100, 20:140] = (60, 200, 60, 255)
    capture.write_png(directory / "wide_alpha.png", wide)
    capture.write_png(directory / "blank.png", np.full((SQUARE_IMAGE, SQUARE_IMAGE, 4), 255, np.uint8))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_cube_images(args.output_dir)
    write_square_images(args.output_dir)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
