"""Write the synthetic images of the tile-check tests as PNG files.

    blender --background --factory-startup --python make_tile_images.py -- --output-dir images

sine_periodic.png   0.5 + 0.5 sin(2 pi * 2 x / width + pi / 4): two whole periods across the width, constant in Y
sine_half_more.png  the same with 2.5 periods: the last column is half a period away from continuing the first
gradient.png        a linear ramp from 0 to 1 along X, constant in Y
noise.png           white noise from a fixed seed, the same value in all three channels
flat.png            one grey value everywhere

All images are SIZE x SIZE pixels, grey, 8 bit.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import capture  # noqa: E402

SIZE = 128
PHASE = np.pi / 4  # The wrap of a sine lies at this phase, where the ratio of wrap step to mean step is about 1.1.
FLAT_VALUE = 128 / 255
NOISE_SEED = 1


def images():
    x = np.arange(SIZE) / SIZE

    def along_x(values):
        return np.tile(values, (SIZE, 1))  # the same row for every row of the image

    return {
        "sine_periodic": along_x(0.5 + 0.5 * np.sin(2 * np.pi * 2.0 * x + PHASE)),
        "sine_half_more": along_x(0.5 + 0.5 * np.sin(2 * np.pi * 2.5 * x + PHASE)),
        "gradient": along_x(np.arange(SIZE) / (SIZE - 1)),
        "noise": np.random.default_rng(NOISE_SEED).random((SIZE, SIZE)),
        "flat": np.full((SIZE, SIZE), FLAT_VALUE),
    }


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, grey in images().items():
        rgba = np.full((SIZE, SIZE, 4), 255, np.uint8)
        rgba[:, :, :3] = np.round(grey * 255.0)[:, :, None]
        capture.write_png(args.output_dir / f"{name}.png", rgba)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
