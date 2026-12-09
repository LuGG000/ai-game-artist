"""Render review pictures of an asset: shaded, with its own materials, in a fixed photo rig.

`diagnose` shows defects with false colours; these pictures show the look, so that a critique round in Blender has
something to judge colour and surface by. The rig describes how the asset is photographed, not what it must look
like: two lights that turn with the camera, and an environment that is either flat or a studio with a bright band
at the horizon, which gives metal and glossy paint something to reflect. The asset's own LOD levels above 0 and
its collision objects are left out; naming a LOD level renders that level alone.
"""
import math
from contextlib import contextmanager
from pathlib import Path

import bpy
from mathutils import Vector

from gameart.blender import capture, cli
from gameart.blender.asset import asset_root, unseen_parts

ENVIRONMENTS = ("flat", "studio")
DEFAULT_SIZE = 768  # Edge length of a picture in pixels.
SHEET_COLUMNS = 3  # Pictures per row of a contact sheet.
BACKGROUND = (128, 128, 128)  # sRGB colour behind the asset, the same as the engine review pictures.
FLAT_AMBIENT = 0.3  # Linear grey that lights the asset from everywhere in the flat environment.
# Studio environment: linear grey by height of the direction, 0 straight down, 0.5 the horizon, 1 straight up.
STUDIO_RAMP = ((0.0, 0.08), (0.47, 0.12), (0.5, 1.6), (0.6, 1.6), (0.68, 0.45), (1.0, 0.3))
# Lights relative to the camera, as (right, up, towards the asset) of the direction the light shines in.
KEY_LIGHT = ((0.45, -0.65, 0.6), 3.0)
FILL_LIGHT = ((-0.8, 0.25, 0.55), 1.0)
RENDER_SAMPLES = 32


def _world(scene, environment):
    world = bpy.data.worlds.new("GameArtReview")
    tree = world.node_tree
    background = next(node for node in tree.nodes if node.type == "BACKGROUND")
    output = next(node for node in tree.nodes if node.type == "OUTPUT_WORLD")
    if environment == "flat":
        light_colour = (FLAT_AMBIENT,) * 3 + (1.0,)
        background.inputs["Color"].default_value = light_colour
        light = background
    else:
        direction = tree.nodes.new("ShaderNodeTexCoord")
        split = tree.nodes.new("ShaderNodeSeparateXYZ")
        height = tree.nodes.new("ShaderNodeMapRange")
        height.inputs["From Min"].default_value = -1.0
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        elements = ramp.color_ramp.elements
        for index, (position, value) in enumerate(STUDIO_RAMP):
            element = elements[index] if index < len(elements) else elements.new(position)
            element.position = position
            element.color = (value, value, value, 1.0)
        tree.links.new(direction.outputs["Generated"], split.inputs[0])
        tree.links.new(split.outputs["Z"], height.inputs["Value"])
        tree.links.new(height.outputs["Result"], ramp.inputs["Fac"])
        tree.links.new(ramp.outputs["Color"], background.inputs["Color"])
        light = background
    # The camera sees a plain backdrop; only light and reflections come from the environment.
    backdrop = tree.nodes.new("ShaderNodeBackground")
    backdrop.inputs["Color"].default_value = (*capture.srgb_to_linear(BACKGROUND), 1.0)
    path = tree.nodes.new("ShaderNodeLightPath")
    mix = tree.nodes.new("ShaderNodeMixShader")
    tree.links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
    tree.links.new(light.outputs["Background"], mix.inputs[1])
    tree.links.new(backdrop.outputs["Background"], mix.inputs[2])
    tree.links.new(mix.outputs["Shader"], output.inputs["Surface"])
    scene.world = world


def _add_light(stage, name):
    light = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
    light.data.use_shadow = False
    stage.scene.collection.objects.link(light)
    return light


def _aim(light, camera, rig):
    (right, up, forward), energy = rig
    axes = camera.matrix_world.to_3x3()
    shines = (axes @ Vector((right, up, -forward))).normalized()  # A camera looks along its local -Z.
    light.rotation_euler = shines.to_track_quat("-Z", "Y").to_euler()
    light.data.energy = energy


def check_arguments(views, environment, size):
    unknown = [view for view in views if view not in capture.VIEWS]
    if unknown or not views:
        raise ValueError(f"Views must be out of {list(capture.VIEWS)}, not {unknown or views}")
    if environment not in ENVIRONMENTS:
        raise ValueError(f"--environment must be one of {list(ENVIRONMENTS)}, not '{environment}'")
    if size < 1:
        raise ValueError("The picture size must be positive")


@contextmanager
def photo_rig(shown, environment):
    """Yield (stage, frame) for an object as it stands now, in the review light.

    frame(view, size) points the camera and the two lights along a view; stage.render(path) takes the picture.
    """
    with capture.temporary_scene(shown, exclude=unseen_parts(shown)) as stage:
        stage.scene.eevee.taa_render_samples = RENDER_SAMPLES
        _world(stage.scene, environment)
        key, fill = _add_light(stage, "GameArtKey"), _add_light(stage, "GameArtFill")

        def frame(view, size):
            stage.frame(view, size)
            _aim(key, stage.camera, KEY_LIGHT)
            _aim(fill, stage.camera, FILL_LIGHT)

        yield stage, frame


def render_review(obj, views, output_dir, environment, size=DEFAULT_SIZE, sheet=False):
    """Render shaded pictures `<asset>_look_<view>.png` and return {"object", "environment", "files"}.

    With sheet the views are also tiled into `<asset>_look_sheet.png`, named under "sheet".
    """
    check_arguments(views, environment, size)
    # An asset shows its level 0; a LOD level that is named itself is shown alone, to judge that level.
    shown = obj if asset_root(obj) is not obj else asset_root(obj)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    files = []
    with photo_rig(shown, environment) as (stage, frame):
        for view in views:
            frame(view, size)
            path = output_dir / f"{shown.name}_look_{view}.png"
            stage.render(path)
            files.append(str(path))
    result = {"object": shown.name, "environment": environment, "files": files}
    if sheet:
        result["sheet"] = str(output_dir / f"{shown.name}_look_sheet.png")
        capture.write_sheet(files, result["sheet"], SHEET_COLUMNS)
    return result


def add_command(commands):
    """Register `look`: shaded review pictures of objects; the result is a JSON document per object."""
    parser = commands.add_parser("look", help="Render shaded review pictures of an asset in a fixed photo rig")
    cli.add_object_arguments(parser)
    parser.add_argument("--views", action="append", help=f"Comma list of {','.join(capture.VIEWS)}; default: all")
    parser.add_argument(
        "--environment", required=True, choices=ENVIRONMENTS,
        help="flat: even light, nothing to reflect; studio: a bright band at the horizon for metal and gloss",
    )
    parser.add_argument("--output-dir", required=True, type=cli.path_argument, help="Directory for the PNG files")
    parser.add_argument("--size", type=int, default=DEFAULT_SIZE, help="Edge length of a picture in pixels")
    parser.add_argument("--sheet", action="store_true", help="Also tile the views into one picture to read at once")
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_command)


def _run_command(args):
    views = [name for argument in args.views for name in argument.split(",") if name] if args.views else None
    results = [
        render_review(obj, views or list(capture.VIEWS), args.output_dir, args.environment, args.size, args.sheet)
        for obj in cli.select_objects(args)
    ]
    cli.write_result(results[0] if cli.single_object(args) else results, args.output)
    return 0
