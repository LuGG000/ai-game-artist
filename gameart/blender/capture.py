"""Render and image helpers shared by diagnostics.py and reference.py.

A picture is a real render of evaluated copies of an object and its child meshes in a temporary scene, with
orthographic cameras on fixed views. It works the same in a live Blender and headless (`blender --background`),
because it needs no viewport. Everything that is created is removed again, so the scene the caller works in
(objects, selection, active object, render settings, world, materials, images) is left as it was.

The constants below are capture precision, not asset rules.

Image arrays are (height, width, channels) with row 0 at the bottom, the order Blender stores pixels in.
"""
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

import bpy
import numpy as np
from mathutils import Matrix, Vector

RENDER_ENGINE = "BLENDER_EEVEE"
ANTIALIASING_SAMPLES = 16  # Render samples per pixel; smooths edges and lines.
FRAMING_MARGIN = 0.08  # Free border around the object, as a fraction of its larger projected side.
BACKGROUND = (48, 48, 52)  # Default sRGB background of a render.

# Name -> (direction the camera looks along, up direction). The image's right side is direction x up.
VIEWS = {
    "front": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "back": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "left": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "right": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "top": ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    "three_quarter": ((-0.6, 0.6, -0.45), (0.0, 0.0, 1.0)),
}
AXIS_VIEWS = ("front", "back", "left", "right", "top")  # The views whose image is a flat projection.

# Data-blocks a stage can create, in an order that lets each one be removed after the ones that use it.
_DATA_COLLECTIONS = ("scenes", "objects", "meshes", "cameras", "lights", "materials", "images", "worlds")


class Part(NamedTuple):
    """An evaluated copy of one mesh object of the stage."""

    object: bpy.types.Object
    mesh: bpy.types.Mesh
    points: np.ndarray  # (V, 3) world-space position of every vertex, in Blender units


def srgb_to_linear(rgb):
    """Convert an sRGB colour with 0..255 channels to the linear 0..1 values shader sockets take."""
    value = np.asarray(rgb, np.float64) / 255.0
    return np.where(value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(linear):
    """Convert linear 0..1 values to sRGB-encoded values with 0..255 channels, the inverse of srgb_to_linear."""
    value = np.asarray(linear, np.float64)
    encoded = np.where(value <= 0.0031308, value * 12.92, 1.055 * np.maximum(value, 0.0) ** (1 / 2.4) - 0.055)
    return encoded * 255.0


def read_array(collection, attribute, dtype, width=1):
    """Read one property of every element of a Blender collection as a numpy array."""
    values = np.empty(len(collection) * width, dtype)
    collection.foreach_get(attribute, values)
    return values.reshape(-1, width) if width > 1 else values


def socket(sockets, identifier):
    return next(candidate for candidate in sockets if candidate.identifier == identifier)


def emission_material(name, build_colour):
    """A material that shows the colour socket build_colour(node_tree) returns, independent of lights."""
    material = bpy.data.materials.new(name)
    tree = material.node_tree
    tree.nodes.clear()
    emission = tree.nodes.new("ShaderNodeEmission")
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    tree.links.new(build_colour(tree), emission.inputs["Color"])
    return material


def constant_colour(tree, rgb):
    """A colour socket with a fixed sRGB colour."""
    node = tree.nodes.new("ShaderNodeRGB")
    node.outputs["Color"].default_value = (*srgb_to_linear(rgb), 1.0)
    return node.outputs["Color"]


def flat_material(name, rgb):
    """A material that shows one sRGB colour exactly."""
    return emission_material(name, lambda tree: constant_colour(tree, rgb))


def load_image(path, name):
    """Load an image file as a data-block with this name."""
    if not Path(path).is_file():
        raise ValueError(f"Image '{path}' does not exist")
    image = bpy.data.images.load(str(path), check_existing=False)
    image.name = name
    return image


class ImageFile(NamedTuple):
    pixels: np.ndarray  # (H, W, 4) float32, the stored values
    colorspace: str  # The colour space Blender assigns to the file on loading
    channels: int  # Channels the file stores: 1 grey, 2 grey and alpha, 3 RGB, 4 RGBA


def read_image_file(path):
    """Read an image file as float RGBA with the stored values, without colour management, and describe the file.

    Blender converts the stored values of an sRGB image to linear on loading; Non-Color gives them as stored, for
    8-bit and 16-bit files alike. Grey files come as equal colour channels and an alpha of 1; the number of channels
    is that of the file: Blender's pixel depth is 8 (32 for a float buffer) bits per stored channel.
    """
    image = load_image(path, "capture")
    try:
        colorspace = image.colorspace_settings.name
        channels = image.depth // (32 if image.is_float else 8)
        image.colorspace_settings.name = "Non-Color"
        image.alpha_mode = "STRAIGHT"
        width, height = image.size
        pixels = np.empty(width * height * 4, np.float32)
        image.pixels.foreach_get(pixels)
        return ImageFile(pixels.reshape(height, width, 4), colorspace, channels)
    finally:
        bpy.data.images.remove(image)


def read_image(path):
    """Read an image file as float RGBA with the stored values, without colour management."""
    return read_image_file(path).pixels


def write_png(path, rgba):
    """Write a (height, width, 4) uint8 array as PNG."""
    height, width = rgba.shape[:2]
    image = bpy.data.images.new("capture", width, height, alpha=True)
    try:
        image.pixels.foreach_set((rgba.astype(np.float32) / 255.0).ravel())
        image.filepath_raw = str(path)
        image.file_format = "PNG"
        image.save()
    finally:
        bpy.data.images.remove(image)


def write_sheet(files, path, columns):
    """Tile equally sized PNG files into one PNG, row by row from the top left; unused cells stay transparent.

    One picture of six views costs an agent far fewer tokens to read than six pictures.
    """
    if columns < 1:
        raise ValueError("A sheet needs at least 1 column")
    tiles = [read_image(file) for file in files]
    if not tiles or any(tile.shape != tiles[0].shape for tile in tiles):
        raise ValueError("A sheet needs at least one picture, and all pictures must have the same size")
    blank = np.zeros_like(tiles[0])
    rows = [
        np.concatenate(tiles[start:start + columns] + [blank] * (start + columns - len(tiles)), axis=1)
        for start in range(0, len(tiles), columns)
    ]
    # Row 0 of an image array is the bottom, so the first row of tiles goes last.
    write_png(path, (np.concatenate(rows[::-1], axis=0) * 255.0).round().astype(np.uint8))


def render_to_array(stage):
    """Render the current view of a stage and return it as a (height, width, 4) float array."""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "render.png"
        stage.render(path)
        return read_image(path)


class Stage:
    """A temporary scene that shows evaluated copies of an object and its child meshes."""

    def __init__(self, obj, transparent=False, exclude=()):
        left_out = {part for excluded in exclude for part in (excluded, *excluded.children_recursive)}
        mesh_objects = [
            part for part in (obj, *obj.children_recursive) if part.type == "MESH" and part not in left_out
        ]
        if not mesh_objects:
            raise ValueError(f"Object '{obj.name}' has no mesh geometry")

        self.scene = bpy.data.scenes.new("GameArtStage")
        self._configure(self.scene, transparent)
        self.camera = bpy.data.objects.new("GameArtCamera", bpy.data.cameras.new("GameArtCamera"))
        self.camera.data.type = "ORTHO"
        self.scene.collection.objects.link(self.camera)
        self.scene.camera = self.camera

        depsgraph = bpy.context.evaluated_depsgraph_get()
        self.parts = [self._copy(mesh_object, depsgraph) for mesh_object in mesh_objects]
        self.points = np.concatenate([part.points for part in self.parts])
        self._overlays = []

    @staticmethod
    def _configure(scene, transparent):
        scene.render.engine = RENDER_ENGINE
        scene.eevee.taa_render_samples = ANTIALIASING_SAMPLES
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = transparent
        scene.render.dither_intensity = 0.0
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGBA" if transparent else "RGB"
        world = bpy.data.worlds.new("GameArtWorld")
        next(node for node in world.node_tree.nodes if node.type == "BACKGROUND").inputs["Color"].default_value = (
            *srgb_to_linear(BACKGROUND), 1.0
        )
        scene.world = world

    def _copy(self, mesh_object, depsgraph):
        mesh = bpy.data.meshes.new_from_object(
            mesh_object.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph
        )
        copy = bpy.data.objects.new(mesh_object.name, mesh)
        copy.matrix_world = mesh_object.matrix_world
        self.scene.collection.objects.link(copy)
        matrix = np.array(mesh_object.matrix_world)
        points = read_array(mesh.vertices, "co", np.float64, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        return Part(copy, mesh, points)

    def show(self, material):
        """Give every part this one material."""
        for part in self.parts:
            part.mesh.materials.clear()
            part.mesh.materials.append(material)
            part.mesh.polygons.foreach_set("material_index", np.zeros(len(part.mesh.polygons), np.int32))

    def add_overlay(self, mesh, material):
        """Add a mesh given in world space, for example lines, until clear_overlays is called."""
        mesh.materials.append(material)
        overlay = bpy.data.objects.new(mesh.name, mesh)
        self.scene.collection.objects.link(overlay)
        self._overlays.append(overlay)

    def clear_overlays(self):
        for overlay in self._overlays:
            mesh = overlay.data
            bpy.data.objects.remove(overlay)
            bpy.data.meshes.remove(mesh)
        self._overlays = []

    def frame(self, view, size, fit_aspect=False):
        """Point the camera at the object along a view and size the image; return the world size of a pixel.

        The projection is orthographic and the camera is centred on the projected bounds, which get a free
        border of FRAMING_MARGIN. The image is size x size, or with fit_aspect as large as the projected
        bounds with size as the longer side.
        """
        forward, up = (Vector(vector) for vector in VIEWS[view])
        forward.normalize()
        right = forward.cross(up).normalized()
        up = right.cross(forward)
        self.forward = np.array(forward)
        axes = np.array([right, up, forward])
        projected = self.points @ axes.T
        low, high = projected.min(axis=0), projected.max(axis=0)
        width, height = high[:2] - low[:2]
        longer = max(width, height, np.finfo(np.float32).eps)

        camera_axes = Matrix([right, up, -forward]).transposed().to_4x4()
        centre = axes.T @ ((low + high) / 2)
        distance = np.linalg.norm(high - low)
        camera_axes.translation = Vector(centre) - forward * distance
        self.camera.matrix_world = camera_axes
        self.camera.data.ortho_scale = longer * (1.0 + FRAMING_MARGIN)
        self.camera.data.clip_start = distance * 0.01
        self.camera.data.clip_end = distance * 3.0

        render = self.scene.render
        render.resolution_x = render.resolution_y = size
        if fit_aspect:
            render.resolution_x = max(1, round(size * width / longer))
            render.resolution_y = max(1, round(size * height / longer))
        return self.camera.data.ortho_scale / size

    def render(self, path):
        """Render the current view to a PNG file."""
        self.scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True, scene=self.scene.name)


def object_bounds(obj):
    """The world-space (low, high) corners of the bounds of an object and its child meshes, in Blender units."""
    with temporary_scene(obj) as stage:
        return stage.points.min(axis=0), stage.points.max(axis=0)


@contextmanager
def temporary_scene(obj, transparent=False, exclude=()):
    """Yield a Stage for an object and remove every data-block it created when the block ends.

    exclude: objects below obj that are left out together with their children.
    """
    before = {name: set(getattr(bpy.data, name).keys()) for name in _DATA_COLLECTIONS}
    try:
        yield Stage(obj, transparent, exclude)
    finally:
        for name in _DATA_COLLECTIONS:
            collection = getattr(bpy.data, name)
            for key in set(collection.keys()) - before[name]:
                collection.remove(collection[key])
