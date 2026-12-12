---
name: organic-and-painted
description: Builds soft or irregular shapes and painted-looking textures from functions on a dense copy, baked onto the game mesh. An optional route (see also source-organic): use for rocks, wood, plants, mushrooms and textures with gradients, hollows and edges.
---

# Organic shapes and painted textures

One way to a soft form, not the only one. For a creature or a form with character, `source-organic` (a library mesh
or the generator, then retopology and bake) often gets further; `sculpt-and-brush` corrects a form with strokes; free `bpy` is always allowed.

A brush needs a hand. What a brush does can be written down instead: push the surface in and out by a function of
the position, and colour it by another. `gameart/blender/paint.py` does that on a dense copy of the game mesh, and
the high-to-low bake carries the result onto the game mesh: the shape into the normal map, the colours into the
base colour texture. The functions are yours; the look comes from the game's style guide (`studio-rules`,
`style-guide` skills).

## Steps

1. **Low-poly first.** Build the game mesh with the silhouette the asset needs: rings of vertices along a body,
   swept and lofted parts, with the triangle budget of the profile. Organic does not mean dense: bend, lean,
   taper and vary the rings; nothing straight, nothing evenly spaced. Mark UV seams where they are seen least.
2. **Dense copy.** `high = paint.dense_copy(low, levels, name)`, in its own collection. Two or three levels are
   enough for most parts; the vertex count grows four times per level.
3. **Shape and colour by function.**
   ```python
   def bark(points, normals):
       furrows = paint.fractal_noise(points * (6.0, 6.0, 1.0), 0.05, 4)     # stretched along the trunk
       depth = (furrows - 0.5) * 0.012                                       # metres along the normal
       colour = paint.mix(DARK_BROWN, LIGHT_BROWN, furrows)                  # hollows dark, ridges light
       return depth, colour
   paint.shape_and_colour(high, bark)
   high.data.materials.append(paint.attribute_material("M_Stump_high", roughness=1.0))
   ```
   What makes a texture look painted rather than generated:
   - large soft gradients first (lighter towards the top, warmer towards the light, darker at the ground);
   - structure that follows the form: along the trunk, around the cut, radially on a cap; build it in the
     coordinates of the part (height and angle), not in world noise;
   - hollows darker and ridges lighter than the base colour, tied to the same function that shapes them;
   - a few deliberate marks (rings, spots, cracks) placed by position, not scattered by noise;
   - no pure noise on its own: it reads as dirt.
4. **UVs** on the low mesh (`uv-pipeline` skill), then **bake** as a job (`bake-textures`, `long-jobs` skills):
   `bake --low LOW --high HIGH1,HIGH2 --maps base_color,normal,...` with the profile's `bake.cage_extrusion` and
   `bake.max_ray_distance`. Remove the dense copies from the file before the export.
5. **Look** at the result shaded (`run.py look`, `critique-asset` skill). Check: is the structure readable at
   the size the game shows it, are there black or flat patches where rays missed (raise the distances), does a
   seam cut the pattern (move the seam or build the pattern so it continues across it).

## Rules

- Each part gets its own dense copy and its own function; parts that overlap in the game mesh must not catch each
  other's rays: bake them from separate high objects, and keep a small distance between them.
- Ambient occlusion baked from parts that touch gives black texels in the contact; leave the map out or keep the
  parts apart, and say which you did.
- `lod` with method `collapse` moves UVs: a painted pattern breaks on the lower levels. Method `meshopt` keeps
  the UV seams in place (`docs/lod-collision.md`); when the profile names `collapse` for a painted asset, tell
  the user. Whatever the method, look at every level (`look --object <level>`), read
  `lod_base_color_error_mean`, and report a break instead of hiding it.
- A palette check (`palette`) says little for painted colours; judge them from pictures.
- This replaces a brush for structure and colour that can be described. A face, a character's likeness or a
  specific painted motif still needs a person or a reference texture; say so when a task needs one.
- `docs/paint.md` lists the functions.
