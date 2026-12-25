"""Find a repeatable land-to-sea walk for the real player's -PerihelionStart."""
import argparse
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np

TOOLS = Path(__file__).resolve().parents[1] / "Tools"
sys.path.insert(0, str(TOOLS))
from planet_lab.capture import _photos
from planet_lab.coast import read_field, _surface, coast, safe_detail, shore_start, survey
from terrain.cube import directions
if __package__:
    from .planet_twilight import (bright_surf, horizon_bands, limb_light, limb_views, seabed_light,
                                  setting_sun, sunset_cut, sunset_drift, water_window)
    from .planet_lab_profile import night_cameras, window_cameras
else:
    from planet_twilight import (bright_surf, horizon_bands, limb_light, limb_views, seabed_light,
                                 setting_sun, sunset_cut, sunset_drift, water_window)
    from planet_lab_profile import night_cameras, window_cameras


class PlanetCoast(unittest.TestCase):
    def test_sunset_cut_repeats_pose_and_clock(self):
        dry = "dry|0|lab_brine|0.8,0,0.6|1.65|at:0.8,.001,.6,0.2|85|0,0|0"
        views = list(sunset_cut(dry))
        self.assertEqual([a for _, a in views], [9, 3, 0, -5, -5, -5, -5])
        self.assertEqual(len({v.split("|")[0] for v, _ in views}), len(views))
        self.assertEqual({v.split("|", 1)[1] for v, _ in views[3:]},
                         {setting_sun(dry, -5).split("|", 1)[1]})

    def test_sunset_drift_finds_patch_and_ignores_darker_first_frame(self):
        settled = np.full((1080, 1440), 35, dtype=np.uint8)
        first = settled.copy()
        first[240:280, 560:640] = 179
        first[640:720, 200:800] = 8
        self.assertEqual(sunset_drift(first, settled), dict(peak=144., x=560, y=240, over60=2))
        self.assertEqual(sunset_drift(settled, first)["over60"], 0)
        with self.assertRaises(ValueError):
            sunset_drift(first[1:], settled)

    def test_cloud_top_route_tracks_the_actual_deck(self):
        orbit = "orbit|0|lab_brine|1,0,0.2|23856|lab_brine|55|0,0|0"
        for top, start in ((1.1375, 111), (1.1412, 111), (1.188, 116)):
            views = list(limb_views(orbit, 6720., 100., top_r=top))
            self.assertEqual([v.split("|")[0] for v in views], [f"limb{n}" for n in range(start, start+10)])
        self.assertEqual(list(limb_views(orbit, 6720., 100., top_r=1.14))[-1],
                         next(limb_views(orbit, 6720., 100.)))

    def test_limb_light_uses_projected_band(self):
        luma = np.full((1080, 1440), 175, dtype=np.uint8)
        luma[290:300, 710:730] = 176  # cloud shell
        luma[350:360, 710:730] = 255  # below the band at the preserved vertical FOV
        luma[535:545, 710:730] = 255  # sea-level horizon
        luma[:10, :] = 255            # above the shell
        signal = limb_light(luma, 1.2, 1.14)
        self.assertGreater(signal["pixels"], 200)
        self.assertEqual(signal["bright"], 200)
        with self.assertRaises(ValueError):
            limb_light(luma, 1., 1.14)

    def test_limb_cameras_compensate_ground_height(self):
        orbit = "orbit|0|lab_brine|1,0,0.2|23856|lab_brine|55|0,0|0"
        for ground in (-126., 443.):
            views = list(limb_views(orbit, 6720., ground))
            self.assertEqual(len(set(views)), 8)
            for view in views:
                fields = view.split("|")
                distance = 6720. + ground + float(fields[4])
                pitch = float(fields[7].split(",")[1])
                self.assertAlmostEqual(distance * np.sin(np.deg2rad(pitch)), 6720., delta=.005)
                self.assertEqual(fields[2:4], orbit.split("|")[2:4])

    def test_horizon_bands_ignore_gradients_and_follow_a_slanted_rim(self):
        luma = np.broadcast_to(np.arange(1080)[:, None] * .1, (1080, 1440))
        self.assertEqual(horizon_bands(luma), dict(median=0., p95=0.))
        image = np.full(luma.shape, 50, dtype=np.uint8)
        for i in range(32):
            image[520+i:530+i, 80+40*i:120+40*i] += 6
        self.assertEqual(horizon_bands(image), dict(median=6., p95=6.))
        image[:, 300:] = 50
        self.assertEqual(horizon_bands(image), dict(median=0., p95=6.))
        with self.assertRaises(ValueError):
            horizon_bands(image[:50])

    def test_window_profiles_use_the_same_submerged_eye(self):
        row = "dive|0|lab_brine|0.8,0,0.6|1.65|at:0.8,.001,.6,0.2|85|0,0|0"
        poses = [s for s, _ in water_window(row)]
        self.assertEqual(len(set(s.split('|')[0] for s in poses)), 10)
        self.assertTrue(all(s.split('|')[2:6] == row.split('|')[2:6] for s in poses))
        self.assertEqual(window_cameras([row]), [poses[i] for i in (0, 2, 4, 9)])
        with self.assertRaises(ValueError):
            window_cameras([])

    def test_local_light_excludes_global_gain(self):
        uniform = seabed_light([[30, 40], [60, 80]])
        self.assertEqual(uniform["local_rms"], 0)
        self.assertGreater(uniform["gain_range"], .6)
        local = seabed_light([[30, 40], [40, 30]])
        self.assertEqual(local["local_rms"], 5)
        self.assertEqual(local["gain_range"], 0)
        with self.assertRaises(ValueError):
            seabed_light([[0, 0], [0, 0]])

    def test_white_surf_run_handles_gaps_and_both_boundaries(self):
        patch = np.zeros((2, 7, 3), dtype=np.uint8)
        self.assertEqual(bright_surf(patch)["longest_run_px"], 0)
        patch[0, :2] = 240
        patch[1, 3:] = 245
        patch[0, 6] = 245
        self.assertEqual(bright_surf(patch), dict(area_px=7, active_columns=6, longest_run_px=4))
        patch[1, 2] = 205
        self.assertEqual(bright_surf(patch)["longest_run_px"], 7)

    def test_night_performance_matches_twilight_shots(self):
        rows = [view + "|0|lab_brine|0.8,0,0.6|1.65|lab_brine|85|0,0|0"
                for view in ('orbit', 'dusk', 'detail', 'dry', 'wade', 'dive')]
        self.assertEqual(night_cameras(rows),
                         [setting_sun(r, t) for r, t in zip(rows[2:], (-28, -28, -28, -24))])
        with self.assertRaises(ValueError):
            night_cameras(rows[:-1])

    def test_sunset_and_midnight_keep_the_camera(self):
        row = "dry|0|lab_brine|0.8,0,0.6|1.65|at:0.8,.001,.6,0.2|85|0,0|0"
        for target, solar_dot in ((0, 0), (-30, -.5), (None, -.8)):
            parts = setting_sun(row, target).split('|')
            self.assertEqual(parts[2:], row.split('|')[2:])
            t = float(parts[1])
            phase = .65 - 2*np.pi*t*(1/1800 + 1/18000)
            self.assertAlmostEqual(.8*np.cos(phase), solar_dot, places=5)
            if target is None:
                self.assertEqual(parts[0], 'drymidnight')
            else:
                self.assertLess(np.sin(phase), 0)  # descending sun
        with self.assertRaises(ValueError):
            setting_sun(row, -70)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "terrain.ephf"
        self.recipe = self.path.with_name("recipe.json")
        self.recipe.write_bytes((TOOLS / "planet_lab/examples/brine.json").read_bytes())
        self.radius = json.loads(self.recipe.read_bytes())["radius_m"]
        self.grid = directions(128)

    def write_field(self, slope=.3, shore=0.):
        # A synthetic meridian coast encoded like a Lab build. No noise bake.
        h = (shore - self.grid[..., 0]) * slope * self.radius
        raw = np.rint((h.clip(-1800, 1800) + 1800) * (65535/3600)).astype("<u2")
        self.path.write_bytes(struct.pack("<4siff", b"EPHF", 128, -1800, 1800)
                              + raw.tobytes() + bytes(4*raw.size))

    def test_walk(self):
        self.write_field()
        photos = survey(self.path)
        self.assertEqual(photos, survey(self.path))
        self.assertTrue(photos.endswith("\n"))
        rows = [line.split("|") for line in photos.splitlines()]
        self.assertEqual([row[0] for row in rows], ["dry", "wade", "dive"])
        for row in rows:
            self.assertEqual(len(row), 9)
            self.assertEqual(row[1:3], ["0", "lab_brine"])
            self.assertTrue(row[5].startswith("at:"))
        eyes = np.array([np.fromstring(row[3], sep=",") for row in rows])
        aims = np.array([np.fromstring(row[5][3:], sep=",") for row in rows])
        np.testing.assert_allclose(eyes[0], coast(self.path), atol=1e-8)
        np.testing.assert_allclose(np.linalg.norm(eyes, axis=1), 1.)
        self.assertTrue(np.all(eyes @ [.796, .605, 0.] > .35))
        self.assertTrue(np.all(np.diff(eyes[:, 0]) > 0))
        self.assertTrue(np.all(aims[:, 0] > eyes[:, 0]))
        self.assertAlmostEqual(np.linalg.norm(eyes[2]-eyes[0])*self.radius, 24, places=3)
        _, field = read_field(self.path)
        floor = _surface(field, eyes, self.radius)
        level = floor + [float(row[4]) for row in rows]
        self.assertGreater(floor[0], 1)
        self.assertTrue(-.85 < floor[1] < -.45 and level[1] > .75)
        self.assertTrue(floor[2] < level[2] < -1.8)
        target = _surface(field, aims[:, :3], self.radius) + aims[:, 3]
        np.testing.assert_allclose(target[:2], .1, atol=.001)
        self.assertLess(target[2], level[2])

    def test_shore_start_uses_the_dry_camera_and_local_time(self):
        self.write_field()
        dry = survey(self.path).splitlines()[0]
        for period, angle in [('sunset', -5), ('night', -28), ('midnight', None), ('day', 0)]:
            xyz, start = shore_start(self.path, period)
            expected = dry if period == 'day' else setting_sun(dry, angle)
            self.assertEqual(start, float(expected.split('|')[1]))
            self.assertEqual(','.join(f'{v:.9f}' for v in xyz), dry.split('|')[3])
        with self.assertRaises(ValueError):
            shore_start(self.path, 'unknown')

    def test_triangle_height(self):
        # Interior points on both sides of the mesh diagonal. A bilinear or
        # Catmull-Rom sample would miss this exact 3D plane intersection.
        field = np.zeros(self.grid.shape[:-1])
        field[2, 71, 62] = 20.
        for i, j in ((70, 62), (71, 61)):
            corners = [(70, 61), (71, 62), (i, j)]
            point = np.mean([self.grid[2, a, b]*(self.radius + field[2, a, b])
                             for a, b in corners], axis=0)
            self.assertAlmostEqual(_surface(field, point, self.radius),
                                   np.linalg.norm(point) - self.radius, places=8)

    def test_coastal_detail_above_water(self):
        design = json.loads(self.recipe.read_bytes())
        design["vista"] = dict(range_m=520, elevation_m=85, aim_m=28, bearing_deg=-70, fov=55)
        field = np.full(self.grid.shape[:-1], -600.)
        original = _photos(design).splitlines()
        corrected = _photos(design, terrain=field).splitlines()
        self.assertEqual(corrected[:2], original[:2])
        before, after = original[2].split("|"), corrected[2].split("|")
        self.assertEqual(before[:4] + before[6:], after[:4] + after[6:])
        self.assertEqual(float(before[4]), 85.)
        self.assertEqual(before[5].rsplit(",", 1)[0], after[5].rsplit(",", 1)[0])
        look = np.fromstring(after[5][3:], sep=",")
        eye = np.fromstring(after[3], sep=",")
        bed = _surface(field, np.array([eye, look[:3]]), self.radius)
        np.testing.assert_allclose(bed + [float(after[4]), look[3]], [85., 28.], atol=.001)

    def test_ridge_clearance(self):
        field = np.full(self.grid.shape[:-1], 12.)
        dirs = self.grid[0, 64, [60, 68]]
        unchanged = safe_detail(field, self.radius, *dirs, 42., 22.)
        np.testing.assert_allclose(unchanged, [42., 22.])
        field[0, :, 64] += 110.
        heights = safe_detail(field, self.radius, *dirs, 42., 22.)
        self.assertGreater(heights[0], 42.)
        self.assertAlmostEqual(heights[0]-heights[1], 20.)
        points = dirs * (self.radius + 12 + np.array(heights)[:, None])
        ray = np.linspace(*points, 4097)
        gap = np.linalg.norm(ray, axis=1) - self.radius - _surface(field, ray, self.radius)
        self.assertGreater(gap.min(), 1.5)

    def test_reject_unusable_coast(self):
        for slope, shore in ((0., 0.), (1., 0.), (.47, -.8)):
            self.write_field(slope, shore)
            with self.assertRaisesRegex(ValueError, "No sunlit"):
                survey(self.path)

    def test_reject_bad_inputs(self):
        self.path.write_bytes(b"EPHF")
        with self.assertRaises(ValueError):
            survey(self.path)
        self.write_field()
        design = json.loads(self.recipe.read_bytes())
        design["id"] = "brine|quit"
        self.recipe.write_text(json.dumps(design), encoding="utf-8")
        with self.assertRaises(ValueError):
            survey(self.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("field", type=Path, help="Planet Lab terrain.ephf")
    parser.add_argument("--survey", action="store_true", help="Emit a three-shot UE PhotoList")
    args = parser.parse_args()
    if args.survey:
        print(survey(args.field), end="")
    else:
        print(",".join(f"{x:.9f}" for x in coast(args.field)))
