"""Offline contract, terrain, isolation and reproducibility checks."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

TOOLS = Path(__file__).resolve().parents[1] / "Tools"
LAB = TOOLS / "planet_lab"
sys.path[:0] = [str(TOOLS), str(TOOLS / "terrain")]
import cube
from planet_lab import geology, recipe
from planet_lab.capture import _photos
from planet_lab.gallery import gallery
from planet_lab.__main__ import merge, play_command


def example(name="brine"):
    return recipe.validate(recipe.read(LAB / "examples" / (name + ".json")))


class PlanetLabTests(unittest.TestCase):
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
