#!/usr/bin/env python3
"""Vier Frank-tabellen uit v06, vaste LWKM-membership en dagelijkse Flevolandbronnen.

Python + NumPy; geen database, geen herberekening van grondwaterpercentielen.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime
import csv
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import uuid

import numpy as np

from schema import (HEADERS, ID, COUNT, AREA, FLAG, REGION, NET, NUMERIC_COLUMNS,
                    CATEGORICAL_COLUMNS, CELL_AREA)
from hru_aggregate import HruAggregator
import daily_flevo

ROOT = Path(r'G:\Projecten\2025\Release_LHM433\modelruns\runs_LWKM\LWKM_run_resultaten_totaal')
HERE = Path(__file__).resolve().parent
VERSION = '07.1'
SCHEMA_MAP = {'LU2': 'lu2', 'LU4': 'lu4', 'Grondsoort 2': 'grondsoort2',
              'Grondsoort4': 'grondsoort4', 'Pawn21': 'pawn21', 'Bodem370': 'bodem370',
              'Gtnr': 'Gt_LHM43'}
REPRESENTATIVE_FIELDS = ['Landuse LHM (22)', 'Landuse ANIMO (4 tekst)']
AUDIT_MAP = {'orig_kwel': 'FLF_KWEL_m3', 'orig_wegzijging': 'FLF_WEGZIJGING_m3',
             'orig_riv1_in': 'RIV_SYS1_INFILTRATIE_m3',
             'orig_riv1_out': 'RIV_SYS1_ONTWATERING_m3'}
FLOW_CHECKS = ['Kwel', 'Wegzijging', 'Fldrin1', 'Fldrou1']
OUTPUT_NAMES = ['FRANK_SVAT_LWKM_1991_2020.csv', 'FRANK_SVAT_LWKM_FLEVOLAND_1991_2020.csv',
                'FRANK_HRU_LWKM_1991_2020.csv', 'FRANK_HRU_LWKM_FLEVOLAND_1991_2020.csv']
MANIFEST_NAME = 'MANIFEST_FRANK_LWKM_HRU_V07.json'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(4 * 1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('w', encoding='utf-8', newline='\n') as f:
            json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(temp), str(path))
    finally:
        if temp.exists():
            temp.unlink()


@contextmanager
def read_csv(path, required=None, exact=None):
    path = Path(path)
    opener = gzip.open if path.suffix.lower() == '.gz' else open
    with opener(str(path), 'rt', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, delimiter=',')
        names = reader.fieldnames or []
        if len(names) != len(set(names)):
            raise ValueError('Dubbele kolomnaam: ' + str(path))
        if exact is not None and names != list(exact):
            raise ValueError('Onjuist CSV-schema of scheidingsteken: ' + str(path) +
                             '. Verwacht de 49 v06-kolommen en een komma als scheidingsteken.')
        missing = set(required or []) - set(names)
        if missing:
            raise ValueError('Ontbrekende kolommen in ' + str(path) + ': ' + ', '.join(sorted(missing)))
        yield reader


def check_row(row, label):
    if None in row or any(v is None for v in row.values()):
        raise ValueError('Ongeldig aantal CSV-velden: ' + label)


def number(v, label):
    if v is None or not str(v).strip():
        raise ValueError('Verplichte waarde ontbreekt: ' + label)
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError('Geen getal: ' + label + ': ' + str(v))
    if not math.isfinite(x):
        raise ValueError('Niet-eindig getal: ' + label)
    return x


def integer(v, label):
    s = str(v).strip()
    if not s.isdigit() or int(s) <= 0:
        raise ValueError('Ongeldige positieve integer: ' + label + ': ' + s)
    return int(s)


def nstr(value):
    return format(float(value), '.12g')


def assert_close(a, b, label, rel=2e-7, absolute=5e-5):
    if not math.isclose(float(a), float(b), rel_tol=rel, abs_tol=absolute):
        raise ValueError('{} wijkt af: {} versus {}'.format(label, a, b))


def check_arrays(a, b, label, ids, rel=2e-9, absolute=0.00001):
    good = np.isclose(a, b, rtol=rel, atol=absolute)
    if not np.all(good):
        i = int(np.flatnonzero(~good)[0])
        raise ValueError('{}: {} afwijkende SVATs; eerste {}: {} versus {}'.format(
            label, int(np.count_nonzero(~good)), int(ids[i]), float(a[i]), float(b[i])))


class Reference:
    def __init__(self, ids, hrus, x, y, historical_area, schemas, sources):
        self.ids = np.asarray(ids, dtype=np.int64)
        self.hrus = np.asarray(hrus, dtype=np.int64)
        self.x = np.asarray(x, dtype=np.float64)
        self.y = np.asarray(y, dtype=np.float64)
        self.historical_area = np.asarray(historical_area, dtype=np.float64)
        self.schemas = schemas
        self.sources = sources
        self.index = {int(s): i for i, s in enumerate(self.ids)}
        self.representatives = {integer(r['svat_repr'], 'svat_repr'): h for h, r in schemas.items()}
        self.validate()

    def validate(self):
        n = len(self.ids)
        if not n or any(len(a) != n for a in [self.hrus, self.x, self.y, self.historical_area]):
            raise ValueError('Ongelijke of lege referentiearrays')
        if len(self.index) != n or np.any(self.ids <= 0) or np.any(self.hrus <= 0):
            raise ValueError('Dubbele of ongeldige SVAT/HRU-identiteiten')
        if not np.all(np.isfinite(self.x)) or not np.all(np.isfinite(self.y)):
            raise ValueError('Ongeldige referentiecoordinaten')
        if len(set(zip(self.x.tolist(), self.y.tolist()))) != n:
            raise ValueError('Meerdere geselecteerde SVATs per MODFLOW-cel. Geen stilzwijgende volumeverdeling.')
        if not np.all(np.isfinite(self.historical_area)) or np.any(self.historical_area <= 0):
            raise ValueError('Ongeldig historisch SVAT-oppervlak')
        counts = Counter(int(h) for h in self.hrus)
        if set(counts) != set(self.schemas):
            raise ValueError('HRU-schema en membership bevatten verschillende HRUs')
        if len(self.representatives) != len(self.schemas):
            raise ValueError('Representant is aan meerdere HRUs toegewezen')
        for h, row in self.schemas.items():
            if integer(row['N'], 'schema N') != counts[h]:
                raise ValueError('Aantal leden wijkt af voor HRU ' + str(h))
            sid = integer(row['svat_repr'], 'representant')
            if sid not in self.index or int(self.hrus[self.index[sid]]) != h:
                raise ValueError('Representant zit niet in eigen HRU ' + str(h))


def load_reference(directory):
    directory = Path(directory)
    sources = json.loads((directory / 'SOURCES.json').read_text(encoding='utf-8'))
    for name in ('SVAT_HRU.csv.gz', 'HRU_SCHEMA.csv.gz'):
        if sha(directory / name) != sources['outputs'][name]['sha256']:
            raise ValueError('Meegeleverde koppeling is gewijzigd: ' + name)
    values = [[] for _ in range(5)]
    with read_csv(directory / 'SVAT_HRU.csv.gz', required=['svat', 'HRU', 'x', 'y', 'svat_area_m2']) as rows:
        for row in rows:
            check_row(row, 'membership')
            values[0].append(integer(row['svat'], 'svat'))
            values[1].append(integer(row['HRU'], 'HRU'))
            for k, name in enumerate(('x', 'y', 'svat_area_m2'), 2):
                values[k].append(number(row[name], name))
    schemas = {}
    with read_csv(directory / 'HRU_SCHEMA.csv.gz', required=['HRU', 'N', 'svat_repr'] + list(SCHEMA_MAP.values())) as rows:
        for row in rows:
            check_row(row, 'HRU-schema')
            h = integer(row['HRU'], 'HRU')
            if h in schemas:
                raise ValueError('Dubbele HRU in schema')
            schemas[h] = row
    ref = Reference(*values, schemas=schemas, sources=sources)
    if len(ref.ids) != sources['checks']['membership_rows'] or len(schemas) != sources['checks']['unique_hrus']:
        raise ValueError('Aantal leden/HRUs wijkt af van meegeleverde broncontrole')
    return ref


def inspect_sources(base, audit, ref, years=30, expected_rows=645582, progress=print):
    """Stream de bestaande tabel en audit; bewaar alleen benodigde controlearrays."""
    n = len(ref.ids)
    area = np.full(n, np.nan)
    flows = np.full((n, 4), np.nan)
    representatives = {}
    all_ids = set()
    missing_values = Counter()
    soil79_by_370 = {}
    areas_above_cell = []
    with read_csv(base, exact=HEADERS) as rows:
        for lineno, row in enumerate(rows, 2):
            check_row(row, 'basis regel ' + str(lineno))
            sid = integer(row[ID], 'SVAT')
            if sid in all_ids:
                raise ValueError('Dubbele SVAT in bestaande tabel: ' + str(sid))
            all_ids.add(sid)
            b370, b79 = row['Bodem370'].strip(), row['Bodem79'].strip()
            if b370 and b79:
                soil79_by_370.setdefault(b370, set()).add(b79)
            i = ref.index.get(sid)
            if i is None:
                continue
            if integer(row[COUNT], 'N') != 1:
                raise ValueError('Invoer is geen tabel met een rij per SVAT')
            if row[FLAG].strip() not in ('', '0', '0.0'):
                raise ValueError('Basis is al gecorrigeerd of vervangen bij SVAT ' + str(sid))
            a = number(row[AREA], 'SVAT-oppervlak')
            if a <= 0:
                raise ValueError('SVAT-oppervlak moet positief zijn: ' + str(sid))
            # Projecteigenaar: de bekende oppervlakken >62500 m2 zijn geldig.
            # Gebruik het opgegeven oppervlak zonder begrenzen of uitsluiten.
            if a > CELL_AREA:
                areas_above_cell.append({'SVAT': sid, 'HRU': int(ref.hrus[i]),
                                         'Opp_svat_m2': a,
                                         'Verschil_met_62500_m2': a - CELL_AREA})
            area[i] = a
            for name in NUMERIC_COLUMNS:
                if not row[name].strip():
                    missing_values[name] += 1
                else:
                    number(row[name], name + ', SVAT ' + str(sid))
            for name in HEADERS[13:19]:
                number(row[name], name)
            if number(row['GHG m-mv'], 'GHG') > number(row['GLG m-mv'], 'GLG'):
                raise ValueError('GHG dieper dan GLG bij SVAT ' + str(sid))
            if number(row[HEADERS[17]], 'P5') > number(row[HEADERS[18]], 'P95'):
                raise ValueError('P5 groter dan P95 bij SVAT ' + str(sid))
            assert_close(number(row['GG ((GHG+GLG)/2)'], 'GG'),
                         (number(row['GHG m-mv'], 'GHG') + number(row['GLG m-mv'], 'GLG')) / 2, 'GG')
            assert_close(number(row['Dynamiek (GLG-GHG)'], 'Dynamiek'),
                         number(row['GLG m-mv'], 'GLG') - number(row['GHG m-mv'], 'GHG'), 'Dynamiek')
            assert_close(number(row[NET], 'netto kwel'),
                         number(row['Kwel'], 'Kwel') - number(row['Wegzijging'], 'Wegzijging'), 'netto kwel')
            assert_close(number(row['Ontwatering'], 'Ontwatering'),
                         sum(number(row['Fldrou' + str(j)], 'Fldrou') for j in range(1, 6)), 'Ontwatering')
            assert_close(number(row['Infiltratie'], 'Infiltratie'),
                         sum(number(row[name], name) for name in ('Fldrin1', 'Fldrin2', 'Fldrin345')), 'Infiltratie')
            for k, name in enumerate(FLOW_CHECKS):
                flows[i, k] = number(row[name], name) * a * years / 1000
            if sid in ref.representatives:
                representatives[ref.representatives[sid]] = {name: row[name] for name in REPRESENTATIVE_FIELDS}
            if len(all_ids) % 100000 == 0:
                progress('Bestaande tabel gecontroleerd: {} rijen'.format(len(all_ids)))
    if expected_rows is not None and len(all_ids) != expected_rows:
        raise ValueError('Bestaande tabel bevat {} rijen, verwacht {}'.format(len(all_ids), expected_rows))
    if not np.all(np.isfinite(area)):
        absent = ref.ids[~np.isfinite(area)][:10].tolist()
        raise ValueError('LWKM-SVATs ontbreken in bestaande tabel, bijvoorbeeld ' + str(absent))
    if set(representatives) != set(ref.schemas):
        raise ValueError('Niet alle HRU-representanten zijn teruggevonden in de bestaande tabel')
    gross = {name: np.full(n, np.nan) for name in AUDIT_MAP}
    audit_ids = set()
    cols = ['SVAT', 'Opp_svat_m2', 'X_RD', 'Y_RD'] + list(AUDIT_MAP.values()) + ['RIV_SYS4_INFILTRATIE_m3', 'RIV_SYS4_ONTWATERING_m3']
    with read_csv(audit, required=cols) as rows:
        for row in rows:
            check_row(row, 'oorspronkelijke audit')
            sid = integer(row['SVAT'], 'audit SVAT')
            if sid in audit_ids:
                raise ValueError('Dubbele SVAT in oorspronkelijke audit: ' + str(sid))
            audit_ids.add(sid)
            i = ref.index.get(sid)
            if i is None:
                continue
            assert_close(area[i], number(row['Opp_svat_m2'], 'audit oppervlak'), 'Oppervlak SVAT ' + str(sid))
            assert_close(ref.x[i], number(row['X_RD'], 'X_RD'), 'X_RD', rel=0, absolute=0.001)
            assert_close(ref.y[i], number(row['Y_RD'], 'Y_RD'), 'Y_RD', rel=0, absolute=0.001)
            for name, key in AUDIT_MAP.items():
                gross[name][i] = number(row[key], key)
                if gross[name][i] < 0:
                    raise ValueError('Negatief bruto-volume: ' + key)
            expected = [gross['orig_kwel'][i], gross['orig_wegzijging'][i],
                        gross['orig_riv1_in'][i] + number(row['RIV_SYS4_INFILTRATIE_m3'], 'RIV4 in'),
                        gross['orig_riv1_out'][i] + number(row['RIV_SYS4_ONTWATERING_m3'], 'RIV4 uit')]
            for k, v in enumerate(expected):
                assert_close(flows[i, k], v, FLOW_CHECKS[k] + ' broncontrole SVAT ' + str(sid), absolute=0.05)
    if audit_ids != all_ids:
        raise ValueError('Audit en bestaande tabel hebben verschillende SVAT-IDs')
    if any(not np.all(np.isfinite(v)) for v in gross.values()):
        raise ValueError('Oorspronkelijke fluxaudit is onvolledig voor LWKM-selectie')
    categories = {}
    for h, row in ref.schemas.items():
        categories[h] = {name: row[source] for name, source in SCHEMA_MAP.items()}
        categories[h].update(representatives[h])
        soil = categories[h]['Bodem370'].strip()
        matching79 = soil79_by_370.get(soil, set())
        if len(matching79) != 1:
            raise ValueError('Geen eenduidige Bodem370->Bodem79-relatie in de huidige tabel voor HRU {} / Bodem370 {}: {}'.format(
                h, soil, sorted(matching79)))
        categories[h]['Bodem79'] = next(iter(matching79))
    changed_area = ~np.isclose(area, ref.historical_area, rtol=0, atol=0.00005)
    stats = {'base_rows': len(all_ids), 'selected_svats': n, 'hrus': len(ref.schemas),
             'unique_modflow_cells': n, 'actual_svat_area_m2': float(area.sum()),
             'historical_svat_area_m2': float(ref.historical_area.sum()),
             'area_differences_vs_historical_count': int(changed_area.sum()),
             'area_delta_vs_historical_m2': float((area - ref.historical_area).sum()),
             'svat_area_above_modflow_cell_count': len(areas_above_cell),
             'svat_area_above_modflow_cell': areas_above_cell,
             'svat_area_above_modflow_cell_policy': 'Informational only; keep actual area, no cap or exclusion, no required exception count.',
             'empty_numeric_fields': dict(missing_values),
             'soil79_lookup': {k: sorted(v) for k, v in soil79_by_370.items()}}
    if areas_above_cell:
        progress('INFO: {} geselecteerde SVATs hebben meer dan 62500 m2; verwerking gaat door met het opgegeven oppervlak.'.format(len(areas_above_cell)))
    return {'area': area, 'gross': gross, 'categories': categories, 'stats': stats}


def kwelklasse(q_mm_day):
    if not math.isfinite(q_mm_day):
        raise ValueError('Ongeldige netto kwel voor kwelklasse')
    if q_mm_day <= -0.25:
        return '1'
    if q_mm_day < 0.25:
        return '2'
    if q_mm_day <= 0.75:
        return '3'
    return '4'


def corrected_row(original, i, arrays, years=30, days=10958):
    out = dict(original)
    out[FLAG] = '0'
    if not bool(arrays['changed'][i]):
        return out
    area = number(out[AREA], AREA)
    factor = 1000.0 / (years * area)
    for field, key in (('Kwel', 'kwel'), ('Wegzijging', 'wegzijging'),
                       ('Fldrin1', 'riv1_in'), ('Fldrou1', 'riv1_out')):
        delta = float(arrays['corr_' + key][i] - arrays['orig_' + key][i])
        new = number(original[field], field) + delta * factor
        if new < -0.00005:
            raise ValueError('Gecorrigeerde bruto-flux negatief: ' + field + ' SVAT ' + original[ID])
        # Alleen afrondruis rond exact nul, nooit een getekende nettoflux afkappen.
        out[field] = nstr(max(new, 0.0))
    out[NET] = nstr(number(out['Kwel'], 'Kwel') - number(out['Wegzijging'], 'Wegzijging'))
    out['Ontwatering'] = nstr(sum(number(out['Fldrou' + str(j)], 'Fldrou') for j in range(1, 6)))
    out['Infiltratie'] = nstr(sum(number(out[k], k) for k in ('Fldrin1', 'Fldrin2', 'Fldrin345')))
    q = 1000.0 * float(arrays['corr_kwel'][i] - arrays['corr_wegzijging'][i]) / (CELL_AREA * days)
    out['Kwelklasse4'] = kwelklasse(q)
    out[FLAG] = '1'
    # De gelijke tegengestelde FLF/RIV1-boeking verandert het overall saldo niet.
    # QModF, MetaSWAP-balans en grondwaterkengetallen komen rechtstreeks uit v06.
    return out


def validate_daily(arrays, inspected, ref):
    n = len(ref.ids)
    for name in ('orig_kwel', 'orig_wegzijging', 'orig_riv1_in', 'orig_riv1_out',
                 'corr_kwel', 'corr_wegzijging', 'corr_riv1_in', 'corr_riv1_out'):
        a = np.asarray(arrays[name])
        if a.shape != (n,) or not np.all(np.isfinite(a)) or np.any(a < 0):
            raise ValueError('Ongeldige dagaggregatie-array: ' + name)
    for name in AUDIT_MAP:
        check_arrays(arrays[name], inspected['gross'][name], 'Herlezen dagbronnen versus oorspronkelijke audit ' + name, ref.ids)
    delta_flf = ((arrays['corr_kwel'] - arrays['corr_wegzijging']) -
                 (arrays['orig_kwel'] - arrays['orig_wegzijging']))
    delta_riv = ((arrays['corr_riv1_in'] - arrays['corr_riv1_out']) -
                 (arrays['orig_riv1_in'] - arrays['orig_riv1_out']))
    scale = (arrays['corr_kwel'] + arrays['corr_wegzijging'] + arrays['orig_kwel'] +
             arrays['orig_wegzijging'] + arrays['corr_riv1_in'] + arrays['corr_riv1_out'] +
             arrays['orig_riv1_in'] + arrays['orig_riv1_out'])
    allowed = 1e-8 + scale * 2e-12
    residual = delta_flf + delta_riv
    if np.any(np.abs(residual) > allowed):
        i = int(np.flatnonzero(np.abs(residual) > allowed)[0])
        raise ValueError('Flevoland-tegenboeking sluit niet bij SVAT ' + str(int(ref.ids[i])))
    if np.asarray(arrays['changed']).shape != (n,):
        raise ValueError('Onjuiste lengte correctie-indicator')
    for name in ('kwel', 'wegzijging', 'riv1_in', 'riv1_out'):
        altered = np.abs(arrays['corr_' + name] - arrays['orig_' + name]) > allowed
        if np.any(altered & ~np.asarray(arrays['changed'], dtype=bool)):
            raise ValueError('Gewijzigde dagflux zonder correctie-indicator: ' + name)
    return {'changed_svats': int(np.count_nonzero(arrays['changed'])),
            'bookkeeping_max_abs_residual_m3_30y': float(np.max(np.abs(residual))),
            'delta_flf_m3_30y': float(delta_flf.sum()),
            'delta_riv1_m3_30y': float(delta_riv.sum())}


def verify_tables(directory, expected_svats, expected_hrus):
    results = {}
    for j, name in enumerate(OUTPUT_NAMES):
        count = 0
        seen = set()
        with read_csv(Path(directory) / name, exact=HEADERS) as rows:
            for row in rows:
                check_row(row, name)
                sid = integer(row[ID], ID)
                if sid in seen:
                    raise ValueError('Dubbele uitvoer-ID in ' + name)
                seen.add(sid)
                if row[FLAG] not in ('0', '1'):
                    raise ValueError('Indicator geen 0/1 in ' + name)
                count += 1
        expected = expected_svats if j < 2 else expected_hrus
        if count != expected:
            raise ValueError('Onjuist aantal uitvoerrijen in ' + name)
        results[name] = {'rows': count, 'sha256': sha(Path(directory) / name)}
    return results


def write_tables(directory, base, ref, inspected, arrays, years=30, days=10958, progress=print):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    control = directory / 'controle'
    control.mkdir()
    with (control / 'SVAT_OPPERVLAK_BOVEN_62500.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, ['SVAT', 'HRU', 'Opp_svat_m2', 'Verschil_met_62500_m2'], delimiter=',')
        writer.writeheader()
        writer.writerows(inspected['stats'].get('svat_area_above_modflow_cell', []))
    raw_agg = HruAggregator(inspected['categories'], use_schema_kwelklasse=False)
    corr_agg = HruAggregator(inspected['categories'], use_schema_kwelklasse=False)
    changed_fields = Counter()
    raw_class_disagreement = 0
    correction_headers = ['SVAT', 'HRU', 'Opp_svat_m2', 'Gewijzigd', 'RIV1_richtingomslagen_dagen',
                          'Kwel_orig_m3_30j', 'Kwel_corr_m3_30j', 'Wegzijging_orig_m3_30j', 'Wegzijging_corr_m3_30j',
                          'RIV1_infil_orig_m3_30j', 'RIV1_infil_corr_m3_30j',
                          'RIV1_ontw_orig_m3_30j', 'RIV1_ontw_corr_m3_30j',
                          'Delta_FLF_m3_jaar', 'Delta_RIV1_m3_jaar',
                          'Delta_FLF_mm_jaar_svat', 'Kwelklasse_orig', 'Kwelklasse_corr']
    with (directory / OUTPUT_NAMES[0]).open('w', encoding='utf-8', newline='') as f0, \
         (directory / OUTPUT_NAMES[1]).open('w', encoding='utf-8', newline='') as f1, \
         (control / 'CORRECTIES_FLEVOLAND_1991_2020.csv').open('w', encoding='utf-8', newline='') as fc:
        w0 = csv.DictWriter(f0, HEADERS, delimiter=',')
        w1 = csv.DictWriter(f1, HEADERS, delimiter=',')
        wc = csv.writer(fc, delimiter=',')
        w0.writeheader()
        w1.writeheader()
        wc.writerow(correction_headers)
        n = 0
        with read_csv(base, exact=HEADERS) as rows:
            for row in rows:
                sid = integer(row[ID], ID)
                i = ref.index.get(sid)
                if i is None:
                    continue
                h = int(ref.hrus[i])
                row = dict(row)
                row[FLAG] = '0'
                corr = corrected_row(row, i, arrays, years, days)
                w0.writerow(row)
                w1.writerow(corr)
                raw_agg.add(h, row)
                corr_agg.add(h, corr)
                for key in HEADERS:
                    if row[key] != corr[key]:
                        changed_fields[key] += 1
                old_class = kwelklasse(1000.0 * float(arrays['orig_kwel'][i] - arrays['orig_wegzijging'][i]) / (CELL_AREA * days))
                if row['Kwelklasse4'].strip() and row['Kwelklasse4'] != old_class:
                    raw_class_disagreement += 1
                if bool(arrays['changed'][i]):
                    df = float((arrays['corr_kwel'][i] - arrays['corr_wegzijging'][i]) -
                               (arrays['orig_kwel'][i] - arrays['orig_wegzijging'][i]))
                    dr = float((arrays['corr_riv1_in'][i] - arrays['corr_riv1_out'][i]) -
                               (arrays['orig_riv1_in'][i] - arrays['orig_riv1_out'][i]))
                    volumes = [arrays[name][i] for name in ('orig_kwel', 'corr_kwel', 'orig_wegzijging', 'corr_wegzijging',
                                                          'orig_riv1_in', 'corr_riv1_in', 'orig_riv1_out', 'corr_riv1_out')]
                    wc.writerow([sid, h, row[AREA], '1', int(arrays['switch_count'][i])] +
                                [nstr(v) for v in volumes] + [nstr(df / years), nstr(dr / years),
                                nstr(df * 1000 / (years * inspected['area'][i])), row['Kwelklasse4'], corr['Kwelklasse4']])
                n += 1
                if n % 50000 == 0:
                    progress('SVAT-uitvoer en HRU-samenvatting: {} / {}'.format(n, len(ref.ids)))
        if n != len(ref.ids):
            raise ValueError('Aantal geselecteerde SVATs veranderde tijdens schrijven')
    for agg, filename in ((raw_agg, OUTPUT_NAMES[2]), (corr_agg, OUTPUT_NAMES[3])):
        with (directory / filename).open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, HEADERS, delimiter=',')
            writer.writeheader()
            for row in agg.rows():
                writer.writerow(row)
    atomic_json(control / 'HRU_SAMENVATTING_ONGECORRIGEERD.json', raw_agg.diagnostics())
    atomic_json(control / 'HRU_SAMENVATTING_FLEVOLAND.json', corr_agg.diagnostics())
    return {'changed_fields': dict(changed_fields),
            'raw_kwelklasse_different_from_current_flf': raw_class_disagreement,
            'support_files': {p.relative_to(directory).as_posix(): {'sha256': sha(p), 'size_bytes': p.stat().st_size}
                              for p in sorted(control.iterdir()) if p.is_file()},
            'outputs': verify_tables(directory, len(ref.ids), len(ref.schemas))}


def process_alive(pid):
    if pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = k32.OpenProcess(0x1000, False, pid)
        if handle:
            k32.CloseHandle(handle)
            return True
        return ctypes.get_last_error() == 5  # Access denied means do not break a live lock.
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


@contextmanager
def run_lock(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    info = {'host': socket.gethostname(), 'pid': os.getpid(), 'token': token,
            'started_utc': datetime.utcnow().isoformat() + 'Z'}
    for attempt in range(2):
        try:
            with path.open('x', encoding='utf-8') as f:
                json.dump(info, f)
            break
        except FileExistsError:
            try:
                old = json.loads(path.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                raise RuntimeError('Onleesbaar uitvoeringsslot: ' + str(path))
            if attempt == 0 and old.get('host') == info['host'] and not process_alive(int(old.get('pid', 0))):
                path.unlink()
                continue
            raise RuntimeError('Er draait al een verwerking, of een slot van een andere computer bestaat: ' + str(path))
    try:
        yield
    finally:
        if path.exists():
            current = json.loads(path.read_text(encoding='utf-8'))
            if current.get('token') == token:
                path.unlink()


def source_identity(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError('Bronbestand ontbreekt: ' + str(path))
    return {'path': str(path.resolve()), 'size_bytes': path.stat().st_size, 'sha256': sha(path)}


def run(args):
    print('Frank LWKM/HRU v' + VERSION, flush=True)
    root = Path(args.root)
    base = Path(args.base) if args.base else root / 'frank_export_eindtabel/svat_frank_exact_v06/FRANK_SVAT_EXACT_1991_2020.csv'
    audit = Path(args.audit) if args.audit else root / 'frank_export_eindtabel/svat_basis_ongecorrigeerd_v01/FRANK_SVAT_BASIS_CONTROLE_1991_2020.csv'
    output = Path(args.out) if args.out else root / 'frank_export_eindtabel/svat_lwkm_hru_v07'
    cache = Path(args.cache) if args.cache else root / 'frank_export_flevoland_daily_v07'
    ref = load_reference(HERE / 'data')
    print('Stap 1: bestaande v06-tabel, oorspronkelijke audit en LWKM-koppeling controleren.', flush=True)
    identities = {'base': source_identity(base), 'audit': source_identity(audit),
                  'data': ref.sources['outputs']}
    identities['code'] = {p.name: sha(p) for p in (HERE / 'schema.py', HERE / 'hru_aggregate.py',
                                                 HERE / 'daily_flevo.py', Path(__file__))}
    inspected = inspect_sources(base, audit, ref, progress=lambda s: print(s, flush=True))
    print('Broncontrole OK: {} SVATs, {} HRUs, {} unieke MODFLOW-cellen.'.format(
        len(ref.ids), len(ref.schemas), len(ref.ids)), flush=True)
    print('Stap 2: controleer de dagelijkse FLF-, Flevoland- en RIV1-bestanden.', flush=True)
    plan = daily_flevo.preflight(root / 'modflow', ref.ids, ref.x, ref.y,
                                 start_year=1991, end_year=2020,
                                 progress=lambda s: print(s, flush=True))
    # Daily engine owns its checkpoint identity; main identity additionally binds the v06 table.
    if args.check_only:
        print('CONTROLE OK. Alle benodigde bronnen zijn aanwezig; er zijn nog geen nieuwe tabellen gemaakt.', flush=True)
        return 0
    output.parent.mkdir(parents=True, exist_ok=True)
    with run_lock(cache.parent / 'FRANK_LWKM_HRU_V07.lock.json'):
        print('Stap 3: dagelijkse Flevolandcorrectie berekenen of gecontroleerde jaarresultaten hergebruiken.', flush=True)
        result = daily_flevo.compute(plan, cache, progress=lambda s: print(s, flush=True))
        arrays = result['arrays']
        daily_check = validate_daily(arrays, inspected, ref)
        identity = {'version': VERSION, 'sources': identities, 'daily': result['metadata']}
        # Avoid volatile cache counters in the immutable identity; totals are verified below as well.
        fingerprint = digest({'version': VERSION, 'sources': identities,
                              'daily_engine_identity': plan.identity,
                              'daily_source_inventory_sha256': plan.metadata['source_inventory_sha256'],
                              'daily_receipt_sha256': [yr['receipt_sha256'] for yr in result['metadata']['years']],
                              'daily_array_sha256': {k: hashlib.sha256(np.ascontiguousarray(v).tobytes()).hexdigest()
                                                    for k, v in sorted(arrays.items())}})
        if output.exists():
            old_manifest = output / MANIFEST_NAME
            if not old_manifest.is_file():
                raise FileExistsError('Uitvoermap bestaat zonder compleet manifest: ' + str(output))
            old = json.loads(old_manifest.read_text(encoding='utf-8'))
            if old.get('fingerprint') != fingerprint:
                raise FileExistsError('Bestaande v07-uitvoer hoort bij andere bronnen of code. Geef met --out een nieuwe map.')
            current_outputs = verify_tables(output, len(ref.ids), len(ref.schemas))
            if current_outputs != old.get('tables', {}).get('outputs'):
                raise ValueError('Bestaande v07-uitvoer is gewijzigd; deze wordt niet overschreven.')
            for name, record in old.get('tables', {}).get('support_files', {}).items():
                support_file = output / name
                if not support_file.is_file() or sha(support_file) != record['sha256']:
                    raise ValueError('Controlebestand bij bestaande uitvoer ontbreekt of is gewijzigd: ' + name)
            for name, path in (('base', base), ('audit', audit)):
                if sha(path) != identities[name]['sha256']:
                    raise ValueError('Bron gewijzigd tijdens hergebruik: ' + str(path))
            print('KLAAR: bestaande vier tabellen zijn opnieuw gecontroleerd: ' + str(output), flush=True)
            return 0
        stage = output.with_name(output.name + '.gereed_' + uuid.uuid4().hex[:12])
        try:
            print('Stap 4: twee SVAT-tabellen en twee HRU-tabellen schrijven.', flush=True)
            table_check = write_tables(stage, base, ref, inspected, arrays, progress=lambda s: print(s, flush=True))
            for name, path in (('base', base), ('audit', audit)):
                if sha(path) != identities[name]['sha256']:
                    raise ValueError('Bron gewijzigd tijdens verwerking: ' + str(path))
            manifest = {'status': 'COMPLETE_BOOKKEEPING_COMPARISON_NOT_NEW_MODEL_RUN',
                        'version': VERSION, 'period': '1991-2020', 'days': 10958, 'years': 30,
                        'fingerprint': fingerprint, 'identity': identity,
                        'selection': inspected['stats'], 'daily_validation': daily_check,
                        'tables': table_check, 'headers': HEADERS, 'delimiter': ',', 'decimal': '.',
                        'semantics': {
                            'svat_raw': 'Exact v06 subset; only correction flag normalized to 0.',
                            'flevoland': 'Daily FLF corrected-original; opposite RIV1 bookkeeping; gross directions split daily.',
                            'flag': '1 if any available daily corrected FLF differs from original, even if long-term deltas cancel.',
                            'hru_flag': '1 if at least one member has flag 1.',
                            'area': 'Current v06 MetaSWAP area, including values above 62500 m2 without capping/exclusion; historical area is comparison only.',
                            'mf': 'Full unique MODFLOW-cell volume per selected SVAT, expressed per current MetaSWAP area. No spatial allocation or complete physical SVAT balance.',
                            'hru_numerics': 'Area-weighted mean of SVAT summaries; N and area are sums.',
                            'gxg_percentiles': 'Weighted SVAT GLG/GHG/P5/P95 summaries, not newly computed statistics of an HRU time series.',
                            'fixed_hru_categories': 'Frozen HRU schema for LU2/LU4/soil groups/PAWN/bodem370/Gt; LHM22 and ANIMO text from current v06 representative; bodem79 via unique current v06 bodem370->bodem79 lookup for the schema bodem370.',
                            'kwelklasse4_hru': 'Unique current member classes joined by |; no average, new mode, or historical class overwrite.',
                            'regions': 'Unique current Frank Gebiednummer values joined by |; no substitution of LDGB.',
                            'balances': 'Original diagnostic MSW and overall values retained; FLF and RIV1 changes cancel. No claim of physical water-balance closure.',
                            'source_reuse': 'Year checkpoints check recorded source stat/header and saved checkpoint hash. Previously read full-file hashes remain recorded.'}}
            atomic_json(stage / MANIFEST_NAME, manifest)
            summary = ('Frank LWKM/HRU v07.1\n\n'
                       'Periode: 1991-2020, 10958 dagen. CSV: komma, decimaal: punt.\n'
                       'Geselecteerde SVATs: {}\nHRUs: {}\nUnieke MODFLOW-cellen: {}\n'
                       'Gecorrigeerde SVATs: {}\nOppervlak MetaSWAP: {:.3f} m2\n'
                       'SVATs met oppervlak boven 62500 m2: {} (ongewijzigd meegenomen).\n'
                       'Maximale absolute FLF+RIV1-tegenboekingsrest: {:.9g} m3 over 30 jaar.\n\n'
                       'GLG/GHG/P5/P95 in HRU-tabellen zijn oppervlaktegewogen SVAT-kengetallen.\n'
                       'Meerdere kwelklassen of gebieden staan met | in een veld.\n'
                       'MODFLOW mm/j blijft een hoogte-equivalent van volledig celvolume op MetaSWAP-oppervlak.\n'
                       'De bestaande balansfouten blijven diagnostische velden.\n'
                       'Details en herkomst staan in het manifest en de map controle.\n').format(
                           len(ref.ids), len(ref.schemas), len(ref.ids), daily_check['changed_svats'],
                           inspected['stats']['actual_svat_area_m2'],
                           inspected['stats'].get('svat_area_above_modflow_cell_count', 0),
                           daily_check['bookkeeping_max_abs_residual_m3_30y'])
            (stage / 'LEES_RESULTAAT.txt').write_text(summary, encoding='utf-8')
            if output.exists():
                raise FileExistsError('Uitvoermap ontstond tijdens verwerking: ' + str(output))
            stage.rename(output)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    print('KLAAR: ' + str(output), flush=True)
    for name in OUTPUT_NAMES:
        print('  ' + name, flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default=str(ROOT), help='LWKM_run_resultaten_totaal')
    parser.add_argument('--base', help='Bestaande ongecorrigeerde v06-CSV')
    parser.add_argument('--audit', help='Oorspronkelijke FRANK_SVAT_BASIS_CONTROLE CSV')
    parser.add_argument('--out', help='Nieuwe uitvoermap voor de vier tabellen')
    parser.add_argument('--cache', help='Map voor gecontroleerde Flevoland-jaarresultaten')
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    try:
        return run(args)
    except KeyboardInterrupt:
        print('\nAFGEBROKEN. Voltooide jaarresultaten blijven beschikbaar; opnieuw starten hervat gecontroleerd.', file=sys.stderr)
        return 130
    except Exception as exc:
        print('STOP: ' + str(exc), file=sys.stderr, flush=True)
        print('Bestaande bronbestanden zijn niet gewijzigd. Voltooide jaarresultaten blijven beschikbaar.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
