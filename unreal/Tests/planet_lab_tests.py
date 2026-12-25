"""Offline contract, terrain, isolation and reproducibility checks."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

TOOLS = Path(__file__).resolve().parents[1] / "Tools"
LAB = TOOLS / "planet_lab"
sys.path[:0] = [str(TOOLS), str(TOOLS / "terrain")]
import cube
from planet_lab import caustics, geology, recipe, terrain_cache
from planet_lab.capture import _photos, check_exposure
from planet_lab.gallery import gallery, launch_options
from planet_lab.__main__ import merge, play_command


def example(name="brine"):
    return recipe.validate(recipe.read(LAB / "examples" / (name + ".json")))


class PlanetLabTests(unittest.TestCase):
    def test_caustic_energy_and_wrapping(self):
        flat = np.zeros((32, 32))
        np.testing.assert_allclose(caustics.irradiance(flat, flat), 1, atol=1e-5)
        y, x = np.indices(flat.shape) * (2*np.pi / len(flat))
        a, b = .2*np.sin(3*x), .17*np.cos(4*y)
        light = caustics.irradiance(a, b)
        self.assertEqual(light.shape, (32, 32, 4))
        self.assertTrue(np.isfinite(light).all() and np.min(light) >= 0)
        np.testing.assert_allclose(light.mean(axis=(0, 1)), 1, atol=1.e-6)
        self.assertGreater(np.std(light[:, :, 2]), .15)
        shifted = caustics.irradiance(np.roll(a, 4, axis=1), b)
        np.testing.assert_allclose(shifted, np.roll(light, 4, axis=1), atol=1.e-5)

    def test_waterline_is_optional_and_independent_of_caustics(self):
        for name in ("ambara", "skael"):
            base = example(name)
            self.assertEqual(base["ecology"].pop("waterline"), "single_layer_water")
            for with_caustics in (True, False):
                if not with_caustics:
                    base["ecology"].pop("caustics")
                old = recipe.key(recipe.validate(base), b"field")
                self.assertNotIn("waterline", base["ecology"])
                for mode in ("depth", "single_layer_water"):
                    variant = recipe.validate(merge(base, {"ecology": {"waterline": mode}}))
                    self.assertNotEqual(recipe.key(variant, b"field"), old)
                for invalid in (None, True, "", "slw"):
                    with self.assertRaisesRegex(ValueError, "waterline"):
                        recipe.validate(merge(base, {"ecology": {"waterline": invalid}}))

    def test_caustics_are_explicit_and_bounded(self):
        base = example("ambara")
        base["ecology"].pop("caustics", None)
        valid = {"tile_m": 6.5, "contrast": .8}
        def style(settings):
            return recipe.validate(merge(base, {"ecology": {"caustics": settings}}))
        self.assertNotEqual(recipe.key(style(valid), b"field"), recipe.key(base, b"field"))
        for chop in (0, .6, 1):
            self.assertNotEqual(recipe.key(style(dict(valid, surface_chop=chop)), b"field"),
                                recipe.key(style(valid), b"field"))
        for invalid in ({"tile_m": 4}, dict(valid, tile_m=0), dict(valid, contrast=1.1),
                        dict(valid, surface_chop=-.01), dict(valid, surface_chop=1.1)):
            with self.assertRaises(ValueError):
                style(invalid)

    def test_gallery_only_offers_surveyed_shores(self):
        root = TOOLS.parent / "Saved/PlanetLab"
        label = "reef_0123456789ab"
        normal = launch_options(root, label, False)
        self.assertIn("play " + label + "</code>", normal)
        self.assertNotIn("--shore", normal)
        self.assertNotIn("--out", normal)
        other = launch_options(root / "Tom's & Li", label, True)
        self.assertIn("Tom&#x27;&#x27;s &amp; Li", other)
        self.assertEqual(other.count("--shore "), 4)
        self.assertIn("--shore midnight", other)

    def test_swash_controls_are_local_to_the_coast(self):
        base = example("ambara")
        base["ecology"].pop("swash", None)
        swash = dict(fade_m=.17, plankton=0)
        style = recipe.validate(merge(base, {"ecology": {"swash": swash}}))
        self.assertEqual(style["ecology"]["swash"], swash)
        self.assertEqual(style["terrain"], base["terrain"])
        self.assertNotEqual(recipe.key(style, b"test"), recipe.key(base, b"test"))
        patchwork = recipe.validate(merge(style, {"ecology": {"swash": {"breakup": 1.}}}))
        self.assertNotEqual(recipe.key(patchwork, b"test"), recipe.key(style, b"test"))
        for invalid in (dict(fade_m=.17), dict(swash, fade_m=0), dict(swash, plankton=1.1),
                        dict(swash, breakup=-.01), dict(swash, breakup=1.1)):
            with self.assertRaises(ValueError):
                recipe.validate(merge(base, {"ecology": {"swash": invalid}}))

    def test_geometry_signature_covers_build_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            for file in ("Binaries/Win64/UnrealEditor-Perihelion.dll",
                         "Binaries/Win64/UnrealEditor-PerihelionEditor.dll", "Config/DefaultEngine.ini"):
                path = project / file
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"v1")
            inputs = [b"field", "lab_a", 5200, dict(seed=300, continents=True), "5.8", False]
            def token(args):
                return terrain_cache.signature(*args, project)
            baseline = token(inputs)
            self.assertEqual(baseline, token(inputs))
            for i, other in enumerate([b"other", "lab_b", 5400, dict(seed=301, continents=True), "5.9", True]):
                modified = inputs.copy()
                modified[i] = other
                self.assertNotEqual(baseline, token(modified))
            path.write_bytes(b"v2")
            self.assertNotEqual(baseline, token(inputs))

    def test_geometry_integrity_and_order(self):
        names = terrain_cache.chunk_names("lab_a", 2)
        self.assertEqual(len(names), 24)
        self.assertEqual(names[1:3], ["SM_lab_a_Terrain_0_1_0", "SM_lab_a_Terrain_0_0_1"])
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name in names:
                path = directory / (name + ".uasset")
                path.write_bytes(name.encode())
            def digest(limits=(-15, 100)):
                return terrain_cache.fingerprint(directory, names, "token", limits)
            valid = digest()
            self.assertNotEqual(valid, digest((-15, 101)))
            with self.assertRaises(ValueError):
                digest((0, float("nan")))
            path.write_bytes(b"changed")
            self.assertNotEqual(valid, digest())
            path.unlink()
            with self.assertRaises(ValueError):
                digest()

    def test_incomplete_shared_directory_is_never_repaired_in_place(self):
        ue, body = Mock(), Mock()
        body.get_editor_property.side_effect = {"body_id": "lab_a", "radius_m": 5400}.__getitem__
        settings = dict(render_chunks_per_face=1, collision_chunks_per_face=0)
        private = "/Game/Perihelion/Lab/a_0123456789ab"
        token = "f" * 64
        with tempfile.TemporaryDirectory() as tmp, patch.object(terrain_cache, "signature", return_value=token):
            ue.Paths.project_dir.return_value = tmp
            ue.SystemLibrary.get_command_line.return_value = ""
            shared = Path(tmp) / "Content/Perihelion/Lab/Shared" / ("Geo_" + token[:24])
            shared.mkdir(parents=True)
            terrain_cache.bake(ue, body, private, b"field", settings)
            ue.PerihelionPlanetBuilder.build_terrain.assert_called_once_with(body, private)
            ue.EditorAssetLibrary.load_asset.assert_not_called()
            body.set_editor_property.assert_not_called()
            self.assertEqual(list(shared.iterdir()), [])

    def test_shared_chunks_attach_only_after_full_validation(self):
        ue, body = Mock(), Mock()
        ue.StaticMesh = Mock
        settings = dict(render_chunks_per_face=1, collision_chunks_per_face=0)
        token = "a" * 64
        private = "/Game/Perihelion/Lab/a_0123456789ab"
        props = dict(body_id="lab_a", radius_m=5400)
        body.get_editor_property.side_effect = props.__getitem__
        body.set_editor_property.side_effect = props.__setitem__
        with tempfile.TemporaryDirectory() as tmp, patch.object(terrain_cache, "signature", return_value=token):
            ue.Paths.project_dir.return_value = tmp
            ue.SystemLibrary.get_command_line.return_value = ""
            shared = "Perihelion/Lab/Shared/Geo_" + token[:24] + "/Terrain"
            directory = Path(tmp) / "Content" / shared
            directory.mkdir(parents=True)
            names = terrain_cache.chunk_names("lab_a", 1) + ["SM_lab_a_Orbital"]
            assets = {}
            for name in names:
                (directory / (name + ".uasset")).write_bytes(name.encode())
                path = f"/Game/{shared}/{name}"
                mesh = assets[path] = Mock()
                mesh.get_path_name.return_value = f"{path}.{name}"
                mesh.get_editor_property.return_value = [None]
                mesh.get_material.return_value = None
            ue.EditorAssetLibrary.load_asset.side_effect = assets.get
            limits = [-31.25, 93.125]
            index = Path(tmp) / "Saved/PlanetLab/Geometry" / (token + ".json")
            index.parent.mkdir(parents=True)
            digest = terrain_cache.fingerprint(directory, names, token, limits)
            index.write_text(json.dumps(dict(digest=digest, heights=limits)), encoding="utf-8")
            chunks = list(assets.values())[:-1]
            builder = ue.PerihelionPlanetBuilder
            chunks[-1].get_material.return_value = object()
            terrain_cache.bake(ue, body, private, b"field", settings)
            builder.build_terrain.assert_called_once_with(body, private)
            body.set_editor_property.assert_not_called()
            chunks[-1].get_material.return_value = None
            terrain_cache.bake(ue, body, private, b"field", settings)
            self.assertEqual(props["terrain_chunks"], chunks)
            self.assertEqual([props["terrain_min_m"], props["terrain_max_m"]], limits)
            builder.build_orbital_terrain.assert_called_once_with(body, private)
            builder.build_terrain.assert_called_once()

    def test_cloud_front_is_optional_and_local(self):
        design = dict(example(), clouds=.24, air=.6)
        self.assertEqual(recipe.front_cloud_parameters(design), {})
        front = dict(extinction_per_m=.016, billow_m=1450, longitude_deg=-72)
        styled = recipe.validate(dict(design, front_clouds=front))
        self.assertEqual(recipe.front_cloud_parameters(styled), {"Density": .016, "Billow": 1450.})
        storms = recipe.validate(dict(styled, front_clouds=dict(front, weather_seed=0, twilight_ev=13.5)))
        self.assertEqual(recipe.front_cloud_parameters(storms), recipe.front_cloud_parameters(styled))
        for fade in (0., .5, 1.):
            variant = recipe.validate(dict(styled, front_clouds=dict(front, limb_fade=fade)))
            self.assertEqual(recipe.front_cloud_parameters(variant),
                             dict(recipe.front_cloud_parameters(styled), LimbFade=fade))
            self.assertNotEqual(recipe.key(styled, b'field'), recipe.key(variant, b'field'))
        early = recipe.validate(dict(styled, front_clouds=dict(front, limb_fade=1., limb_clearance_r=.055)))
        self.assertEqual(recipe.front_cloud_parameters(early),
                         dict(recipe.front_cloud_parameters(styled), LimbFade=1., LimbClearanceR=.055))
        self.assertNotEqual(recipe.key(variant, b'field'), recipe.key(early, b'field'))
        self.assertEqual(geology.encode(geology.generate(storms, 64)[0]),
                         geology.encode(geology.generate(design, 64)[0]))
        self.assertNotEqual(recipe.key(styled, b'field'), recipe.key(design, b'field'))
        for change in (dict(clouds=0), dict(front_clouds={}),
                       dict(front_clouds=dict(front, billow_m=320, wisp_m=340)),
                       dict(front_clouds=dict(front, softness=0)),
                       dict(front_clouds=dict(front, longitude_deg=181)),
                       dict(front_clouds=dict(front, weather_seed=3.5)),
                       dict(front_clouds=dict(front, twilight_ev=17)),
                       dict(front_clouds=dict(front, limb_fade=1.01)),
                       dict(front_clouds=dict(front, limb_fade=-.01)),
                       dict(front_clouds=dict(front, limb_clearance_r=.055)),
                       dict(front_clouds=dict(front, limb_fade=0., limb_clearance_r=.055)),
                       dict(front_clouds=dict(front, limb_fade=1., limb_clearance_r=.02)),
                       dict(front_clouds=dict(front, limb_fade=1., limb_clearance_r=.45)),
                       dict(front_clouds=dict(front, erosion=float("nan"))),
                       dict(front_clouds=dict(front, Debug=1))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                recipe.validate(dict(styled, **change))

    def test_exposure_flags_blank_or_clipped_views(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for view, color in (("detail", (3, 40, 61)), ("dive", (0, 1, 1)), ("wade", (255, 255, 255))):
                Image.new("RGB", (16, 16), color).save(root / (view + ".png"))
            stats = check_exposure(root, ("detail", "dive", "wade"))
            self.assertIn("low_contrast", stats["detail"]["warnings"])
            self.assertIn("too_dark", stats["dive"]["warnings"])
            self.assertIn("clipped_highlights", stats["wade"]["warnings"])

    def test_play_uses_only_matching_rocky_map(self):
        with tempfile.TemporaryDirectory() as tmp, patch("planet_lab.__main__.PROJECT", Path(tmp)):
            root = Path(tmp)
            editor = root / 'editor.exe'
            editor.touch()
            with self.assertRaises(ValueError):
                play_command(editor, root, '../System')
            for name in ('koru', 'soryn', 'orison'):
                design = example(name)
                label = recipe.key(design, b'field')
                level = recipe.map_path(label)
                folder = root / label
                folder.mkdir()
                (folder / 'recipe.json').write_text(json.dumps(design), encoding='utf-8')
                (folder / 'build.json').write_text(json.dumps({'map': level}))
                (folder / 'terrain.ephf').write_bytes(b'field')
                if 'gas' in design:
                    with self.assertRaises(ValueError):
                        play_command(editor, root, label)
                    continue
                with self.assertRaises(ValueError):
                    play_command(editor, root, label)
                local_map = root / 'Content' / (level.removeprefix('/Game/') + '.umap')
                local_map.parent.mkdir(parents=True)
                local_map.touch()
                args = play_command(editor, root, label)
                self.assertEqual(args[2:4], [level, '-game'])
                self.assertTrue(args[-1].endswith('StartBody=lab_' + name))
                self.assertFalse(any('Photo' in a or 'Drive' in a or 'RenderOffscreen' in a for a in args))
                with patch("planet_lab.coast.shore_start", return_value=((.8, .6, 0.), 386.25)):
                    shore = play_command(editor, root, label, 'night')
                self.assertEqual(shore[:-2], args[:-1])
                self.assertEqual(shore[-2], '-PerihelionStart=0.800000000,0.600000000,0.000000000')
                self.assertIn('StartBody=lab_' + name + ',', shore[-1])
                self.assertTrue(shore[-1].endswith('StartTimeSeconds=386.250000'))
                (folder / 'terrain.ephf').write_bytes(b'changed')
                with self.assertRaises(ValueError):
                    play_command(editor, root, label)

    def test_bad_ai_input(self):
        for patch in ({"id": "../System"}, {"id": "a|QUIT"}, {"id": "x\n"},
                      {"version": True}, {"seed": True}, {"radius_m": float("nan")},
                      {"sea_fraction": float("inf")}, {"air": 0}, {"terrain": {"ridges": 2}},
                      {"palette": {"low": "float3(1,0,0)"}}, {"landmarks": []}, {"asset": "System"},
                      {"landmarks": [{**example()["landmarks"][0], "direction": [0, 0, 0]}]}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                recipe.validate(merge(example(), patch))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "duplicate.json"
            path.write_text('{"seed": 1, "seed": 2}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                recipe.read(path)

    def test_game_inputs(self):
        original = example()
        edited = merge(original, {"brief": "text|\nquit", "name": "Star|0|exit", "palette": {"low": "#000000"}})
        recipe.validate(edited)
        self.assertNotEqual(original["palette"], edited["palette"])
        self.assertEqual(_photos(original), _photos(edited))
        self.assertTrue(all(len(line.split("|")) == 9 for line in _photos(edited).splitlines()))
        self.assertTrue(recipe.map_path(recipe.key(edited, b"data")).startswith("/Game/Perihelion/Lab/"))
        self.assertNotEqual(recipe.key(edited, b"data"), recipe.key(original, b"data"))

    def test_roundtrip_and_weld(self):
        n = 128
        j, i, inverse, _ = cube.edge_indices(n)
        for name in ("brine", "iris", "cinder"):
            design = example(name)
            fields, metrics = geology.generate(design, n)
            blob = geology.encode(fields)
            magic, resolution, lo, hi = struct.unpack_from("<4siff", blob)
            self.assertEqual((magic, resolution), (b"EPHF", n))
            self.assertAlmostEqual(metrics["sea_fraction"], design["sea_fraction"], delta=.001)
            offset = 16
            for k in ("height", "flow", "young", "ice", "cover"):
                shape = fields[k].shape
                self.assertEqual(shape, (6, n+1, n+1))
                stored = np.frombuffer(blob, "<u2" if k == "height" else "u1",
                                       count=np.prod(shape), offset=offset).reshape(shape)
                offset += stored.nbytes
                samples = stored[:, j, i].ravel()
                first = np.unique(inverse, return_index=True)[1]
                np.testing.assert_array_equal(samples, samples[first][inverse])
                if k == "height":
                    decoded = lo + (hi - lo) * stored.astype(float) / 65535
                    np.testing.assert_allclose(decoded, fields[k], atol=.03)
                else:
                    np.testing.assert_allclose(stored / 255, fields[k], atol=.002)
            self.assertEqual(offset, len(blob))

    def test_selective_edits(self):
        original = example("iris")

        def bake(patch):
            return geology.encode(geology.generate(recipe.validate(merge(original, patch)), 64)[0])

        data = bake({})
        self.assertEqual(data, bake({"glow": .6, "palette": {"ice": "#fdfded"}}))
        self.assertNotEqual(data, bake({"seed": 700}))
        self.assertNotEqual(data, bake({"terrain": {"warp": .93}}))
        self.assertEqual(data, bake({}))

    def test_erosion_is_opt_in_and_preserves_the_coast_budget(self):
        design = example("koru")
        baseline, _ = geology.generate(design, 64)
        off, _ = geology.generate(merge(design, {"terrain": {"erosion": 0}}), 64)
        self.assertEqual(geology.encode(baseline), geology.encode(off))
        wet = recipe.validate(merge(design, {"terrain": {"erosion": .85}}))
        fields, metrics = geology.generate(wet, 64)
        self.assertAlmostEqual(metrics["sea_fraction"], design["sea_fraction"], delta=.0003)
        self.assertGreater(np.max(abs(fields["height"] - baseline["height"])), 1)
        self.assertGreater(fields["flow"].max(), .15)
        for k, field in fields.items():
            np.testing.assert_array_equal(field, cube.weld(field.copy()), err_msg=k)
        self.assertEqual(geology.encode(fields), geology.encode(geology.generate(wet, 64)[0]))
        with self.assertRaisesRegex(ValueError, "sea outlet"):
            recipe.validate(dict(wet, sea_fraction=0))

    def test_fractures_preserve_the_seabed_and_walkable_beach(self):
        base = example("koru")
        a = geology.generate(base, 64)[0]["height"]
        fractured = recipe.validate(merge(base, {"terrain": {"fractures": 1.}}))
        b = geology.generate(fractured, 64)[0]["height"]
        np.testing.assert_array_equal(a[a <= 5], b[a <= 5])
        np.testing.assert_array_equal(a > 0, b > 0)
        np.testing.assert_array_equal(b, cube.weld(b.copy()))
        self.assertGreater(np.max(abs(a-b)), 2.)
        with self.assertRaises(ValueError):
            recipe.validate(merge(base, {"ecology": {"substrate": "unknown"}}))

    def test_local_feature_has_no_antipodal_copy(self):
        original = example("iris")
        feature = {**original["landmarks"][0], "direction": [1, 0, 0], "radius_deg": 18}
        a = geology.generate(merge(original, {"landmarks": [feature]}), 64)[0]["height"]
        b = geology.generate(merge(original, {"landmarks": [{**feature, "kind": "mesa"}]}), 64)[0]["height"]
        np.testing.assert_array_equal(a[1:], b[1:])
        self.assertGreater(np.max(abs(a[0] - b[0])), 100)

    def test_trace_width_preserves_topography(self):
        design = example("porcelain")

        def fields(width):
            feature = {**design["landmarks"][0], "accent_width": width}
            edited = recipe.validate(merge(design, {"landmarks": [feature]}))
            return geology.generate(edited, 128)[0]

        narrow, wide = fields(.5), fields(1.8)
        np.testing.assert_array_equal(narrow["height"], wide["height"])
        self.assertGreater(wide["young"].sum(), 2 * narrow["young"].sum())
        with self.assertRaises(ValueError):
            fields(-1)

    def test_cli_candidate_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [sys.executable, str(LAB), "draft", "--size", "128", "--out", tmp]
            def run(*args):
                lines = subprocess.check_output([*cmd, *args], encoding="utf-8").splitlines()
                return [json.loads(s) for s in lines]

            a, b = run(str(LAB / "examples/brine.json"), "--count", "2")
            self.assertNotEqual(a["key"], b["key"])
            with Image.open(b["study"]) as study:
                self.assertEqual(study.size, (1024, 512))
                self.assertGreater(float(np.asarray(study).std()), 10)
            self.assertEqual(b, run(b["recipe"])[0])
            self.assertFalse((Path(a["folder"]) / "build.json").exists())
            html = gallery(Path(tmp), [a["key"], b["key"]]).read_text(encoding="utf-8")
            self.assertIn(f'{a["key"]}/study.png', html)
            self.assertNotIn("orbit.png", html)
            with self.assertRaises(ValueError):
                gallery(Path(tmp), ["../outside"])


if __name__ == "__main__":
    unittest.main()
