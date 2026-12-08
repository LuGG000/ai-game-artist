"""Reference images in Blender and the comparison of an object's silhouette with them.

setup_references puts reference images into the scene as image empties aligned to the orthographic views, in a
collection that is excluded from renders. compare_silhouette measures how well the silhouette of an object
matches the silhouette in a reference image. The ids of the measurements are listed in docs/measurements.md, the
conventions in docs/reference.md. The tolerances and colours below are measuring and display precision, not asset
rules.

Live Blender, also through the Blender MCP:

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import reference
    reference.setup_references({"front": r"<front.png>"}, obj=bpy.data.objects["X"])
    reference.compare_silhouette(bpy.data.objects["X"], r"<front.png>", "front")

Headless: `run.py -- reference-setup` and `run.py -- reference-compare`, see run.py and add_command below.
"""
import argparse
from pathlib import Path

import bpy
import numpy as np

from gameart import profile as profiles
from gameart.blender import capture, cli

COLLECTION_NAME = "Reference"  # Exporters and render tools that work on the whole scene skip this collection.
IMAGE_PREFIX = "Reference_"

# Euler rotation (X, Y, Z in degrees) that turns an image empty, which lies in its XY plane and faces +Z, so that
# it faces the camera of a view: right and up as in capture.VIEWS.
IMAGE_ROTATION = {
    "front": (90.0, 0.0, 0.0),
    "back": (90.0, 0.0, 180.0),
    "right": (90.0, 0.0, 90.0),
    "left": (90.0, 0.0, -90.0),
    "top": (0.0, 0.0, 0.0),
}
GAP_RATIO = 0.25  # Distance of an image from the work area, as a fraction of the work area's largest side.
IMAGE_OPACITY = 0.5  # So that the model stays visible in front of its reference.

DECIMALS = 6  # Floats are rounded to this many decimals.
BACKGROUND_TOLERANCE = 0.1  # An image pixel is background when no channel differs from it by more than this (0..1).
ALPHA_THRESHOLD = 0.5  # A pixel with at least this alpha belongs to the silhouette.
SILHOUETTE_SIZE = 1024  # Longer side in pixels of the rendered silhouette of the object.
COMPARE_GRID = 512  # Both silhouettes are resampled to this many pixels on each side before they are compared.

OVERLAY_BACKGROUND = (30, 30, 34)
OVERLAY_BOTH = (200, 200, 200)
OVERLAY_OBJECT_ONLY = (255, 140, 20)
OVERLAY_REFERENCE_ONLY = (40, 160, 255)


def setup_references(images, height=None, obj=None):
    """Place reference images as image empties around the work area, replacing earlier ones.

    images: {view: image path} with views from capture.AXIS_VIEWS. The empties sit in the collection COLLECTION_NAME,
    which is hidden in renders, facing the camera of their view and behind the work area as seen from it. Only the
    images are scaled: the image height becomes `height` metres, or the extent of the object's bounds along the
    image's vertical axis (Z; Y for the top view). The work area is the bounds of the object, or without one a
    box of `height` metres on the ground around the origin. Crop the images to the object, as their edges are the
    object's bounds.

    Returns {"collection": name, "objects": {view: empty name}, "size": {view: [width, height] in metres}}.
    """
    unknown = [view for view in images if view not in capture.AXIS_VIEWS]
    if unknown or not images:
        raise ValueError(f"Name at least one view of {list(capture.AXIS_VIEWS)}; got {unknown}")
    if height is None and obj is None:
        raise ValueError("The height of the reference images is not known; pass it in metres or name an object")
    missing = [str(path) for path in images.values() if not Path(path).is_file()]
    if missing:
        raise ValueError(f"Reference images not found: {missing}")

    if obj is None:
        low, high = np.array([-height / 2, -height / 2, 0.0]), np.array([height / 2, height / 2, height])
    else:
        low, high = capture.object_bounds(obj)
    gap = GAP_RATIO * (high - low).max()

    collection = _empty_collection()
    result = {"collection": collection.name, "objects": {}, "size": {}}
    for view, path in images.items():
        image = capture.load_image(path, IMAGE_PREFIX + view)
        vertical = height if height is not None else (high - low)[1 if view == "top" else 2]
        width = vertical * image.size[0] / image.size[1]
        empty = bpy.data.objects.new(IMAGE_PREFIX + view, None)
        empty.empty_display_type = "IMAGE"
        empty.data = image
        empty.empty_display_size = max(width, vertical)  # The longer side of the image
        empty.empty_image_side = "FRONT"
        empty.show_empty_image_only_axis_aligned = True
        empty.use_empty_image_alpha = True
        empty.color = (1.0, 1.0, 1.0, IMAGE_OPACITY)
        empty.rotation_euler = np.radians(IMAGE_ROTATION[view])
        empty.location = _image_centre(view, low, high, gap, vertical)
        collection.objects.link(empty)
        result["objects"][view] = empty.name
        result["size"][view] = [_plain(width), _plain(vertical)]
    return result


def _empty_collection():
    """The reference collection, emptied of earlier references and their images; hidden in renders."""
    collection = bpy.data.collections.get(COLLECTION_NAME)
    if collection is None:
        collection = bpy.data.collections.new(COLLECTION_NAME)
        bpy.context.scene.collection.children.link(collection)
    for empty in list(collection.objects):
        image = empty.data
        bpy.data.objects.remove(empty)
        if image is not None and image.users == 0:
            bpy.data.images.remove(image)
    collection.hide_render = True
    return collection


def _image_centre(view, low, high, gap, vertical):
    centre = (low + high) / 2
    middle = low[2] + vertical / 2
    return {
        "front": (centre[0], high[1] + gap, middle),
        "back": (centre[0], low[1] - gap, middle),
        "left": (high[0] + gap, centre[1], middle),
        "right": (low[0] - gap, centre[1], middle),
        "top": (centre[0], centre[1], low[2] - gap),
    }[view]


def compare_silhouette(obj, image_path, view, output=None, background_tolerance=BACKGROUND_TOLERANCE):
    """Compare the silhouette of an object with the one in a reference image.

    The object is rendered orthographically from `view` (one of capture.AXIS_VIEWS). The reference silhouette is
    the alpha channel of the image when it has transparent pixels, otherwise every pixel that differs from the
    background colour, the median of the four corners, by more than background_tolerance (0..1) in a channel.
    Reference images have arbitrary margins, so both silhouettes are cropped to their bounding box and stretched to
    the same grid before they are compared; the aspect ratios of the boxes are measured separately.

    Returns silhouette_iou (intersection over union, 0..1), silhouette_coverage_object_only and
    silhouette_coverage_reference_only (fractions of the union), silhouette_aspect_object and
    silhouette_aspect_reference (width over height of the bounding box). With `output`, writes an overlay PNG on
    the grid: both silhouettes grey, the object alone orange, the reference alone blue.
    """
    if view not in capture.AXIS_VIEWS:
        raise ValueError(f"Unknown view '{view}'; a silhouette needs one of {list(capture.AXIS_VIEWS)}")
    reference_pixels = capture.read_image(image_path)

    with capture.temporary_scene(obj, transparent=True) as stage:
        stage.show(capture.flat_material("Silhouette", (255, 255, 255)))
        stage.frame(view, SILHOUETTE_SIZE, fit_aspect=True)
        object_mask = capture.render_to_array(stage)[..., 3] >= ALPHA_THRESHOLD
    reference_mask = _reference_mask(reference_pixels, background_tolerance)
    if not object_mask.any():
        raise ValueError(f"Object '{obj.name}' has no silhouette in the {view} view")
    if not reference_mask.any():
        raise ValueError(f"The reference image '{image_path}' shows no silhouette; it is all background")

    shown, shown_aspect = _fit(object_mask)
    wanted, wanted_aspect = _fit(reference_mask)
    union = (shown | wanted).sum()
    if output is not None:
        _write_overlay(output, shown, wanted)
    return {
        "silhouette_iou": _plain((shown & wanted).sum() / union),
        "silhouette_coverage_object_only": _plain((shown & ~wanted).sum() / union),
        "silhouette_coverage_reference_only": _plain((wanted & ~shown).sum() / union),
        "silhouette_aspect_object": _plain(shown_aspect),
        "silhouette_aspect_reference": _plain(wanted_aspect),
    }


def _plain(value):
    return round(float(value), DECIMALS)


def _reference_mask(pixels, tolerance):
    alpha = pixels[..., 3]
    if alpha.min() < 1.0:
        return alpha >= ALPHA_THRESHOLD
    corners = np.array([pixels[0, 0], pixels[0, -1], pixels[-1, 0], pixels[-1, -1]])
    background = np.median(corners[:, :3], axis=0)
    return np.abs(pixels[..., :3] - background).max(axis=2) > tolerance


def _fit(mask):
    """Crop a mask to its bounding box and resample it to COMPARE_GRID squared; also return the box's aspect."""
    rows, columns = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
    box = mask[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1]
    height, width = box.shape
    row = ((np.arange(COMPARE_GRID) + 0.5) * height / COMPARE_GRID).astype(int)
    column = ((np.arange(COMPARE_GRID) + 0.5) * width / COMPARE_GRID).astype(int)
    return box[row][:, column], width / height


def _write_overlay(path, shown, wanted):
    image = np.empty((*shown.shape, 4), np.uint8)
    image[:] = (*OVERLAY_BACKGROUND, 255)
    image[shown & ~wanted] = (*OVERLAY_OBJECT_ONLY, 255)
    image[wanted & ~shown] = (*OVERLAY_REFERENCE_ONLY, 255)
    image[shown & wanted] = (*OVERLAY_BOTH, 255)
    capture.write_png(path, image)


def _image_argument(text):
    view, separator, path = text.partition("=")
    if not separator or view not in capture.AXIS_VIEWS:
        raise argparse.ArgumentTypeError(
            f"expected VIEW=PATH with VIEW one of {list(capture.AXIS_VIEWS)}, got '{text}'"
        )
    return view, cli.path_argument(path)


def _add_image_argument(parser):
    parser.add_argument(
        "--image", action="append", required=True, type=_image_argument, metavar="VIEW=PATH",
        help=f"Reference image of a view ({', '.join(capture.AXIS_VIEWS)}); may be given several times",
    )


def _object(name):
    if name not in bpy.data.objects:
        raise ValueError(f"No object named '{name}' in the file")
    return bpy.data.objects[name]


def add_command(commands):
    """Register `reference-setup` and `reference-compare`."""
    setup = commands.add_parser("reference-setup", help="Place reference images aligned to the orthographic views")
    _add_image_argument(setup)
    setup.add_argument("--height", type=float, help="Height of the images in metres; default: the bounds of --object")
    setup.add_argument("--object", help="Object whose bounds give the size and place of the images")
    setup.add_argument("--save-as", type=cli.path_argument, help="Save the file with the references to this path")
    setup.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    setup.set_defaults(run=_run_setup)

    compare = commands.add_parser(
        "reference-compare", help="Measure how well an object's silhouette matches reference images"
    )
    compare.add_argument("--object", required=True, help="Name of the object")
    _add_image_argument(compare)
    compare.add_argument("--background-tolerance", type=float, default=BACKGROUND_TOLERANCE,
                         help="Largest channel difference (0..1) from the corner colour that counts as background")
    compare.add_argument(
        "--output-dir", type=cli.path_argument, help="Directory for the overlay PNGs <object>_silhouette_<view>.png"
    )
    cli.add_profile_arguments(compare)
    compare.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    compare.set_defaults(run=_run_compare)


def _run_setup(args):
    result = setup_references(dict(args.image), args.height, _object(args.object) if args.object else None)
    if args.save_as:
        bpy.ops.wm.save_as_mainfile(filepath=args.save_as, copy=True)
    cli.write_result(result, args.output)
    return 0


def _run_compare(args):
    obj = _object(args.object)
    profile = profiles.load_profile(args.profile) if args.profile else None
    if args.output_dir:
        Path(args.output_dir).mkdir(parents=True, exist_ok=True)
    measurements = {}
    for view, path in dict(args.image).items():
        overlay = Path(args.output_dir) / f"{obj.name}_silhouette_{view}.png" if args.output_dir else None
        for key, value in compare_silhouette(obj, path, view, overlay, args.background_tolerance).items():
            measurements[f"{key}_{view}"] = value
    if profile is None:
        document = {"asset": obj.name, "source": cli.SOURCE, "measurements": measurements}
    else:
        document = profiles.build_report(obj.name, cli.SOURCE, measurements, profile, args.asset_class, args.target)
    cli.write_result(document, args.output)
    return cli.EXIT_FAILED if document.get("passed") is False else 0
