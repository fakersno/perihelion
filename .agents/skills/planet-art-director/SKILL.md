---
name: planet-art-director
description: Design and iterate original planets in Perihelion Planet Lab from a visual brief. Use for new procedural worlds, visual variants or art direction of a Lab recipe. Excludes changes to existing production planets and runtime debugging.
---

Work from the repository's `unreal/` directory. Use the project Python environment with the dependencies in the root requirements.txt. On this workstation it is `.scratch/venv/Scripts/python.exe`. The skill supplies the visual judgment. The local generator evaluates explicit parameters only.

## Design

Translate the brief into visible criteria in the user's language. Pick a dominant silhouette, a geological reason for its accent color, and a quiet region that gives it scale. Preserve any requested constraints. For multiple worlds, vary their geology, light and composition as well as color.

Use `python Tools/planet_lab schema` and a relevant JSON example in `Tools/planet_lab/examples/` to write a complete recipe under `Saved/PlanetLab/designs/`. Keep `brief` as the visual goal. Each direction is a local vector. The orbit camera faces +X from slightly north, the star lights +X and +Y. Relief is relative to radius. Sea coverage is a fraction of total area. Use low glow for small highlights.

- Start a gas giant with `orison.json`. The gas branch accepts jets, turbulence, storm and haze. Omit all rocky-world fields. The close-up tracks the storm. A ring works on either branch. Its edges are multiples of planet radius and its gap is relative to ring width.
- Start a crystal grove with `opal.json`, a layered fungal canopy with `vael.json`, or a giant rock arch with `solace.json`. Keep the habitat center on dry unfrozen terrain. The number of placements depends on available space and slopes. Vary size, spacing and palette across the canopy and understory.
- For realistic exploration, start with `koru.json` (lagoon) or `soryn.json` (escarpments). Use the existing scanned assets in `ecology`. You can override `shore_rocks`, `scrub`, `understory` and `seabed` with imported Static Mesh paths, including assets imported through Bridge. Check scale, opacity, grounding and material response at eye height against Vesper or Alabaster. Leave a walkable path from dry ground to open water. Avoid procedural prop meshes for this style.
- Close-ups prioritize ecology, an arch or a habitat over the first landmark. Set `vista` to frame the subject. Offline studies show geological masks, jets and rings. Judge actual silhouettes, vegetation, clouds and wave shading from the UE detail view. Check whether the foreground hides the landmark.

## Select and refine

Run `python Tools/planet_lab draft <recipe.json>` with optional `--count 3` for seed alternatives. Each JSON output line gives the saved candidate recipe, its metrics and a double-hemisphere study. Open the studies. Compare the silhouette at thumbnail size, value contrast, visual hierarchy, visibility of the landmark, and traces of repetitive geometry. Use warnings to check the image. Keep beauty judgments separate from measured quantities.

Choose the strongest direction and explain the visible reason. If needed, write a small JSON patch addressing a specific observation and run `python Tools/planet_lab draft <selected-folder>/recipe.json --patch <patch.json>`. Objects merge, arrays replace. Preserve the selected seed unless the layout itself is the problem. Inspect the new study beside the previous one and keep the better version.

## Verify

When UE generation is in scope and the local Perihelion content exists, run `python Tools/planet_lab build <selected-folder>/recipe.json --capture` using the selected resolution. This creates an isolated Lab level. Check the actual orbit, dusk and detail images for blown highlights, disappearing features and atmosphere. Refine if the game loses the intended effect. Report which views are UE captures and which are offline studies. Return the chosen recipe, seed, images and map path when available. Leave integration into System to a separately requested step.
