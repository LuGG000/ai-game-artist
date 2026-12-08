"""Bake maps of mesh objects to image textures with Cycles.

Nothing here decides what a bake should look like. Size, samples, margin, maps, ray distances, packing and fill all
come from arguments or from the game's art profile (`bake` settings, see docs/settings.md); a value that is neither
given nor in the profile is an error. How each map is produced is documented in docs/bake.md.

Two modes: a self bake puts the object's own materials onto its UVs; a high-to-low bake projects one or more
high-poly objects onto a low-poly object that has the UVs.

The bake changes nothing it was not asked to: materials, selection, the active object, render settings, the Cycles
device preferences and the images of the file are restored or removed afterwards. Only `material_name` makes the
object use the baked textures.

Live Blender, also through the Blender MCP (a long bake belongs into a headless job, see docs/jobs.md):

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import bake
    options = bake.Options(...)
    bake.bake_target(bpy.data.objects["SM_Crate_01"], [], options)

Headless: `run.py -- bake`, see run.py and add_command below.
"""
import colorsys
import json
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import NamedTuple

import bpy
import numpy as np
from io_scene_gltf2.blender.com import material_helpers

from gameart import jobs
from gameart import profile as profiles
from gameart.blender import cli

SRGB = "sRGB"
NON_COLOR = "Non-Color"
GPU_DEVICE_TYPES = ("OPTIX", "CUDA")  # Tried in this order for device GPU.
ID_HUE_STEP = 0.6180339887498949  # Successive material slots get hues a golden-ratio step apart: always distinct.
DECIMALS = 4  # Timings are rounded to this many decimals.
CHANNELS = "rgba"


class Options(NamedTuple):
    """Everything one bake needs; the command resolves it from arguments and the profile."""

    textures_dir: Path
    size: int
    samples: int
    margin_pixels: int
    maps: tuple
    image_format: str
    device: str
    packing: dict  # pack name -> 3 or 4 entries, each a map id (with optional .r/.g/.b/.a) or a number
    fill: dict  # map id -> value of the texels no island covers
    uv_layer: str  # "" bakes onto the active UV layer
    cage_extrusion: float  # metres; high-to-low only
    max_ray_distance: float  # metres; high-to-low only
    cage: str  # name of the cage object, "" for none
    thickness_distance: float  # metres; only used by the thickness map
    material_name: str  # "" leaves the materials of the object untouched


class _Recipe(NamedTuple):
    bake_type: str
    colorspace: str
    materials: object  # None, or a function (options) -> (slot index, original material) -> temporary material
    margin: bool = True  # False bakes without a margin, so the image shows exactly the texels the islands cover


class _Output(NamedTuple):
    image: object
    path: Path
    maps: list
    channels: object  # None for a single map, else the entry of every channel


# --- Temporary materials -----------------------------------------------------------------------------------------


def _emission_material(name, source):
    """A material that only emits `source`: an RGB tuple, or a function (nodes, links) -> socket."""
    material = bpy.data.materials.new(name)
    tree = material.node_tree
    tree.nodes.clear()
    emission = tree.nodes.new("ShaderNodeEmission")
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    if callable(source):
        tree.links.new(source(tree.nodes, tree.links), emission.inputs["Color"])
    else:
        emission.inputs["Color"].default_value = (*source, 1.0)
    return material


def slot_color(index):
    """The colour of a material slot in the material_id map, derived from the slot index only."""
    return colorsys.hsv_to_rgb((index * ID_HUE_STEP) % 1.0, 1.0, 1.0)


def _material_id_materials(_options):
    return lambda index, _original: _emission_material(f"gameart_id_{index}", slot_color(index))


def _coverage_materials(_options):
    return lambda _index, _original: _emission_material("gameart_coverage", (1.0, 1.0, 1.0))


def _curvature_materials(_options):
    def pointiness(nodes, _links):
        return nodes.new("ShaderNodeNewGeometry").outputs["Pointiness"]

    return lambda _index, _original: _emission_material("gameart_curvature", pointiness)


def _thickness_materials(options):
    def inside_occlusion(nodes, _links):
        occlusion = nodes.new("ShaderNodeAmbientOcclusion")
        occlusion.inside = True
        occlusion.only_local = True
        occlusion.inputs["Distance"].default_value = options.thickness_distance / _unit_scale()
        return occlusion.outputs["AO"]

    return lambda _index, _original: _emission_material("gameart_thickness", inside_occlusion)


def _principled_materials(socket_name):
    """Recipe materials that emit the value of one input of the Principled BSDF of each original material."""
    return lambda _options: lambda _index, original: _principled_input_material(original, socket_name)


def _principled_input_material(original, socket_name):
    """A copy of the material whose surface emits the given input of its Principled BSDF, linked or not."""
    tree = original.node_tree
    nodes = tree.nodes if tree else []
    output = next((n for n in nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
    surface = output.inputs["Surface"].links[0].from_node if output and output.inputs["Surface"].links else None
    principled = surface if surface and surface.type == "BSDF_PRINCIPLED" else next(
        (n for n in nodes if n.type == "BSDF_PRINCIPLED"), None
    )
    if output is None or principled is None:
        raise ValueError(
            f"Material '{original.name}' has no Principled BSDF on its output; '{socket_name}' cannot be baked"
        )

    material = original.copy()
    tree = material.node_tree
    source = tree.nodes[principled.name].inputs[socket_name]
    emission = tree.nodes.new("ShaderNodeEmission")
    if source.links:
        tree.links.new(source.links[0].from_socket, emission.inputs["Color"])
    elif source.type == "RGBA":
        emission.inputs["Color"].default_value = source.default_value
    else:
        emission.inputs["Color"].default_value = (source.default_value,) * 3 + (1.0,)
    tree.links.new(emission.outputs["Emission"], tree.nodes[output.name].inputs["Surface"])
    return material


RECIPES = {
    "base_color": _Recipe("EMIT", SRGB, _principled_materials("Base Color")),
    "normal": _Recipe("NORMAL", NON_COLOR, None),
    "roughness": _Recipe("ROUGHNESS", NON_COLOR, None),
    "ao": _Recipe("AO", NON_COLOR, None),
    "emission": _Recipe("EMIT", SRGB, None),
    "metallic": _Recipe("EMIT", NON_COLOR, _principled_materials("Metallic")),
    "curvature": _Recipe("EMIT", NON_COLOR, _curvature_materials),
    "thickness": _Recipe("EMIT", NON_COLOR, _thickness_materials),
    "material_id": _Recipe("EMIT", NON_COLOR, _material_id_materials),
    "coverage": _Recipe("EMIT", NON_COLOR, _coverage_materials, margin=False),
}
MAP_IDS = tuple(RECIPES)


def _unit_scale():
    return bpy.context.scene.unit_settings.scale_length


@contextmanager
def _replaced_materials(objects, factory):
    """Swap the material of every slot for factory(slot index, material) while the block runs."""
    swapped = []
    try:
        for obj in objects:
            for slot in obj.material_slots:
                original = slot.material
                temporary = factory(slot.slot_index, original)
                swapped.append((slot, original, temporary))
                slot.material = temporary
        yield
    finally:
        for slot, original, temporary in reversed(swapped):
            slot.material = original
            bpy.data.materials.remove(temporary)


@contextmanager
def _filled_slots(obj):
    """Give an object without materials, or with empty slots, a plain material for the time of the bake."""
    placeholder = bpy.data.materials.new("gameart_placeholder")
    empty = [slot for slot in obj.material_slots if slot.material is None]
    appended = not obj.material_slots
    if appended:
        obj.data.materials.append(placeholder)
    for slot in empty:
        slot.material = placeholder
    try:
        yield
    finally:
        if appended:
            obj.data.materials.clear()
        for slot in empty:
            slot.material = None
        bpy.data.materials.remove(placeholder)


@contextmanager
def _image_target(obj, image):
    """Add an active Image Texture node that holds the image to every material of the object."""
    added = []
    try:
        for material in {slot.material.name: slot.material for slot in obj.material_slots}.values():
            nodes = material.node_tree.nodes
            node = nodes.new("ShaderNodeTexImage")
            node.image = image
            added.append((nodes, node, nodes.active))
            nodes.active = node
        yield
    finally:
        for nodes, node, previous_active in reversed(added):
            nodes.remove(node)
            nodes.active = previous_active


# --- Baking ------------------------------------------------------------------------------------------------------


def _new_image(name, size, colorspace, fill):
    image = bpy.data.images.new(name, width=size, height=size, alpha=False)
    image.colorspace_settings.name = colorspace
    if fill is not None:
        image.generated_color = fill
    return image


def _select(target, sources):
    view_layer = bpy.context.view_layer
    for obj in view_layer.objects:
        obj.select_set(False)
    for obj in (*sources, target):
        obj.select_set(True)
        if not obj.select_get():
            raise ValueError(f"Object '{obj.name}' cannot be selected; it is hidden or not in the view layer")
    view_layer.objects.active = target


def _bake_map(target, sources, options, map_id):
    recipe = RECIPES[map_id]
    fill = options.fill.get(map_id)
    image = _new_image(f"{target.name}_{map_id}", options.size, recipe.colorspace, fill)
    arguments = {
        "type": recipe.bake_type, "margin": options.margin_pixels if recipe.margin else 0, "margin_type": "EXTEND",
        "use_clear": False,
        "use_selected_to_active": bool(sources), "uv_layer": options.uv_layer, "normal_space": "TANGENT",
    }
    if sources:
        arguments["cage_extrusion"] = options.cage_extrusion / _unit_scale()
        arguments["max_ray_distance"] = options.max_ray_distance / _unit_scale()
        if options.cage:
            arguments.update(use_cage=True, cage_object=options.cage)

    with ExitStack() as swaps:
        if recipe.materials:
            swaps.enter_context(_replaced_materials(sources or [target], recipe.materials(options)))
        swaps.enter_context(_image_target(target, image))
        _select(target, sources)
        try:
            bpy.ops.object.bake(**arguments)
        except RuntimeError as error:
            raise ValueError(f"Cycles could not bake '{map_id}' of '{target.name}': {str(error).strip()}") from error
    return image


def _enable_gpu(restore):
    """Select the first usable GPU device type; None when there is none. The preferences are restored later."""
    preferences = bpy.context.preferences.addons["cycles"].preferences
    restore.callback(setattr, preferences, "compute_device_type", preferences.compute_device_type)
    for device_type in GPU_DEVICE_TYPES:
        try:
            preferences.compute_device_type = device_type
        except TypeError:
            continue
        preferences.refresh_devices()
        if any(device.type == device_type for device in preferences.devices):
            for device in preferences.devices:
                restore.callback(setattr, device, "use", device.use)
                device.use = device.type == device_type
            return device_type
    return None


def _preserve(restore, owner, *names):
    for name in names:
        restore.callback(setattr, owner, name, getattr(owner, name))


def _configure_cycles(scene, options, restore):
    """Set up Cycles for the bake; returns the device that is used and a note when it is not the requested one."""
    _preserve(restore, scene.render, "engine")
    _preserve(restore, scene.cycles, "samples", "device", "use_denoising")
    try:
        scene.render.engine = "CYCLES"
    except TypeError as error:
        raise ValueError(f"Cycles is not available in this Blender: {error}") from error
    scene.cycles.samples = options.samples
    scene.cycles.use_denoising = False
    gpu = _enable_gpu(restore) if options.device == "GPU" else None
    scene.cycles.device = "GPU" if gpu else "CPU"
    note = None
    if options.device == "GPU" and not gpu:
        note = f"GPU requested but no {' or '.join(GPU_DEVICE_TYPES)} device found; baked on the CPU"
    return gpu or "CPU", note


def _preserve_selection(restore, view_layer):
    selected = [obj for obj in view_layer.objects if obj.select_get()]
    active = view_layer.objects.active

    def reselect():
        for obj in view_layer.objects:
            obj.select_set(obj in selected)
        view_layer.objects.active = active

    restore.callback(reselect)


# --- Writing -----------------------------------------------------------------------------------------------------


def _channel(image, index):
    pixels = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return pixels.reshape(-1, 4)[:, index]


def channel_entry(entry):
    """(map id, channel index) of a packing entry, or (None, constant) for a number."""
    if isinstance(entry, str):
        map_id, _, channel = entry.partition(".")
        if channel and channel not in CHANNELS:
            raise ValueError(f"bake.packing entry '{entry}' must end in one of .r .g .b .a or have no channel")
        return map_id, CHANNELS.index(channel) if channel else 0
    if isinstance(entry, bool) or not isinstance(entry, (int, float)):
        raise ValueError(f"bake.packing entry {entry!r} must be a map id or a number")
    return None, float(entry)


def pack_maps(name, size, entries, baked):
    """A Non-Color image with one map or constant per channel."""
    image = bpy.data.images.new(name, width=size, height=size, alpha=len(entries) == 4)
    image.colorspace_settings.name = NON_COLOR
    pixels = np.ones((size * size, 4), dtype=np.float32)
    for index, entry in enumerate(entries):
        map_id, channel = channel_entry(entry)
        pixels[:, index] = channel if map_id is None else _channel(baked[map_id], channel)
    image.pixels.foreach_set(pixels.ravel())
    return image


def _save_image(image, path, image_format):
    image.filepath_raw = str(path)
    image.file_format = image_format
    image.save()


def _write_images(scene, target, options, baked):
    """Save the baked maps and the packed images; a map that goes into a pack is not saved on its own."""
    options.textures_dir.mkdir(parents=True, exist_ok=True)
    extension = _extension(scene, options.image_format)
    packed = {channel_entry(entry)[0] for entries in options.packing.values() for entry in entries}
    outputs = []
    for map_id in options.maps:
        if map_id not in packed:
            image = baked[map_id]
            outputs.append(_Output(image, options.textures_dir / f"{target.name}_{map_id}{extension}", [map_id], None))
    for name, entries in options.packing.items():
        image = pack_maps(f"{target.name}_{name}", options.size, entries, baked)
        maps = list(dict.fromkeys(map_id for map_id, _ in map(channel_entry, entries) if map_id))
        outputs.append(_Output(image, options.textures_dir / f"{image.name}{extension}", maps, list(entries)))
    for output in outputs:
        _save_image(output.image, output.path, options.image_format)
    return outputs


def _extension(scene, image_format):
    previous = scene.render.image_settings.file_format
    scene.render.image_settings.file_format = image_format
    try:
        return scene.render.file_extension
    finally:
        scene.render.image_settings.file_format = previous


def _describe(output, options):
    image = output.image
    return {
        "path": str(output.path),
        "width": image.size[0],
        "height": image.size[1],
        "colorspace": image.colorspace_settings.name,
        "format": options.image_format,
        "maps": output.maps,
        "channels": None if output.channels is None else dict(zip(CHANNELS, output.channels)),
    }


# --- Baked material ----------------------------------------------------------------------------------------------


def _gltf_output_group():
    """The node group the glTF add-on reads the occlusion texture from.

    The add-on builds it, so that its importer finds every socket it expects when it meets the group again.
    """
    name = material_helpers.get_gltf_node_name()
    return bpy.data.node_groups.get(name) or material_helpers.create_settings_group(name)


def build_baked_material(name, outputs):
    """A material that uses the baked images, wired the way the glTF exporter reads them.

    base_color, normal and emission use their whole image; roughness, metallic and ao are read from the channel they
    were written to, ao through the `glTF Material Output` group. Other maps have no place in a glTF material.
    Returns the material and the maps it could not use.
    """
    material = bpy.data.materials.new(name)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    principled = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    whole, channel = {}, {}
    for output in outputs:
        if output.channels is None:
            whole[output.maps[0]] = output.image
            channel.setdefault(output.maps[0], (output.image, 0))
        else:
            for index, entry in enumerate(output.channels):
                map_id = channel_entry(entry)[0]
                if map_id is not None:
                    channel.setdefault(map_id, (output.image, index))

    def image_node(image):
        node = nodes.new("ShaderNodeTexImage")
        node.image = image
        return node

    wired = set()
    for map_id, socket_name in (("base_color", "Base Color"), ("emission", "Emission Color")):
        if map_id in whole:
            links.new(image_node(whole[map_id]).outputs["Color"], principled.inputs[socket_name])
            wired.add(map_id)
    if "emission" in wired:
        principled.inputs["Emission Strength"].default_value = 1.0
    if "normal" in whole:
        normal_map = nodes.new("ShaderNodeNormalMap")
        links.new(image_node(whole["normal"]).outputs["Color"], normal_map.inputs["Color"])
        links.new(normal_map.outputs["Normal"], principled.inputs["Normal"])
        wired.add("normal")

    separated = {}
    for map_id in ("roughness", "metallic", "ao"):
        if map_id not in channel:
            continue
        image, index = channel[map_id]
        if image not in separated:
            separated[image] = nodes.new("ShaderNodeSeparateColor")
            links.new(image_node(image).outputs["Color"], separated[image].inputs[0])
        source = separated[image].outputs[index]
        if map_id == "ao":
            occlusion = nodes.new("ShaderNodeGroup")
            occlusion.node_tree = _gltf_output_group()
            links.new(source, occlusion.inputs["Occlusion"])
        else:
            links.new(source, principled.inputs[map_id.capitalize()])
        wired.add(map_id)
    return material, sorted((set(whole) | set(channel)) - wired)


def _assign_material(target, material):
    target.data.materials.clear()
    target.data.materials.append(material)
    target.data.polygons.foreach_set("material_index", np.zeros(len(target.data.polygons), dtype=np.int32))


# --- Entry points ------------------------------------------------------------------------------------------------


def bake_target(target, sources, options, on_map=None):
    """Bake the maps of one object and return the result document.

    `sources` are the high-poly objects of a high-to-low bake, empty for a self bake. `on_map(map_id)` is called
    before each map. Images are written to options.textures_dir. The object keeps its materials unless
    options.material_name is set; then it gets the baked material, whose images stay in the file.
    """
    scene = bpy.context.scene
    started = time.perf_counter()
    images_before = set(bpy.data.images)
    kept = set()
    try:
        with ExitStack() as restore:
            _preserve_selection(restore, bpy.context.view_layer)
            device, note = _configure_cycles(scene, options, restore)
            baked, durations = {}, {}
            with ExitStack() as slots:
                for obj in (target, *sources):
                    slots.enter_context(_filled_slots(obj))
                for map_id in options.maps:
                    if on_map:
                        on_map(map_id)
                    map_started = time.perf_counter()
                    baked[map_id] = _bake_map(target, sources, options, map_id)
                    durations[map_id] = round(time.perf_counter() - map_started, DECIMALS)
                material_ids = _material_ids(sources or [target]) if "material_id" in options.maps else None
            write_started = time.perf_counter()
            outputs = _write_images(scene, target, options, baked)
            result = {
                "object": target.name,
                "mode": "high_to_low" if sources else "self",
                "high": [obj.name for obj in sources],
                "device": device,
                "device_note": note,
                "size": options.size,
                "samples": options.samples,
                "images": [_describe(output, options) for output in outputs],
                "material": None,
                "maps_not_in_material": [],
                "material_ids": material_ids,
            }
            write_duration = round(time.perf_counter() - write_started, DECIMALS)

            if options.material_name:
                material, result["maps_not_in_material"] = build_baked_material(options.material_name, outputs)
                result["material"] = material.name
                _assign_material(target, material)
                kept = {output.image for output in outputs}
    finally:
        for image in set(bpy.data.images) - images_before - kept:
            bpy.data.images.remove(image)

    result["timings"] = {
        "maps": durations, "write": write_duration, "total": round(time.perf_counter() - started, DECIMALS),
    }
    return result


def _material_ids(objects):
    return [
        {
            "object": obj.name, "slot": slot.slot_index, "material": slot.material.name if slot.material else None,
            "color": [round(value * 255) for value in slot_color(slot.slot_index)],
        }
        for obj in objects
        for slot in obj.material_slots
    ]


# --- Command -----------------------------------------------------------------------------------------------------


def _text_list(value):
    return [part.strip() for part in value.split(",")] if isinstance(value, str) else list(value)


def _json_object(value, key):
    """A JSON object given as an argument (text) or a setting (already parsed); None gives an empty one."""
    parsed = json.loads(value) if isinstance(value, str) else value
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        raise ValueError(f"bake.{key} must be a JSON object")
    return parsed


class _Progress:
    """Reports maps done / maps total to the job runner; a no-op outside a job."""

    def __init__(self, total, label):
        self.total, self.done, self.label = total, 0, label

    def step(self, target, map_id):
        jobs.report_progress(self.done / self.total, f"{target}: {map_id}" if self.label else map_id)
        self.done += 1

    def finish(self):
        jobs.report_progress(1.0, "done")


def _mesh(name):
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise ValueError(f"No object named '{name}' in the file")
    if obj.type != "MESH":
        raise ValueError(f"Object '{name}' is not a mesh")
    return obj


def _high_name(low_name, suffixes):
    if len(suffixes) != 2 or not all(suffixes):
        raise ValueError("bake.pair_suffixes needs two non-empty suffixes: the high one, then the low one")
    high_suffix, low_suffix = suffixes
    if not low_name.endswith(low_suffix):
        raise ValueError(f"Object '{low_name}' does not end with the low suffix '{low_suffix}'")
    return low_name[: -len(low_suffix)] + high_suffix


def _optional(args, settings, name):
    value = getattr(args, name)
    return value if value is not None else settings.get("bake", {}).get(name)


def _required(args, settings, name):
    value = getattr(args, name)
    return value if value is not None else profiles.require_setting(settings, "bake", name)


def _plan(args):
    """The bakes to run: [(target, sources, settings)]."""
    if not args.low:
        if args.high or args.cage or args.pair_suffixes:
            raise ValueError("--high, --cage and --pair-suffixes need --low")
        return [(obj, [], cli.load_settings(args, obj.name)) for obj in cli.select_objects(args)]
    if args.object or args.all_meshes:
        raise ValueError("--low cannot be combined with --object or --all-meshes")
    if (args.high or args.cage) and len(args.low) != 1:
        raise ValueError("--high and --cage need exactly one --low")
    plan = []
    for low_name in args.low:
        settings = cli.load_settings(args, low_name)
        high_names = _text_list(args.high) if args.high else [
            _high_name(low_name, _text_list(_required(args, settings, "pair_suffixes")))
        ]
        plan.append((_mesh(low_name), [_mesh(name) for name in high_names], settings))
    return plan


def resolve_options(args, settings, target, sources):
    """The Options of one bake from the argument namespace of the bake command and the resolved settings."""
    maps = list(dict.fromkeys(_text_list(_required(args, settings, "maps"))))
    fill = _json_object(_optional(args, settings, "fill"), "fill")
    options = Options(
        textures_dir=Path(args.textures_dir),
        size=int(_required(args, settings, "size")),
        samples=int(_required(args, settings, "samples")),
        margin_pixels=int(_required(args, settings, "margin_pixels")),
        maps=tuple(maps),
        image_format=_required(args, settings, "image_format"),
        device=_required(args, settings, "device"),
        packing=_json_object(_optional(args, settings, "packing"), "packing"),
        fill={map_id: _fill(map_id, value) for map_id, value in fill.items()},
        uv_layer=_optional(args, settings, "uv_layer") or "",
        cage_extrusion=float(_required(args, settings, "cage_extrusion")) if sources else 0.0,
        max_ray_distance=float(_required(args, settings, "max_ray_distance")) if sources else 0.0,
        cage=args.cage or "",
        thickness_distance=float(_required(args, settings, "thickness_distance")) if "thickness" in maps else 0.0,
        material_name=args.material_name or "",
    )
    _validate(options, target, sources)
    return options


def _fill(map_id, value):
    if map_id not in MAP_IDS:
        raise ValueError(f"bake.fill names '{map_id}', which is not a map; maps are {list(MAP_IDS)}")
    if map_id == "coverage":
        raise ValueError("bake.fill names 'coverage', which is black where no island is; it cannot be filled")
    values = [value] if isinstance(value, (int, float)) else list(value)
    if len(values) == 1:
        values = values * 3
    if len(values) not in (3, 4) or not all(isinstance(v, (int, float)) for v in values):
        raise ValueError(f"bake.fill for '{map_id}' must be a number or a list of 3 or 4 numbers")
    return tuple(values) if len(values) == 4 else (*values, 1.0)


def _validate(options, target, sources):
    unknown = [map_id for map_id in options.maps if map_id not in MAP_IDS]
    if unknown or not options.maps:
        raise ValueError(f"bake.maps must list maps from {list(MAP_IDS)}; got {list(options.maps)}")
    if options.size < 1 or options.samples < 1 or options.margin_pixels < 0:
        raise ValueError("bake.size and bake.samples must be at least 1 and bake.margin_pixels at least 0")
    formats = [item.identifier for item in bpy.types.ImageFormatSettings.bl_rna.properties["file_format"].enum_items]
    if options.image_format not in formats:
        raise ValueError(f"bake.image_format must be one of {formats}; got '{options.image_format}'")
    devices = [item.identifier for item in bpy.context.scene.cycles.bl_rna.properties["device"].enum_items]
    if options.device not in devices:
        raise ValueError(f"bake.device must be one of {devices}; got '{options.device}'")
    for pack_name, entries in options.packing.items():
        if not pack_name or Path(pack_name).name != pack_name:
            raise ValueError(f"bake.packing name '{pack_name}' must be usable in a file name")
        if len(entries) not in (3, 4):
            raise ValueError(f"bake.packing '{pack_name}' needs 3 or 4 entries (R, G, B, optional A)")
        for entry in entries:
            map_id = channel_entry(entry)[0]
            if map_id is not None and map_id not in options.maps:
                raise ValueError(f"bake.packing '{pack_name}' uses '{map_id}', which is not one of bake.maps")
    if min(options.cage_extrusion, options.max_ray_distance, options.thickness_distance) < 0:
        raise ValueError("bake.cage_extrusion, bake.max_ray_distance and bake.thickness_distance cannot be negative")
    if options.cage and options.cage not in bpy.data.objects:
        raise ValueError(f"No cage object named '{options.cage}' in the file")
    if not target.data.uv_layers:
        raise ValueError(f"Object '{target.name}' has no UV layer to bake onto")
    if options.uv_layer and options.uv_layer not in target.data.uv_layers:
        raise ValueError(f"Object '{target.name}' has no UV layer '{options.uv_layer}'")


def add_command(commands):
    """Register `bake`: self bakes of --object / --all-meshes or high-to-low bakes onto --low."""
    parser = commands.add_parser(
        "bake", help="Bake maps to textures: the object onto itself, or --high objects onto a --low object"
    )
    cli.add_object_arguments(parser)
    cli.add_profile_arguments(parser)
    parser.add_argument("--low", action="append", help="High-to-low: the low-poly object that is baked onto")
    parser.add_argument("--high", help="High-to-low: high-poly object names, comma separated (one --low)")
    parser.add_argument("--cage", help="High-to-low: object that defines where the rays start (one --low)")
    parser.add_argument("--pair-suffixes", help="High-to-low: HIGH,LOW suffixes that name the high of a --low object")
    parser.add_argument("--maps", help=f"Comma separated maps: {', '.join(MAP_IDS)} [bake.maps]")
    parser.add_argument("--size", type=int, help="Texture edge in pixels [bake.size]")
    parser.add_argument("--samples", type=int, help="Cycles samples [bake.samples]")
    parser.add_argument("--margin-pixels", type=int, help="Margin around islands in pixels [bake.margin_pixels]")
    parser.add_argument("--packing", help='JSON: {"orm": ["ao", "roughness", "metallic"]} [bake.packing]')
    parser.add_argument("--fill", help='JSON: {"normal": [0.5, 0.5, 1.0]}, texels no island covers [bake.fill]')
    parser.add_argument("--uv-layer", help="UV layer to bake onto; default: the active one [bake.uv_layer]")
    parser.add_argument("--image-format", help="Blender image format id, e.g. PNG [bake.image_format]")
    parser.add_argument("--device", help="GPU or CPU [bake.device]")
    parser.add_argument("--cage-extrusion", type=float, help="Metres [bake.cage_extrusion]")
    parser.add_argument("--max-ray-distance", type=float, help="Metres [bake.max_ray_distance]")
    parser.add_argument("--thickness-distance", type=float, help="Metres [bake.thickness_distance]")
    parser.add_argument(
        "--textures-dir", required=True, type=cli.path_argument, help="Directory the images are written to"
    )
    parser.add_argument("--material-name", help="Build a baked material with this name and assign it to the object")
    parser.add_argument("--save", type=cli.path_argument, help="Save the .blend file here when all bakes are done")
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_command)


def _run_command(args):
    plan = _plan(args)
    if args.material_name and len(plan) != 1:
        raise ValueError("--material-name needs exactly one object to bake")
    if args.material_name and args.material_name in bpy.data.materials:
        raise ValueError(
            f"A material named '{args.material_name}' exists already; pick another --material-name or remove "
            "the old material"
        )
    resolved = [
        (target, sources, resolve_options(args, settings, target, sources)) for target, sources, settings in plan
    ]
    progress = _Progress(sum(len(options.maps) for _, _, options in resolved), len(resolved) > 1)
    results = [
        bake_target(target, sources, options, lambda map_id, name=target.name: progress.step(name, map_id))
        for target, sources, options in resolved
    ]
    progress.finish()
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=args.save)
    cli.write_result(results[0] if len(results) == 1 else results, args.output)
    return 0
