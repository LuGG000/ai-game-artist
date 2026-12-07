---
name: create-art-profile
description: Creates or changes the art profile of a game, the file that holds its 3D asset rules such as triangle budgets, texture sizes and naming. Use when a game has no art-profile.json yet, when asked to set or change asset budgets or naming rules, or before validating assets for a game for the first time.
---

# Create an art profile

The toolkit has no built-in limits. Every rule comes from the game's profile, so a profile must exist before
assets are judged. Never copy numbers from `profiles/examples/` or from another game into a profile unless the
user says so.

## Steps

1. Look for an existing profile in the game's repository (`art-profile.json`, or the path the project's docs
   name). If one exists, change it instead of creating a second one.
2. Read `docs/profiles.md` and `docs/measurements.md` of the toolkit for the format and the measurement ids.
3. Collect the rules from the user and from the game's own documents (design document, style guide, existing
   assets). Ask for what is missing. Typical questions:
   - Which asset classes does the game have, and how are assets named?
   - Which platforms or quality tiers need different numbers?
   - Budgets per class: triangles, materials, texture sizes.
   - Units, pivot convention, collider and LOD expectations.
4. If the user has no numbers yet, measure existing assets of the game and propose values from them. Mark every
   proposed value in the rule's `note` until the user confirms it.
5. Write the profile. Give each rule a `note` when the reason is not obvious. Use `severity: "warn"` for
   guidelines and the default `error` for hard limits.
6. Validate the file against `schema/art-profile.schema.json` and run one asset through
   `python -m gameart evaluate --measurements <file> --profile <profile>` to confirm that it applies.

## Rules

- A rule the user did not ask for does not belong in the profile.
- Do not add a rule for a measurement no tool produces; it would only ever be `not_measured`.
- Keep studio-wide rules in a parent profile and let the game's profile `extends` it.
