"""Run with Python from the terrain environment. Real bakes are checked when available."""
from pathlib import Path
import struct
import sys
import unittest

import numpy as np
from scipy import ndimage

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "Tools/terrain"))
import cube


def check_edges(field):
    n = field.shape[1] - 1
    j, i, inverse, counts = cube.edge_indices(n)
    assert len(counts) == 12 * (n - 1) + 8
    assert (counts == 3).sum() == 8 and (counts == 2).sum() == 12 * (n - 1)
    values = field[:, j, i].ravel()
    lo = np.full(len(counts), np.inf)
    hi = np.full(len(counts), -np.inf)
    np.minimum.at(lo, inverse, values)
    np.maximum.at(hi, inverse, values)
    return np.count_nonzero(hi != lo)


def read_fields(path):
    data = path.read_bytes()
    magic, n, low, high = struct.unpack_from("<4siff", data)
    count = 6 * (n + 1)**2
    assert magic == b"EPHF" and len(data) == 16 + count * 6 and low < high
    shape = (6, n+1, n+1)
    yield np.frombuffer(data, "<u2", count, 16).reshape(shape)
    yield from np.frombuffer(data, "u1", offset=16+2*count).reshape(4, *shape)


class PlanetFields(unittest.TestCase):
    def test_alabaster_late_deposits(self):
        import alabaster as a
        # One cross section of the bank, plus an unrelated deep ocean point.
        points = [a.around(a.LACE_C, r / a.RADIUS_M, 0.2) for r in range(450, 1100, 10)]
        dirs = np.tile(np.array(points + [a.ISO_A]), (6, 1, 1, 1))
        h = np.full(dirs.shape[:-1], -15, dtype=np.float32)
        kind = np.zeros_like(h, dtype=np.int8)
        flow = np.zeros_like(h)
        a.finish_coast(dirs, h, kind, flow, a.ATOLLS, a.SCAR_A, a.SCAR_B)
        self.assertGreater(h.max(), -7)
        self.assertTrue((kind == a.REEF).any())
        self.assertTrue((h[:, :, -1] == -15).all())
        self.assertTrue(np.isfinite(h).all())

    def test_topology(self):
        for n in (8, 31, 256):
            xyz = cube.directions(n)
            for axis in range(3):
                self.assertEqual(check_edges(xyz[..., axis].round(10)), 0)
            raw = np.random.default_rng(1).random(xyz.shape[:-1])
            welded = cube.weld(raw.copy())
            self.assertEqual(check_edges(welded), 0)
            np.testing.assert_array_equal(raw[:, 1:-1, 1:-1], welded[:, 1:-1, 1:-1])

    def test_filter_reads_neighbour(self):
        # The row just inside +Y is adjacent to the right edge of +X.
        values = np.zeros((6, 33, 33), np.float32)
        values[2, 31, 16] = 1
        filtered = cube.filter_faces(values, 4, lambda a: ndimage.gaussian_filter(a, 1))
        self.assertGreater(filtered[0, 16, 31], 0)
        self.assertEqual(check_edges(filtered), 0)
        peak = cube.filter_faces(values, 1, lambda a: ndimage.maximum_filter(a, size=3))
        self.assertEqual(peak[0, 16, 32], 1)
        self.assertEqual(check_edges(peak), 0)
        self.assertEqual(np.count_nonzero(peak), 12)

    def test_baked_fields(self):
        files = list((PROJECT / "SourceAssets").glob("*/*.ephf"))
        if not files:
            self.skipTest("No local EPHF bakes")
        for path in files:
            with self.subTest(path=path.name):
                counts = [check_edges(field) for field in read_fields(path)]
                self.assertEqual(counts, [0] * 5)


if __name__ == "__main__":
    unittest.main()
