"""Building blocks for organic shapes and painted textures: a dense copy, shaped and coloured by a function.

Blender's sculpt and paint brushes need a hand. The same result can be written down: take a dense copy of a part,
move every vertex along its normal by a function of its position (furrows, rings, bumps) and give it a colour by
another (gradients, darker hollows, lighter ridges, spots). The dense copy is the high-poly of a high-to-low bake:
`bake --low LOW --high HIGH` writes its shape into the normal map and its colours into the base colour of the
low-poly game mesh.

The module has no look of its own: the functions that shape and colour are the caller's. Runs inside Blender.

    high = paint.dense_copy(low, levels=3, name="Stump_high")
    paint.shape_and_colour(high, my_function)        # (points, normals) -> (displacement, sRGB colours)
    high.data.materials.append(paint.attribute_material("M_Stump_high", roughness=1.0))

docs/paint.md describes the functions.
"""
import bpy
import numpy as np

from gameart.blender import capture

COLOUR_ATTRIBUTE = "gameart_paint"
_HASH = np.array([127.1, 311.7, 74.7])


def dense_copy(obj, levels, name, collection=None):
    """A copy of a mesh object subdivided `levels` times (Catmull-Clark), with the subdivision applied."""
    if obj.type != "MESH":
        raise ValueError(f"Object '{obj.name}' is not a mesh")
    if levels < 0:
        raise ValueError("levels must not be negative")
    temporary = obj.copy()
    temporary.data = obj.data.copy()
    bpy.context.scene.collection.objects.link(temporary)
    try:
        if levels:
            modifier = temporary.modifiers.new("Subdivision", "SUBSURF")
            modifier.levels = modifier.render_levels = levels
        depsgraph = bpy.context.evaluated_depsgraph_get()
        mesh = bpy.data.meshes.new_from_object(temporary.evaluated_get(depsgraph), depsgraph=depsgraph)
    finally:
        source_mesh = temporary.data
        bpy.data.objects.remove(temporary)
        bpy.data.meshes.remove(source_mesh)
    mesh.name = name
    mesh.materials.clear()
    dense = bpy.data.objects.new(name, mesh)
    dense.matrix_world = obj.matrix_world
    (collection or bpy.context.scene.collection).objects.link(dense)
    return dense


def shape_and_colour(obj, function):
    """Move every vertex along its normal and give it a colour.

    function(points, normals) gets the (N, 3) positions and unit normals of the vertices in object space and
    returns (displacement, colours): (N,) metres along the normal, or None to leave the shape, and (N, 3) sRGB
    values of 0..255, or None to leave the colours. The colours are stored in the colour attribute
    COLOUR_ATTRIBUTE, which attribute_material shows.
    """
    mesh = obj.data
    count = len(mesh.vertices)
    points = capture.read_array(mesh.vertices, "co", np.float64, 3)
    normals = capture.read_array(mesh.vertices, "normal", np.float64, 3)
    displacement, colours = function(points, normals)
    if displacement is not None:
        displacement = np.asarray(displacement, np.float64)
        if displacement.shape != (count,):
            raise ValueError(f"The displacement must have one value per vertex ({count}), not {displacement.shape}")
        mesh.vertices.foreach_set("co", (points + normals * displacement[:, None]).ravel())
        mesh.update()
    if colours is not None:
        colours = np.asarray(colours, np.float64)
        if colours.shape != (count, 3):
            raise ValueError(f"The colours must be ({count}, 3) sRGB values, not {colours.shape}")
        attribute = mesh.color_attributes.get(COLOUR_ATTRIBUTE) or mesh.color_attributes.new(
            COLOUR_ATTRIBUTE, "FLOAT_COLOR", "POINT"
        )
        rgba = np.concatenate([capture.srgb_to_linear(colours.clip(0, 255)), np.ones((count, 1))], axis=1)
        attribute.data.foreach_set("color", rgba.astype(np.float32).ravel())
        mesh.color_attributes.active_color = attribute


def attribute_material(name, roughness, metallic=0.0):
    """A material whose base colour is the painted colour attribute; the bake reads it from the high-poly."""
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    shader = next(node for node in tree.nodes if node.type == "BSDF_PRINCIPLED")
    attribute = tree.nodes.new("ShaderNodeAttribute")
    attribute.attribute_type = "GEOMETRY"
    attribute.attribute_name = COLOUR_ATTRIBUTE
    tree.links.new(attribute.outputs["Color"], capture.socket(shader.inputs, "Base Color"))
    capture.socket(shader.inputs, "Roughness").default_value = roughness
    capture.socket(shader.inputs, "Metallic").default_value = metallic
    return material


def value_noise(points, scale, seed=0):
    """Smooth noise of 0..1 for (N, 3) points: random values on a grid of cell size `scale`, blended between."""
    scaled = np.asarray(points, np.float64) / scale
    cell = np.floor(scaled)
    fraction = scaled - cell
    blend = fraction * fraction * (3.0 - 2.0 * fraction)
    result = np.zeros(len(scaled))
    for corner in range(8):
        offset = np.array([(corner >> axis) & 1 for axis in range(3)], np.float64)
        weight = np.prod(np.where(offset == 1, blend, 1.0 - blend), axis=1)
        result += weight * _lattice(cell + offset, seed)
    return result


def fractal_noise(points, scale, octaves, seed=0):
    """Sum of value_noise at halving scales and halving strength, scaled back to 0..1."""
    total, strength, norm = np.zeros(len(points)), 1.0, 0.0
    for octave in range(octaves):
        total += strength * value_noise(points, scale / 2 ** octave, seed + octave)
        norm += strength
        strength *= 0.5
    return total / norm


def _lattice(cells, seed):
    value = np.sin(cells @ _HASH + seed * 19.19) * 43758.5453
    return value - np.floor(value)


def mix(first, second, amount):
    """Blend two colours (or arrays of colours) by an (N,) amount of 0..1; returns (N, 3)."""
    amount = np.clip(np.asarray(amount, np.float64), 0.0, 1.0)[:, None]
    return np.asarray(first, np.float64) * (1.0 - amount) + np.asarray(second, np.float64) * amount
