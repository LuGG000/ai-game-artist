---
name: sculpt-and-brush
description: Corrects the form of a dense mesh with sculpt brush strokes written as JSON (draw, inflate, smooth, grab, pinch, crease, flatten, with symmetry and masks), headless, repeatable and checked with pictures. Use when a model needs a nose, a dent, a bulge, a smoother surface or a pulled-out part, or when pictures show a form that is wrong in one place.
---

# Sculpt with strokes

Blender's real sculpt brushes need a viewport. `sculpt` runs the same kinds of brushes from a JSON file
(`docs/sculpt.md` has the keys and every brush). The loop is: look, name the place and the brush, run, look again.

## Steps

1. **Enough vertices.** A brush moves vertices; a low-poly cannot bend smoothly. Work on a dense mesh (subdivided or
   voxel remeshed) and bring it back to the budget afterwards with `retopology` and the bake.
2. **Find the place.** `look --views front,three_quarter --environment studio --sheet` and `measure` for the bounds.
   Say where the feature belongs in world coordinates, with `radius` about the size of the feature.
3. **Write the strokes** in a file next to the model script, big forms first (`grab`, large `draw`/`inflate`), then
   details (`crease`, `pinch`), `smooth` last to take the harshness off. Use `--symmetry-x` for anything that
   is left-right symmetric, and `snap` when a point is read off a picture and may lie beside the surface.
4. **Run**: `run.py -- sculpt --object NAME --strokes strokes.json --symmetry-x --save next.blend`. Always save to a new
   file, so a wrong round can be thrown away. The result lists every stroke's moved vertices and largest move.
5. **Look** and answer the game's checklist (`critique-asset`). Change the file, not the mesh, and run again from the
   file before it.
6. **Continue** with `retopology`, `uv-pipeline`, `bake-textures` (high-to-low), as in `source-organic` and
   `organic-and-painted`.

## Rules of thumb

- `strength` 0.05 to 0.3 per stamp with a `spacing` of 0.2 to 0.3 builds up gradually; one stamp at 0.5 is a dent.
- A stroke far larger than the feature smooths it away; a radius near its size reads as a form.
- If a stroke moves 0 vertices the point is outside the mesh or the radius is too small; use `snap`.
- It does not colour, does not add topology and cannot judge the likeness. Say so when a task needs one of these.
