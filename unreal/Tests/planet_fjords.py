"""Offline checks for glacial carving on the Planet Lab cube sphere."""
import unittest

import numpy as np

if __package__:
    from .planet_lab_tests import example
else:
    from planet_lab_tests import example
import cube
from planet_lab import geology, recipe


FJORD = dict(kind="fjord", direction=[1., 1., 0.], radius_deg=32, strength=1.2, rotation_deg=0.)


def section(u, offset):
    """Sample at a signed distance from the unwarped glacier's centerline."""
    v = offset + .117*np.sin(3.6*u) + .035*np.sin(7*u)
    return geology._fjord(u, v, 0., 0., 1.)


class PlanetFjords(unittest.TestCase):
    def test_glacial_profile(self):
        heights, deposits = section(0., np.array([0., .014, .07, .16, .20, .27]))
        floor, inner, slope, wall, moraine, upland = heights
        self.assertAlmostEqual(floor, inner, delta=.02)
        self.assertLess(floor, slope)
        self.assertGreater(wall - slope, .7)
        self.assertGreater(moraine, max(wall, upland))
        self.assertGreater(deposits[4], deposits[5])
        head, trough, mouth = section(np.array([-.98, -.7, .94]), 0.)[0]
        self.assertGreater(head, 0)
        self.assertLess(trough, mouth)
        self.assertLess(mouth, 0)

    def test_tributaries_and_outwash(self):
        # The beds of the two inland branches hang above the main trough.
        for offset, junction, skew in ((.35, -.31, .49), (-.35, .08, .83)):
            t = abs(offset)
            u = junction - t*(skew + .24*t)
            left, bed, right = section(u + np.array([-.18, 0., .18]), offset)[0]
            self.assertLess(bed, min(left, right) - .20)
            self.assertGreater(bed, section(u, 0.)[0] + .5)
        heights, deposits = section(.79, np.array([-.13, 0., .13]))
        self.assertGreater(heights[0], heights[2] + .2)
        self.assertLess(heights[1], min(heights[0], heights[2]))
        self.assertGreater(deposits[0], max(deposits[1:]))

    def test_mouth_bearing(self):
        # Look east, west, north, south at equal angular distances from +X.
        angle = np.radians(FJORD["radius_deg"] * .98)
        c, s = np.cos(angle), np.sin(angle)
        rays = np.array([[c, s, 0.], [c, -s, 0.], [c, 0., s], [c, 0., -s]])
        for rotation, mouth, head in ((0., 0, 1), (90., 2, 3)):
            feature = dict(FJORD, direction=[1., 0., 0.], rotation_deg=rotation)
            height, _ = geology._feature(rays, feature, 0., 0., 0.)
            self.assertLess(height[mouth], -.5)
            self.assertGreater(height[head], .4)

    def test_locality_and_seams(self):
        # Compare shared vertices before weld, including a cube corner and a pole.
        for axis in ([1., 1., 1.], [0., 0., 1.]):
            feature = dict(FJORD, direction=axis, rotation_deg=63.)
            dirs = cube.directions(64).astype("f")
            cap = np.radians(1.45 * feature["radius_deg"])
            outside = dirs @ (axis / np.linalg.norm(axis)) < np.cos(cap)

            def sample(points, width=1.):
                return geology._feature(points, dict(feature, accent_width=width),
                                        .2*points[..., 1], .16*points[..., 2], .6)

            fine = sample(dirs)
            for field, coarse in zip(fine, sample(cube.directions(32).astype("f"))):
                self.assertTrue(np.isfinite(field).all())
                np.testing.assert_array_equal(field[outside], 0.)
                np.testing.assert_allclose(field, cube.weld(field.copy()), atol=1e-6)
                np.testing.assert_allclose(field[:, ::2, ::2], coarse, atol=1e-6)
            height, sediment = sample(dirs, 1.7)
            np.testing.assert_array_equal(height, fine[0])
            self.assertGreater(sediment.sum(), fine[1].sum())

    def test_flooded_trough_with_exposed_banks(self):
        for seed in (2433, 42):
            design = dict(example("koru"), landmarks=[FJORD], sea_fraction=.48, seed=seed)
            fields, metrics = geology.generate(recipe.validate(design), 64)
            self.assertAlmostEqual(metrics["sea_fraction"], design["sea_fraction"], delta=.001)
            # At the +X/+Y seam the center is submerged between two dry walls.
            height = fields["height"]
            self.assertLess(cube.sample(height, 1., 1., 0.), 0.)
            for z in (-.22, .22):
                self.assertGreater(cube.sample(height, 1., 1., z), 0.)


if __name__ == "__main__":
    unittest.main()
