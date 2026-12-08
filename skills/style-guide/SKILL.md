---
name: style-guide
description: Writes the style guide of a game from reference pictures or from the user's description, and the review checklist that goes with it into the game's art profile. Use before the first asset of a game or of a new look, when a profile names no style guide, when assets of one game do not look like they belong together, or when asked to match the look of reference images.
---

# Write a style guide

An asset built without a stated look comes out generic. The style guide says in words what the numbers of the
profile cannot: shape, colour, surface, light. It belongs to the game, not to the toolkit, and the toolkit has no
look of its own. Do not invent one: take it from references or from the user.

## Steps

1. Get the source of the look. In this order: the game's own art (existing assets, concept art, screenshots), then
   reference pictures the user names or asks you to find, then the user's description. With none of these, ask.
   Keep reference pictures in a `reference/` folder next to the profile. Pictures of other people's games are for
   comparison only: do not put them into a repository, and do not copy an object, character, logo or text from
   them. Build original objects in the same shape language.
2. Look at several pictures, not one, and at what they share. Note what is always there and what never is.
3. Write `style-guide.md` next to the profile from `template.md` of this skill. Every statement must be something
   an artist can act on and a reviewer can check in a picture: "every silhouette corner has a large radius", not
   "friendly look". Give colours as sRGB values and proportions as rough shares. State what to avoid.
4. Name it in the profile: `"documents": { "style_guide": "style-guide.md" }`.
5. Turn the guide's check into the review checklist of the profile, `settings.review.checklist`: an object of
   short id to one question each, answerable with yes or no from a picture. Ask only what can be answered with
   what the game has: a question that compares with a reference picture belongs in the list only when the
   `reference/` folder holds one, otherwise a strict reviewer has to fail it. Add `review.stages` (where pictures are
   looked at, for example `["blender", "engine"]`) and `review.sources` (whose reports must pass, for example
   `["blender", "gltf", "unity"]`) and `review.independent` (whether a reviewer who did not build the asset has to
   answer the checklist). The user decides these; `docs/review.md` describes them.
6. Put what can be measured into rules instead of words (`studio-rules` skill, "What goes where"): a roughness
   range, a texture size. Put the palette into `settings.style.palette` with `style.palette_tolerance` and
   `style.palette_views`, and the shares the guide states into rules on `palette_share_<name>` and
   `palette_unmatched_share`; the `palette` command then measures them on the visible surface
   (`docs/palette.md`). It suits looks with flat colours, not detailed textures.
7. Show the guide to the user before building on it. It is their game's look.

## Rules

- A style guide describes a look, not a budget. Triangle counts and texture sizes stay in the profile's rules.
- When the first assets show that a statement is wrong or missing, change the guide and the checklist, and say so.
- `examples/power_cell/` holds a guide written this way, its profile and the asset built to it.
