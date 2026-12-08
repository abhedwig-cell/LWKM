"""Regressietests voor publiceren, herstarten en sluiten van Windows-handles.

De echte CSV-verwerking en publicatie worden uitgevoerd. Alleen de grote
referentie en de dagelijkse IDF-berekening worden door kleine fixtures
vervangen. Onder Linux weigert de test een rename/rmtree als /proc/self/fd nog
een open bestand onder die map toont. Op Windows worden de echte bestandssysteem-
acties gebruikt; de Windows-handlecontrole blijft daar dus van toepassing.
"""

import csv
import io
import os
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import frank_lwkm_hru as main
from schema import HEADERS, NUMERIC_COLUMNS, ID, COUNT, AREA, FLAG, REGION, NET


_REAL_RENAME = Path.rename
_REAL_RMTREE = main.shutil.rmtree


def _open_paths_under(directory):
    """Gebruik /proc alleen waar het beschikbaar is; niet als Windowsvereiste."""
    fd_directory = Path('/proc/self/fd')
    if not fd_directory.is_dir():
        return []
    root = str(Path(directory).absolute())
    found = []
    for fd in fd_directory.iterdir():
        try:
            target = os.readlink(str(fd))
        except OSError:
            continue
        if target == root or target.startswith(root + os.sep):
            found.append(target)
    return found


def _handle_checked_rename(path, destination):
    opened = _open_paths_under(path)
    if opened:
        raise PermissionError('Simulated WinError 32, open handles: ' + repr(opened))
    return _REAL_RENAME(path, destination)


def _handle_checked_rmtree(path, *args, **kwargs):
    opened = _open_paths_under(path)
    if opened:
        raise PermissionError('Simulated WinError 32, open handles: ' + repr(opened))
    return _REAL_RMTREE(path, *args, **kwargs)


class TestPublication(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='frank_publication_test_')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.base = self.root / 'base.csv'
        self.audit = self.root / 'audit.csv'
        self.output = self.root / 'result'
        self.cache = self.root / 'cache'

        schemas = {1: {
            'N': '2', 'svat_repr': '1',
            **{source: '1' for source in main.SCHEMA_MAP.values()},
        }}
        self.reference = main.Reference(
            [1, 2], [1, 1], [125, 375], [125, 125], [100, 300], schemas,
            {'outputs': {'fixture': 'synthetic_reference'}},
        )

        self.base_rows = []
        audit_rows = []
        # SVAT 3 hoort niet bij LWKM. Daardoor test de uitvoer een echte selectie.
        for svat, area, x in [(1, 100, 125), (2, 300, 375), (3, 250, 625)]:
            row = {column: '' for column in HEADERS}
            for column in NUMERIC_COLUMNS:
                row[column] = '0'
            row.update({
                ID: str(svat), COUNT: '1', AREA: str(area), FLAG: '', REGION: '',
                'Bodem370': '1', 'Bodem79': '77',
                'Landuse LHM (22)': '1', 'Landuse ANIMO (4 tekst)': 'grasland',
                HEADERS[13]: '2', HEADERS[14]: '1', HEADERS[15]: '1.5',
                HEADERS[16]: '1', HEADERS[17]: '0.1', HEADERS[18]: '2.5',
                HEADERS[19]: '2',
            })
            for column, volume in [
                ('Kwel', 6000), ('Wegzijging', 3000),
                ('Fldrin1', 12000), ('Fldrou1', 6000),
                ('Infiltratie', 12000), ('Ontwatering', 6000), (NET, 3000),
            ]:
                row[column] = str(volume * 1000 / (30 * area))
            self.base_rows.append(row)
            audit_rows.append({
                'SVAT': str(svat), 'Opp_svat_m2': str(area),
                'X_RD': str(x), 'Y_RD': '125',
                'FLF_KWEL_m3': '6000', 'FLF_WEGZIJGING_m3': '3000',
                'RIV_SYS1_INFILTRATIE_m3': '12000',
                'RIV_SYS1_ONTWATERING_m3': '6000',
                'RIV_SYS4_INFILTRATIE_m3': '0', 'RIV_SYS4_ONTWATERING_m3': '0',
            })
        self._write_csv(self.base, HEADERS, self.base_rows)
        self._write_csv(self.audit, list(audit_rows[0]), audit_rows)
        self.original_source_bytes = (self.base.read_bytes(), self.audit.read_bytes())

        self.arrays = {}
        for name, value in [('kwel', 6000), ('wegzijging', 3000),
                            ('riv1_in', 12000), ('riv1_out', 6000)]:
            self.arrays['orig_' + name] = np.array([value, value], dtype=float)
            self.arrays['corr_' + name] = np.array([value, value], dtype=float)
        self.arrays['corr_kwel'][0] = 3000
        self.arrays['corr_riv1_in'][0] = 15000
        self.arrays['changed'] = np.array([True, False])
        self.arrays['changed_days'] = np.array([1, 0], dtype=np.uint32)
        self.arrays['switch_count'] = np.array([0, 0], dtype=np.uint32)
        self.plan = SimpleNamespace(
            identity={'fixture': 'daily_engine_v1'},
            metadata={'source_inventory_sha256': '1' * 64},
        )
        self.daily_result = {
            'arrays': self.arrays,
            'metadata': {'fixture': 'synthetic_daily_result',
                         'years': [{'year': 1991, 'receipt_sha256': '2' * 64}]},
        }
        self.args = SimpleNamespace(root=str(self.root), base=str(self.base),
                                    audit=str(self.audit), out=str(self.output),
                                    cache=str(self.cache), check_only=False)

        real_inspect = main.inspect_sources

        def inspect_small(*args, **kwargs):
            kwargs['expected_rows'] = len(self.base_rows)
            return real_inspect(*args, **kwargs)

        self.patches = ExitStack()
        self.addCleanup(self.patches.close)
        self.patches.enter_context(patch.object(main, 'load_reference', return_value=self.reference))
        self.patches.enter_context(patch.object(main, 'inspect_sources', side_effect=inspect_small))
        self.patches.enter_context(patch.object(main.daily_flevo, 'preflight', return_value=self.plan))
        self.patches.enter_context(patch.object(main.daily_flevo, 'compute', return_value=self.daily_result))
        self.patches.enter_context(patch.object(Path, 'rename', _handle_checked_rename))
        self.patches.enter_context(patch.object(main.shutil, 'rmtree', _handle_checked_rmtree))

    @staticmethod
    def _write_csv(path, headers, rows):
        with path.open('w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, headers, delimiter=',')
            writer.writeheader()
            writer.writerows(rows)

    def _run(self):
        with redirect_stdout(io.StringIO()):
            return main.run(self.args)

    def _snapshot_tables(self):
        return {
            name: ((self.output / name).read_bytes(), (self.output / name).stat().st_mtime_ns)
            for name in main.OUTPUT_NAMES
        }

    def _assert_sources_and_handles_clean(self):
        self.assertEqual((self.base.read_bytes(), self.audit.read_bytes()), self.original_source_bytes)
        self.assertEqual(_open_paths_under(self.root), [])
        self.assertFalse((self.root / 'FRANK_LWKM_HRU_V07.lock.json').exists())

    def test_publish_and_rerun_preserve_raw_subset_and_output_bytes(self):
        self.assertEqual(self._run(), 0)
        self.assertTrue((self.output / main.MANIFEST_NAME).is_file())
        saved = self._snapshot_tables()
        self.assertEqual(self._run(), 0)
        self.assertEqual(self._snapshot_tables(), saved)
        with (self.output / main.OUTPUT_NAMES[0]).open(newline='', encoding='utf-8') as handle:
            reader = csv.DictReader(handle, delimiter=',')
            self.assertEqual(reader.fieldnames, HEADERS)
            emitted = list(reader)
        expected = []
        for original in self.base_rows[:2]:
            row = dict(original)
            row[FLAG] = '0'
            expected.append(row)
        self.assertEqual(emitted, expected)
        self._assert_sources_and_handles_clean()

    def test_existing_directory_without_manifest_is_not_overwritten(self):
        self.output.mkdir()
        marker = self.output / 'existing.txt'
        marker.write_text('bestaand bestand', encoding='utf-8')
        with self.assertRaisesRegex(FileExistsError, 'zonder compleet manifest'):
            self._run()
        self.assertEqual(marker.read_text(encoding='utf-8'), 'bestaand bestand')
        self.assertEqual(list(self.output.iterdir()), [marker])
        self.assertEqual(list(self.root.glob('result.gereed_*')), [])
        self._assert_sources_and_handles_clean()

    def test_changed_valid_output_is_rejected_and_not_replaced(self):
        self.assertEqual(self._run(), 0)
        changed = self.output / main.OUTPUT_NAMES[0]
        with changed.open(newline='', encoding='utf-8') as handle:
            rows = list(csv.DictReader(handle, delimiter=','))
        # De CSV blijft syntactisch geldig; hergebruik moet de hash controleren.
        rows[0]['Neerslag (mm/j)'] = '123.5'
        self._write_csv(changed, HEADERS, rows)
        saved = self._snapshot_tables()
        with self.assertRaisesRegex(ValueError, 'gewijzigd'):
            self._run()
        self.assertEqual(self._snapshot_tables(), saved)
        self._assert_sources_and_handles_clean()

    def test_daily_source_identity_changes_do_not_overwrite_existing_tables(self):
        self.assertEqual(self._run(), 0)
        saved = self._snapshot_tables()
        changes = [
            (self.plan.identity, 'fixture', 'daily_engine_v2'),
            (self.plan.metadata, 'source_inventory_sha256', '3' * 64),
            (self.daily_result['metadata']['years'][0], 'receipt_sha256', '4' * 64),
        ]
        for mapping, key, value in changes:
            with self.subTest(identity_field=key):
                original = mapping[key]
                mapping[key] = value
                try:
                    with self.assertRaisesRegex(FileExistsError, 'andere bronnen of code'):
                        self._run()
                    self.assertEqual(self._snapshot_tables(), saved)
                finally:
                    mapping[key] = original
        self._assert_sources_and_handles_clean()

    def test_injected_aggregation_failure_closes_files_and_removes_partial_output(self):
        real_add = main.HruAggregator.add
        calls = [0]

        def fail_second(aggregator, *args, **kwargs):
            calls[0] += 1
            if calls[0] == 2:
                # Op dit punt zijn de twee SVAT-uitvoeren en het controlebestand
                # geopend. Cleanup mag deze fout niet maskeren met WinError 32.
                raise RuntimeError('INJECTED_AGGREGATION_FAILURE')
            return real_add(aggregator, *args, **kwargs)

        with patch.object(main.HruAggregator, 'add', fail_second):
            with self.assertRaisesRegex(RuntimeError, '^INJECTED_AGGREGATION_FAILURE$'):
                self._run()
        self.assertEqual(calls[0], 2)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob('result.gereed_*')), [])
        self._assert_sources_and_handles_clean()


if __name__ == '__main__':
    unittest.main()
