---
name: model-shapes
description: Builds clean hard-surface models from closed shells lofted from rounded outlines, without booleans. An optional building block: use for props and devices made of rounded boxes, cylinders and panels, or when a model has n-gons, open edges or fan caps.
---

# Model with shape building blocks

One way to build, not the only one. Use it when its closed, quad-clean shells fit the object; for anything else write
`bpy` freely (bmesh, modifiers, curves, proportional edit) and let the measurements and pictures judge.

Stacking primitives and cutting them with booleans gives n-gons, open edges and corners that are either all hard
or all bevelled. `gameart/blender/shapes.py` builds a part as one closed shell instead: an outline (rounded
rectangle, pill or circle), repeated as rings along a profile of heights and insets, closed by two caps. Fillets,
steps, grooves and colour bands are rings of that profile. A model is several shells joined in one mesh; where
they overlap nothing is cut, and the mesh stays closed.

The module has no sizes and no look. Every dimension is an argument; take them from the task, the references
and the game's style guide (`studio-rules`, `style-guide` skills).

## Steps

1. Break the object into parts: a body, and what sits on it (feet, handle, vents, lights, caps). Each part is a
   shell. Decide per part its outline, its profile and its material per band.
2. Write a model script next to the game's profile, so the asset can be rebuilt:
   ```python
   import sys
   sys.path.insert(0, r"<toolkit>")
   from gameart.blender import shapes

   builder = shapes.Builder()
   builder.loft((0.30, 0.20, 0.09, 8), profile, materials, cap="grid", seam_column=8)   # body
   builder.loft((0.05, 0.05, 0.05, 6), foot_profile, ["rubber"] * 3, cap="grid", matrix=placement)
   builder.tube(shapes.arch_path(0.11, 0.44, 0.49, 0.05, 8), 0.023, 12, "accent", cap="grid")
   asset = builder.to_object("SM_Name_01", {"shell": white, "rubber": dark, "accent": orange}, sharp_angle_degrees=40)
   ```
   `docs/shapes.md` lists the functions and their arguments. Run the script in the live Blender (`exec` through
   the Blender MCP) to look at the result, and headless for the loop.
3. Profiles: `shapes.fillet` gives the points of a rounded edge; a step of the inset at one height is a ledge; two
   steps in and out are a groove. A band takes the material named for it, so a stripe is two rings, not a texture.
4. Caps: `"grid"` gives quads only, `"fan"` the fewest triangles but a vertex with an edge to every ring vertex
   and sliver triangles (`vertex_valence_max`, `triangle_face_min_angle_degrees` in `measure`). Choose by the
   game's rules.
5. Seams are set by the builder: the rim of each cap and one column per shell. Put the column where it is seen
   least (`seam_column`), and pass `cap_seams=(True, False)` for a narrow part so its cap keeps its wall. Then
   run `uv --steps seams,unwrap,density,pack` with `uv.seams.clear` false.
6. Measure and look after every change (`validate-asset`, `critique-asset` skills).

## Rules

- The segment counts decide the triangle count and the roundness of the silhouette. Start low, look at the
  silhouette, raise where facets show; the budget is the game's.
- Parts that only touch the body start a little inside it, so no gap shows. `measure` counts that:
  `shells`, `shell_intersections` (pairs of shells that cut each other) and `self_intersections` (a shell
  folded through itself, always a defect). Whether parts may be stuck into each other is the game's rule;
  check that the count is the one you built, since one pair more is a part that pokes through another.
- Organic shapes, cloth and characters are not what these blocks are for; say so instead of forcing them.
- `examples/power_cell/model_power_cell.py` is a complete model built this way.
