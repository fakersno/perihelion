"""Offline regression checks for Planet Lab giants, rings and surface formations."""
from collections import Counter
from functools import partial
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

if __package__:
    from .planet_lab_tests import example
else:
    from planet_lab_tests import example
from planet_lab import botany, formations, geology, recipe
from planet_lab.__main__ import draft, merge, play_command
from planet_lab.capture import _photos
from planet_lab.gallery import gallery


class PlanetWonders(unittest.TestCase):
    def test_coastal_ecology(self):
        for name in ("koru", "soryn"):
            design = example(name)
            original = dict(design)
            original.pop("ecology")
            for patch in ({"sea_fraction": 0}, {"ecology": {"biome": "none"}},
                          {"ecology": {"seabed": ["/Game/../Other"]}},
                          {"habitat": example("vael")["habitat"]},
                          {"ecology": {"turbidity": -.1}}):
                with self.assertRaises(ValueError):
                    recipe.validate(merge(design, patch))
            library = {"ecology": {"seabed": ["/Game/Megascans/3D_Assets/Reef/SM_Reef"]}}
            revised = recipe.validate(merge(design, library))
            self.assertEqual(_photos(design), _photos(revised))
            self.assertNotEqual(recipe.key(design, b""), recipe.key(revised, b""))
            self.assertFalse("habitat" in design or "arch" in design)
            self.assertNotEqual(recipe.key(design, b""), recipe.key(original, b""))
            self.assertEqual(geology.encode(geology.generate(design, 128)[0]),
                             geology.encode(geology.generate(original, 128)[0]))

    def test_recipe_families(self):
        giant, rock = example("orison"), example("opal")
        for design, patch in (
            (giant, {"terrain": rock["terrain"]}), (giant, {"sea_fraction": 0}),
            (giant, {"habitat": rock["habitat"]}), (giant, {"gas": {"bands": 5.5}}),
            (giant, {"ring": {"outer": 1.5}}), (rock, {"ring": {"gap": 1}}),
            (rock, {"habitat": {"direction": [0, 0, 0]}}),
            (rock, {"habitat": {"species": [{**rock["habitat"]["species"][0], "count": 6001}]}}),
            (example("solace"), {"radius_m": 3500, "arch": {"span_m": 1900}}),
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                recipe.validate(merge(design, patch))

    def test_colonies_at_poles(self):
        habitat = example("vael")["habitat"]
        species = habitat["species"][0]
        for pole in (-1, 1):
            cap = {**habitat, "direction": [0, 0, pole]}
            grow = partial(formations.colony, cap, species)
            points = np.asarray(list(grow(27, 0)))
            self.assertEqual(points.shape, (species["count"], 3))
            np.testing.assert_allclose(np.linalg.norm(points, axis=1), 1)
            self.assertTrue(np.all(pole * points[:, 2] >= np.cos(np.radians(cap["radius_deg"]))))
            np.testing.assert_array_equal(points, list(grow(27, 0)))
            self.assertFalse(np.array_equal(points, list(grow(28, 0))))
            self.assertFalse(np.array_equal(points, list(grow(27, 1))))

    def test_understory_and_spacing(self):
        from scipy.spatial import cKDTree

        design = example("vael")
        habitat, radius = design["habitat"], design["radius_m"]
        stands = formations.stands(habitat, radius, design["seed"])
        self.assertEqual(stands, formations.stands(habitat, radius, design["seed"]))
        for i, species in enumerate(habitat["species"]):
            self.assertGreater(len(stands[i]), 10)
            self.assertLess(len(stands[i]), species["count"])
            neighbors = cKDTree(stands[i]).query(stands[i], k=2)[0][:, 1] * radius
            self.assertGreaterEqual(neighbors.min(), .32 * species["height_m"])
        # Compare the sheltered understory to the same stream of unadjusted candidates.
        trees = cKDTree(stands[0] + stands[2])
        raw = list(formations.colony(habitat, habitat["species"][1], design["seed"], 1))
        self.assertLess(np.median(trees.query(stands[1])[0]), np.median(trees.query(raw)[0]))

    def test_closed_seeded_meshes(self):
        models = {k: partial(botany.mesh, k) for k in ("prism", "canopy", "frond")}
        arch = example("solace")["arch"]
        models["arch"] = partial(formations.bridge, arch)
        for name, build in models.items():
            with self.subTest(name=name):
                mesh = build(140)
                self.assertEqual(mesh, build(140))
                self.assertNotEqual(mesh[0], build(141)[0])
                xyz, rgba, indices = map(np.asarray, mesh)
                self.assertEqual(rgba.shape, (len(xyz), 4))
                self.assertTrue(np.all((rgba >= 0) & (rgba <= 1)))
                self.assertLess(xyz[:, 2].min(), 0)
                self.assertGreater(xyz[:, 2].max(), .9 * (arch["height_m"] if name == "arch" else 1))
                np.testing.assert_array_equal(np.unique(indices), np.arange(len(xyz)))
                faces = indices.reshape(-1, 3)
                a, b, c = xyz[faces].transpose(1, 0, 2)
                self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0))
                self.assertGreater(np.sum(a * np.cross(b, c)), 0)  # outward winding
                edges = Counter(zip(faces.flat, np.roll(faces, -1, axis=1).flat))
                self.assertTrue(all(count == edges[v, u] == 1 for (u, v), count in edges.items()))

    def test_capture_targets(self):
        for name in ("orison", "opal", "solace", "vael", "koru", "soryn"):
            design = example(name)
            shots = [line.split("|") for line in _photos(design).splitlines()]
            self.assertEqual([s[0] for s in shots], ["orbit", "dusk", "detail"])
            self.assertTrue(all(len(s) == 9 and s[2] == "lab_" + design["id"] for s in shots))
            focus = design.get("ecology") or design.get("arch") or design.get("habitat") or {"direction": [1, .1, .15]}
            expected = np.array(focus["direction"])
            target = np.fromstring(shots[2][5].removeprefix("at:"), sep=",")
            np.testing.assert_allclose(target[:3], expected / np.linalg.norm(expected), atol=1e-7)
            if "ring" in design:
                bare = {k: v for k, v in design.items() if k != "ring"}
                self.assertGreater(float(shots[0][4]), float(_photos(bare).split("|")[4]))

    def test_coast_and_landing(self):
        if __package__:
            from .planet_coast import coast
        else:
            from planet_coast import coast
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("koru", "soryn"):
                design = example(name)
                record = draft(design, 256, folder)
                heights = Path(record["folder"]) / "terrain.ephf"
                self.assertAlmostEqual(record["metrics"]["sea_fraction"], design["sea_fraction"], places=3)
                np.testing.assert_allclose(np.linalg.norm(coast(heights)), 1.)
                self.assertEqual(coast(heights), coast(heights))
                with self.assertRaises(ValueError):
                    recipe.validate(merge(design, {"vista": {"fov": "80|quit"}}))
            with self.assertRaises(ValueError):
                play_command(None, folder, "../other_level")

    def test_giant_drafts_and_mixed_gallery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            giant = example("orison")

            def study(design):
                result = draft(recipe.validate(design), 128, root)
                self.assertEqual(result["key"], recipe.key(design, b""))
                self.assertFalse((Path(result["folder"]) / "terrain.ephf").exists())
                with Image.open(result["study"]) as image:
                    self.assertEqual(image.size, (1024, 512))
                    return np.array(image, dtype=float)

            ringed = study(giant)
            np.testing.assert_array_equal(ringed, study(giant))
            variant = study({**giant, "seed": giant["seed"] + 1})
            self.assertGreater(np.abs(variant - ringed).mean(), 1)
            # Changing only opacity keeps the camera fixed. Check the sunlit left arc.
            faint = study(merge(giant, {"ring": {"opacity": .2}}))
            self.assertGreater((ringed - faint)[230:282, 36:108].mean(), 10)
            rock = draft(example("opal"), 128, root)
            keys = [recipe.key(giant, b""), rock["key"]]
            html = gallery(root, keys).read_text(encoding="utf-8")
            for label in keys:
                self.assertIn(f"{label}/study.png", html)
            self.assertNotIn("orbit.png", html)


if __name__ == "__main__":
    unittest.main()
