"""Independent sign, daily gross split, coverage and resume fixtures."""
import datetime as dt
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

import numpy as np

import daily_flevo as df


def write_idf(path, values, xmin=0.0, ymax=500.0, dx=250.0,
              dy=250.0, nodata=-9999.0):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    values = np.asarray(values, dtype="<f4")
    ny, nx = values.shape
    header = (struct.pack("<3i", 1271, nx, ny) +
              struct.pack("<7f", xmin, xmin + nx * dx,
                          ymax - ny * dy, ymax, 0.0, 10.0, nodata) +
              b"\x00\x00\x00\x00" + struct.pack("<2f", dx, dy))
    path.write_bytes(header + values.tobytes())


def build_year(root, year=2000):
    for stamp in df.dates_in_year(year):
        if stamp.endswith("0101"):
            fo, fc, r = (10.0, -6.0), (5.0, -2.0), (-2.0, 1.0)
        elif stamp.endswith("0102"):
            fo, fc, r = (-8.0, 6.0), (-3.0, 2.0), (4.0, -1.0)
        else:
            fo, fc, r = (0.0, 0.0), (0.0, 0.0), (-9999.0, -9999.0)
        for folder, prefix, values in (
            ("bdgflf", "bdgflf", fo),
            ("bdgflf/diepe_slootkwel_gecorrigeerd", "bdgflf", fc),
            ("bdgriv", "bdgriv_sys1", r),
        ):
            write_idf(root / folder / (prefix + "_" + stamp + "000000_l1.IDF"),
                      [[values[0], -9999.0], [-9999.0, values[1]]])


class DailySplitTests(unittest.TestCase):
    def test_sign_reversal_is_preserved_and_compensated(self):
        result = df.split_day(np.array([10., -6., 0.]),
                              np.array([5., -2., 0.]),
                              np.array([-2., 1., 0.]))
        np.testing.assert_array_equal(result["orig_kwel"], [10., 0., 0.])
        np.testing.assert_array_equal(result["orig_wegzijging"], [0., 6., 0.])
        np.testing.assert_array_equal(result["corr_kwel"], [5., 0., 0.])
        np.testing.assert_array_equal(result["corr_wegzijging"], [0., 2., 0.])
        np.testing.assert_array_equal(result["corr_riv1_in"], [3., 0., 0.])
        np.testing.assert_array_equal(result["corr_riv1_out"], [0., 3., 0.])
        np.testing.assert_array_equal(result["switch_count"], [1, 1, 0])
        np.testing.assert_array_equal(result["changed"], [True, True, False])

    def test_missing_daily_value_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Niet-eindige"):
            df.split_day([0.], [float("nan")], [1.])

    def test_year_dates_include_leapday_and_climate_length(self):
        dates = [s for y in range(1991, 2021) for s in df.dates_in_year(y)]
        self.assertEqual(len(dates), 10958)
        self.assertIn("20000229", dates)
        self.assertNotIn("19000229", list(df.dates_in_year(1900)))


class CompleteSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "modflow"
        build_year(self.root)
        self.ids, self.x, self.y = np.array([7, 3]), np.array([125., 375.]), np.array([375., 125.])
        self.cache = Path(self.tmp.name) / "cache"

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self):
        return df.preflight(self.root, self.ids, self.x, self.y, 2000, 2000, progress=None)

    def test_full_year_daily_gross_split_and_safe_resume(self):
        plan = self.plan()
        self.assertEqual(plan.metadata["source_count"], 1098)
        result = df.compute(plan, self.cache, progress=None)
        a = result["arrays"]
        expected = {
            "orig_kwel": [10., 6.], "orig_wegzijging": [8., 6.],
            "orig_riv1_in": [4., 1.], "orig_riv1_out": [2., 1.],
            "corr_kwel": [5., 2.], "corr_wegzijging": [3., 2.],
            "corr_riv1_in": [3., 3.], "corr_riv1_out": [1., 3.],
            "changed_days": [2, 2], "switch_count": [2, 2],
        }
        for key, values in expected.items():
            np.testing.assert_array_equal(a[key], values, err_msg=key)
        self.assertEqual(result["metadata"]["created_years"], 1)
        self.assertEqual(result["metadata"]["max_accumulated_compensation_roundoff_m3"], 0.)
        receipt = json.loads((self.cache / "FLEVO_2000.json").read_text())
        self.assertEqual(len(receipt["sources"]), 1098)
        self.assertTrue(all(len(s["sha256"]) == 64 for s in receipt["sources"]))
        with mock.patch.object(df, "read_source", side_effect=AssertionError("must reuse")):
            repeated = df.compute(self.plan(), self.cache, progress=None)
        self.assertEqual(repeated["metadata"]["reused_years"], 1)
        np.testing.assert_array_equal(repeated["arrays"]["orig_kwel"], expected["orig_kwel"])
        # Removing the working directory succeeds immediately; no open NPZ/IDF handles.
        for p in self.cache.iterdir():
            p.unlink()
        self.cache.rmdir()

    def test_missing_source_fails_before_any_cache(self):
        (self.root / "bdgflf/diepe_slootkwel_gecorrigeerd/bdgflf_20000601000000_l1.IDF").unlink()
        with self.assertRaisesRegex(FileNotFoundError, "ontbreken"):
            self.plan()
        self.assertFalse(self.cache.exists())

    def test_duplicate_date_rejected(self):
        p = self.root / "bdgflf/bdgflf_20000101000000_l1.IDF"
        p.with_name("BDGFLF_20000101_l1.idf").write_bytes(p.read_bytes())
        with self.assertRaisesRegex(ValueError, "Dubbele dagbron"):
            self.plan()

    def test_flf_nodata_and_unexpected_riv_nan_are_rejected(self):
        path = self.root / "bdgflf/diepe_slootkwel_gecorrigeerd/bdgflf_20000101000000_l1.IDF"
        write_idf(path, [[-9999., 0.], [0., -2.]])
        with self.assertRaisesRegex(ValueError, "FLF NoData"):
            df.compute(self.plan(), self.cache, progress=None)
        write_idf(path, [[5., 0.], [0., -2.]])
        write_idf(self.root / "bdgriv/bdgriv_sys1_20000101000000_l1.IDF",
                  [[float("nan"), 0.], [0., 1.]])
        with self.assertRaisesRegex(ValueError, "Ongeldige IDF-flux"):
            df.compute(self.plan(), self.cache, progress=None)

    def test_cropped_riv_package_coverage_is_zero_outside(self):
        for stamp in df.dates_in_year(2000):
            write_idf(self.root / "bdgriv" / ("bdgriv_sys1_" + stamp + "000000_l1.IDF"), [[0.]])
        result = df.compute(self.plan(), self.cache, progress=None)
        np.testing.assert_array_equal(result["arrays"]["orig_riv1_in"], [0., 0.])
        np.testing.assert_array_equal(result["arrays"]["orig_riv1_out"], [0., 0.])
        np.testing.assert_array_equal(result["arrays"]["corr_riv1_in"], [5., 4.])
        np.testing.assert_array_equal(result["arrays"]["corr_riv1_out"], [5., 4.])

    def test_changed_source_is_not_reused_and_orphan_checkpoint_recovers(self):
        df.compute(self.plan(), self.cache, progress=None)
        changed = self.root / "bdgflf/diepe_slootkwel_gecorrigeerd/bdgflf_20000101000000_l1.IDF"
        write_idf(changed, [[4., 0.], [0., -2.]])
        result = df.compute(self.plan(), self.cache, progress=None)
        self.assertEqual(result["metadata"]["created_years"], 1)
        np.testing.assert_array_equal(result["arrays"]["corr_kwel"], [4., 2.])
        (self.cache / "FLEVO_2000.json").unlink()
        recovered = df.compute(self.plan(), self.cache, progress=None)
        self.assertEqual(recovered["metadata"]["created_years"], 1)
        self.assertTrue((self.cache / "FLEVO_2000.json").is_file())

    def test_change_after_preflight_is_detected(self):
        plan = self.plan()
        path = self.root / "bdgflf/bdgflf_20000101000000_l1.IDF"
        write_idf(path, [[9., 0.], [0., -6.]])
        with self.assertRaisesRegex(RuntimeError, "Bron gewijzigd na"):
            df.compute(plan, self.cache, progress=None)

    def test_shifted_cell_centres_rejected(self):
        with self.assertRaisesRegex(ValueError, "SVAT-centra"):
            df.preflight(self.root, self.ids, self.x + 1.0, self.y, 2000, 2000, progress=None)


if __name__ == "__main__":
    unittest.main()
