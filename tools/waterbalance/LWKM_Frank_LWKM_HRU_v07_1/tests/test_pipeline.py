"""Synthetic end-to-end CSV -> daily correction -> four tables integration.

The fixture has three distinct MODFLOW cells, unequal true SVAT areas and one
fixed HRU. It includes a direction reversal, a gross correction with zero net
change and a completely unchanged member. CSV input orders deliberately differ.
"""
import csv
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

import daily_flevo as daily
import frank_lwkm_hru as pipeline
from schema import HEADERS, ID, COUNT, AREA, FLAG, REGION, NET, NUMERIC_COLUMNS, MF_COLUMNS


def write_idf(path, values):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.asarray(values, dtype="<f4")
    ny, nx = data.shape
    header = (struct.pack("<3i", 1271, nx, ny) +
              struct.pack("<7f", 0., nx * 250., 500. - ny * 250., 500., -10., 10., -9999.) +
              b"\0\0\0\0" + struct.pack("<2f", 250., 250.))
    path.write_bytes(header + data.tobytes())


def build_idfs(root):
    for stamp in daily.dates_in_year(2000):
        if stamp.endswith("0101"):
            fo = [[10., 1.], [-9999., -6.]]
            fc = [[4., 1.], [-9999., -2.]]
            ri = [[-2., -1.], [-9999., 1.]]
        elif stamp.endswith("0102"):
            fo = [[-8., 0.], [-9999., 6.]]
            fc = [[-3., 0.], [-9999., 2.]]
            ri = [[4., 0.], [-9999., -1.]]
        else:
            fo = fc = [[0., 0.], [-9999., 0.]]
            ri = [[-9999., -9999.], [-9999., -9999.]]
        for folder, prefix, values in (
            ("bdgflf", "bdgflf", fo),
            ("bdgflf/diepe_slootkwel_gecorrigeerd", "bdgflf", fc),
            ("bdgriv", "bdgriv_sys1", ri),
        ):
            write_idf(root / folder / (prefix + "_" + stamp + "000000_l1.IDF"), values)


def write_csv(path, columns, rows):
    with Path(path).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, columns, delimiter=",")
        w.writeheader()
        w.writerows(rows)


def read_rows(path):
    with Path(path).open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter=",")
        assert reader.fieldnames == HEADERS
        return list(reader)


class PipelineIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.modflow = self.dir / "modflow"
        build_idfs(self.modflow)
        schemas = {10: {"HRU": "10", "N": "3", "svat_repr": "7",
                        "lu2": "1", "lu4": "1", "grondsoort2": "2",
                        "grondsoort4": "3", "pawn21": "10", "bodem370": "99", "Gt_LHM43": "4"}}
        self.ref = pipeline.Reference([7, 3, 9], [10, 10, 10],
                                      [125., 375., 375.], [375., 125., 375.],
                                      [12500., 50000., 10000.], schemas, {})
        self.base = self.dir / "existing_v06.csv"
        self.audit = self.dir / "original_audit.csv"
        self.rows = {}
        self.audit_rows = {}
        gross = {
            7: (10., 8., 4., 2.),
            3: (6., 6., 1., 1.),
            9: (1., 0., 0., 1.),
        }
        for i, sid in enumerate(self.ref.ids.tolist()):
            area = float(self.ref.historical_area[i])
            row = {name: "0" for name in HEADERS}
            row.update({ID: str(sid), COUNT: "1", AREA: str(area), FLAG: "", REGION: "2" if sid != 3 else "1",
                        "Landuse LHM (22)": "1", "Landuse ANIMO (4 tekst)": "Grasland, categorie 1",
                        "LU4": "1", "LU2": "1", "Bodem370": "99", "Bodem79": "79",
                        "Pawn21": "10", "Grondsoort4": "3", "Grondsoort 2": "2", "Gtnr": "4",
                        "Kwelklasse4": "2"})
            ghg, glg = (0.2, 1.2) if sid == 7 else ((0.5, 1.5) if sid == 3 else (0.1, 0.9))
            row.update({"GHG m-mv": str(ghg), "GLG m-mv": str(glg),
                        "GG ((GHG+GLG)/2)": str((ghg + glg) / 2),
                        "Dynamiek (GLG-GHG)": str(glg - ghg),
                        HEADERS[17]: str(ghg - 0.05), HEADERS[18]: str(glg + 0.2),
                        "Neerslag (mm/j)": str([800., 600., 700.][i]),
                        "Evapotranspiratie": str(350. + i),
                        "QModF": str(-20. - i),
                        "Bergingsverandering (MetaSWAP)": str(i - 1.),
                        "Waterbalansfout MetaSWAP": str(0.1 * i),
                        "Waterbalansfout overall": str(3. - i)})
            kwel, weg, rin, rout = gross[sid]
            riv4in, riv4out = 3., 7.
            factor = 1000. / area
            row["Kwel"] = str(kwel * factor)
            row["Wegzijging"] = str(weg * factor)
            row[NET] = str((kwel - weg) * factor)
            row["Fldrin1"] = str((rin + riv4in) * factor)
            row["Fldrou1"] = str((rout + riv4out) * factor)
            for j in range(2, 6):
                row["Fldrou" + str(j)] = str(float(j))
            row["Fldrin2"], row["Fldrin345"] = "3", "1"
            row["Ontwatering"] = str(sum(float(row["Fldrou" + str(j)]) for j in range(1, 6)))
            row["Infiltratie"] = str(sum(float(row[k]) for k in ("Fldrin1", "Fldrin2", "Fldrin345")))
            self.rows[sid] = row
            self.audit_rows[sid] = {
                "SVAT": str(sid), "Opp_svat_m2": str(area),
                "X_RD": str(self.ref.x[i]), "Y_RD": str(self.ref.y[i]),
                "FLF_KWEL_m3": str(kwel), "FLF_WEGZIJGING_m3": str(weg),
                "RIV_SYS1_INFILTRATIE_m3": str(rin), "RIV_SYS1_ONTWATERING_m3": str(rout),
                "RIV_SYS4_INFILTRATIE_m3": str(riv4in), "RIV_SYS4_ONTWATERING_m3": str(riv4out),
            }
        write_csv(self.base, HEADERS, [self.rows[sid] for sid in [9, 7, 3]])
        write_csv(self.audit, list(self.audit_rows[7]), [self.audit_rows[sid] for sid in [3, 9, 7]])

    def tearDown(self):
        self.temp.cleanup()

    def test_real_daily_sources_generate_four_matching_tables(self):
        before = {p: p.read_bytes() for p in (self.base, self.audit)}
        checked = pipeline.inspect_sources(self.base, self.audit, self.ref, years=1,
                                           expected_rows=3, progress=lambda _: None)
        plan = daily.preflight(self.modflow, self.ref.ids, self.ref.x, self.ref.y,
                               start_year=2000, end_year=2000, progress=None)
        result = daily.compute(plan, self.dir / "cache", progress=None)
        arrays = result["arrays"]
        validation = pipeline.validate_daily(arrays, checked, self.ref)
        self.assertEqual(validation["changed_svats"], 2)
        self.assertAlmostEqual(validation["delta_flf_m3_30y"], -1.)
        self.assertAlmostEqual(validation["delta_riv1_m3_30y"], 1.)
        destination = self.dir / "four_tables"
        reports = pipeline.write_tables(destination, self.base, self.ref, checked, arrays,
                                        years=1, days=366, progress=lambda _: None)
        self.assertEqual(len(reports["outputs"]), 4)
        outputs = [read_rows(destination / name) for name in pipeline.OUTPUT_NAMES]
        raw, corrected = ({int(row[ID]): row for row in rows} for rows in outputs[:2])
        raw_hru, corrected_hru = outputs[2][0], outputs[3][0]
        for sid in (7, 3, 9):
            self.assertEqual(raw[sid], {**self.rows[sid], FLAG: "0"})
            self.assertEqual(corrected[sid][FLAG], "0" if sid == 9 else "1")
            for field in HEADERS[13:19] + ["QModF", "Waterbalansfout MetaSWAP", "Waterbalansfout overall"]:
                self.assertEqual(corrected[sid][field], self.rows[sid][field])
        self.assertEqual(corrected[9], raw[9])
        # The changing cell with nonzero net correction has the equal RIV1 counterpart.
        self.assertAlmostEqual((float(corrected[7][NET]) - float(raw[7][NET])) * 12.5, -1.)
        riv_delta = ((float(corrected[7]["Fldrin1"]) - float(corrected[7]["Fldrou1"])) -
                     (float(raw[7]["Fldrin1"]) - float(raw[7]["Fldrou1"]))) * 12.5
        self.assertAlmostEqual(riv_delta, 1.)
        # Gross directions still change for SVAT 3 although its net correction cancels.
        self.assertEqual(float(corrected[3][NET]), float(raw[3][NET]))
        self.assertNotEqual(float(corrected[3]["Kwel"]), float(raw[3]["Kwel"]))
        self.assertEqual(corrected[3][FLAG], "1")
        self.assertEqual(raw_hru[ID], "10")
        self.assertEqual(raw_hru[COUNT], "3")
        self.assertEqual(float(raw_hru[AREA]), 72500.)
        self.assertEqual(raw_hru[FLAG], "0")
        self.assertEqual(corrected_hru[FLAG], "1")
        self.assertEqual(raw_hru[REGION], "1|2")
        self.assertEqual(raw_hru["Landuse ANIMO (4 tekst)"], "Grasland, categorie 1")
        for rows, hru in ((raw, raw_hru), (corrected, corrected_hru)):
            for field in NUMERIC_COLUMNS:
                volume = sum(float(row[field]) * float(row[AREA]) / 1000. for row in rows.values())
                hru_volume = float(hru[field]) * float(hru[AREA]) / 1000.
                self.assertAlmostEqual(hru_volume, volume, delta=max(1e-10, abs(volume) * 2e-12), msg=field)
        for p, data in before.items():
            self.assertEqual(p.read_bytes(), data)
        for name in pipeline.OUTPUT_NAMES:
            with (destination / name).open("r", encoding="utf-8", newline="") as f:
                reader = csv.reader(f, delimiter=",")
                self.assertEqual(next(reader), HEADERS)
                self.assertTrue(all(len(row) == 49 for row in reader))
            self.assertNotIn(";", (destination / name).read_text())

    def test_wrong_audit_or_wrong_old_daily_total_rejected(self):
        self.audit_rows[7]["RIV_SYS1_ONTWATERING_m3"] = "999"
        write_csv(self.audit, list(self.audit_rows[7]), self.audit_rows.values())
        with self.assertRaisesRegex(ValueError, "Fldrou1 broncontrole"):
            pipeline.inspect_sources(self.base, self.audit, self.ref, years=1, expected_rows=3)
        self.audit_rows[7]["RIV_SYS1_ONTWATERING_m3"] = "2"
        write_csv(self.audit, list(self.audit_rows[7]), self.audit_rows.values())
        checked = pipeline.inspect_sources(self.base, self.audit, self.ref, years=1, expected_rows=3)
        plan = daily.preflight(self.modflow, self.ref.ids, self.ref.x, self.ref.y, 2000, 2000, progress=None)
        result = daily.compute(plan, self.dir / "cache", progress=None)
        result["arrays"]["orig_kwel"][0] += 1.
        with self.assertRaisesRegex(ValueError, "Herlezen dagbronnen versus oorspronkelijke audit"):
            pipeline.validate_daily(result["arrays"], checked, self.ref)

    def test_large_svat_areas_are_preserved_and_reported_through_four_tables(self):
        # Two oversized source areas, one exact full-cell area. The oversized
        # third cell has no flux correction and must keep correction flag 0.
        actual_areas = {7: 75000., 3: 62500., 9: 87500.}
        for sid, area in actual_areas.items():
            row = self.rows[sid]
            old_area = float(row[AREA])
            for field in MF_COLUMNS + ['Waterbalansfout overall']:
                row[field] = str(float(row[field]) * old_area / area)
            row[AREA] = str(area)
            self.audit_rows[sid]['Opp_svat_m2'] = str(area)
        write_csv(self.base, HEADERS, self.rows.values())
        write_csv(self.audit, list(self.audit_rows[7]), self.audit_rows.values())
        source_bytes = {p: p.read_bytes() for p in (self.base, self.audit)}
        messages = []
        checked = pipeline.inspect_sources(self.base, self.audit, self.ref, years=1,
                                           expected_rows=3, progress=messages.append)
        self.assertEqual(checked['stats']['svat_area_above_modflow_cell_count'], 2)
        self.assertEqual({r['SVAT'] for r in checked['stats']['svat_area_above_modflow_cell']}, {7, 9})
        self.assertEqual(checked['stats']['actual_svat_area_m2'], 225000.)
        self.assertTrue(any('verwerking gaat door' in message for message in messages))
        self.assertEqual(pipeline.CELL_AREA, 62500.)
        plan = daily.preflight(self.modflow, self.ref.ids, self.ref.x, self.ref.y,
                               start_year=2000, end_year=2000, progress=None)
        arrays = daily.compute(plan, self.dir / 'cache_large_area', progress=None)['arrays']
        pipeline.validate_daily(arrays, checked, self.ref)
        destination = self.dir / 'large_area_tables'
        pipeline.write_tables(destination, self.base, self.ref, checked, arrays,
                              years=1, days=366, progress=lambda _: None)
        outputs = [read_rows(destination / name) for name in pipeline.OUTPUT_NAMES]
        for rows in outputs[:2]:
            self.assertEqual({int(r[ID]): float(r[AREA]) for r in rows}, actual_areas)
        for rows in outputs[2:]:
            self.assertEqual(float(rows[0][AREA]), 225000.)
            expected_p = (75000. * 800. + 62500. * 600. + 87500. * 700.) / 225000.
            self.assertAlmostEqual(float(rows[0]['Neerslag (mm/j)']), expected_p, places=10)
        self.assertAlmostEqual(float(outputs[2][0]['Kwel']) * 225000. / 1000., 17., places=10)
        self.assertAlmostEqual(float(outputs[3][0]['Kwel']) * 225000. / 1000., 7., places=10)
        self.assertEqual({int(r[ID]): r[FLAG] for r in outputs[1]}, {7: '1', 3: '1', 9: '0'})
        with (destination / 'controle/SVAT_OPPERVLAK_BOVEN_62500.csv').open(newline='', encoding='utf-8') as f:
            diagnostics = list(csv.DictReader(f, delimiter=','))
        self.assertEqual({int(r['SVAT']): float(r['Opp_svat_m2']) for r in diagnostics}, {7: 75000., 9: 87500.})
        for path, before in source_bytes.items():
            self.assertEqual(path.read_bytes(), before)

    def test_nonpositive_and_nonfinite_source_area_still_rejected(self):
        for invalid in ('0', '-1', 'nan', 'inf'):
            with self.subTest(area=invalid):
                self.rows[7][AREA] = invalid
                write_csv(self.base, HEADERS, self.rows.values())
                with self.assertRaisesRegex(ValueError, 'positief|Niet-eindig'):
                    pipeline.inspect_sources(self.base, self.audit, self.ref, years=1, expected_rows=3)


if __name__ == "__main__":
    unittest.main()
