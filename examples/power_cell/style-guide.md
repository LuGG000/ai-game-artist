# Style guide: clean toy sci-fi (example)

An example of a style guide as the `style-guide` skill writes one. It was derived on 2026-12-08 from five store
screenshots of a published game, which are not part of this repository. It describes a general look. Do not copy
a specific object, character, logo or text from a reference; build original objects in this shape language.

## Shape

- Chunky and rounded, like a well-made toy. Every silhouette corner has a large radius; nothing ends in a hard
  90 degree corner. Edges between large surfaces are soft fillets, not chamfers.
- Large, calm primary forms carry the object. A viewer should read it from its silhouette at a distance.
- Secondary detail is sparse and deliberate, and sits on top of or between the primary forms: a dark gasket
  between two shells, a vent with a few slats, a pill-shaped light, a chunky handle, a round port, stubby feet.
- Proportions are slightly exaggerated: thick, short, stable. Handles, feet and latches are thicker than real ones.
- No thin, fragile or noisy parts; no greebles; no sharp spikes.

## Colour

- Dominant: off-white (232, 230, 224), about two thirds of the visible surface.
- Secondary: very dark navy (30, 40, 62) or charcoal (34, 36, 40) for mechanical parts, vents, undersides,
  gaskets, rubber.
- Accent: one saturated orange (240, 122, 22), used as a stripe that follows a form edge and on small functional
  parts (handles, latches, caps). Roughly a tenth of the surface, never the dominant colour.
- Light blue (95, 175, 240) only for glass and lights.
- No gradients, no patterns, no colour noise. Each part has one flat colour.

## Surface

- Clean, slightly glossy paint or moulded plastic. Roughness is even across a part.
- No dirt, scratches, rust, wear or wood grain. Variation comes from form and soft ambient shading, not texture.
- Rubber parts are matt, glass and lights are glossy.
- Text and logos are not part of an asset unless the game provides them.

## Light the look is made for

- One hard key light with clear shadows and a soft, slightly blue fill; bright, high-key scenes.

## Check before sign-off

The questions of `review.checklist` in `art-profile.json`:

- `silhouette`: is the silhouette one clear, chunky shape? Squint at the picture.
- `corners`: is every corner round and no part thin?
- `colours`: is off-white dominant, navy second, orange small, and blue only on lights?
- `surface`: is every surface clean, without noise or dirt?
- `fits`: next to a reference picture, would the object look at home in that scene?
