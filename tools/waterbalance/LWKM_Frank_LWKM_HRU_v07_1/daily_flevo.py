"""Dagelijkse FLF/RIV1-boekhouding op de bestaande MODFLOW-cellen.

Bronconventie: build_modflow_svat.py, Git b06e8d576f1ced10eece35c792165b656b0a8213.
FLF positief = kwel; RIV positief = infiltratie naar laag 1. Volumes zijn m3
per dag per VOLLEDIGE MODFLOW-cel. Dit module verdeelt geen celvolume over
SVAT's en voert geen nieuwe modelsimulatie uit.

Alle bestanden worden met gewone, gesloten file handles gelezen. Geen SQLite
en geen memmaps. Jaarcheckpoints worden pas na sluiten atomair gepubliceerd.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import re
import struct
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional

import numpy as np

ENGINE_FORMAT = "FRANK_DAILY_FLEVO_V07_1"
SOURCE_REF = "b06e8d576f1ced10eece35c792165b656b0a8213"
SOURCE_SIGN_PATH = "tools/lwkm_frank/legacy/build_modflow_svat.py"
VALUE_FIELDS = (
    "orig_kwel", "orig_wegzijging", "orig_riv1_in", "orig_riv1_out",
    "corr_kwel", "corr_wegzijging", "corr_riv1_in", "corr_riv1_out",
)
COUNT_FIELDS = ("changed_days", "switch_count")
ROLES = ("flf_original", "flf_corrected", "riv1_original")


def _json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def hash_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _atomic_json(path, obj):
    path = Path(path)
    tmp = path.with_name(path.name + ".partial_" + uuid.uuid4().hex)
    try:
        with tmp.open("wb") as f:
            f.write(_json_bytes(obj))
            f.flush()
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            tmp.unlink()


def dates_in_year(year):
    day = dt.date(year, 1, 1)
    while day.year == year:
        yield day.strftime("%Y%m%d")
        day += dt.timedelta(days=1)


def _stat(path):
    st = Path(path).stat()
    return {"size_bytes": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)}


def _header(raw, size, path):
    if len(raw) < 52:
        raise ValueError("Te korte IDF-kop: " + str(path))
    magic, nx, ny = struct.unpack("<3i", raw[:12])
    if magic != 1271 or not (0 < nx <= 10000 and 0 < ny <= 10000):
        raise ValueError("Niet ondersteund IDF-formaat (verwacht 1271/float32): " + str(path))
    xmin, xmax, ymin, ymax, vmin, vmax, nodata = struct.unpack("<7f", raw[12:40])
    dx, dy = struct.unpack("<2f", raw[44:52])
    if raw[40:42] != b"\x00\x00" or dx <= 0 or dy <= 0:
        raise ValueError("Niet ondersteunde IDF-rastergeometrie: " + str(path))
    if not all(math.isfinite(v) for v in (xmin, xmax, ymin, ymax, dx, dy)):
        raise ValueError("Niet-eindige IDF-rastergeometrie: " + str(path))
    if abs(nx * dx - (xmax - xmin)) > 0.01 or abs(ny * dy - (ymax - ymin)) > 0.01:
        raise ValueError("IDF-afmetingen en celgrootte spreken elkaar tegen: " + str(path))
    if size < 52 + nx * ny * 4:
        raise ValueError("Afgebroken IDF-bestand: " + str(path))
    return (nx, ny, xmin, xmax, ymin, ymax, dx, dy), nodata


def _read_header(path):
    st = _stat(path)
    with Path(path).open("rb") as f:
        raw = f.read(52)
    if _stat(path) != st:
        raise RuntimeError("IDF veranderde tijdens broncontrole: " + str(path))
    geo, nodata = _header(raw, st["size_bytes"], path)
    return geo, nodata, st, hashlib.sha256(raw).hexdigest()


def _grid_indices(geo, x, y, require_coverage, path):
    nx, ny, xmin, xmax, ymin, ymax, dx, dy = geo
    cf = (x - xmin) / dx - 0.5
    rf = (ymax - y) / dy - 0.5
    cc, rr = np.rint(cf).astype(np.int64), np.rint(rf).astype(np.int64)
    aligned = (np.abs(cf - cc) <= 1e-5) & (np.abs(rf - rr) <= 1e-5)
    if not bool(aligned.all()):
        raise ValueError("SVAT-centra liggen niet op het IDF-raster: " + str(path))
    inside = (cc >= 0) & (cc < nx) & (rr >= 0) & (rr < ny)
    if require_coverage and not bool(inside.all()):
        raise ValueError("FLF-raster mist %d geselecteerde SVAT-cellen: %s" %
                         (int((~inside).sum()), path))
    positions = np.flatnonzero(inside)
    flat_indices = rr[inside] * nx + cc[inside]
    return positions, flat_indices


def _index(folder, prefix, wanted):
    folder = Path(folder)
    wanted = set(wanted)
    if not folder.is_dir():
        raise FileNotFoundError("Flevoland-bronmap ontbreekt: " + str(folder))
    # Niet recursief: de gecorrigeerde submap hoort nooit bij origineel.
    rx = re.compile(re.escape(prefix) + r"_(\d{8})(?:000000)?_l1\.idf$", re.I)
    out = {}
    for p in folder.iterdir():
        if not p.is_file():
            continue
        m = rx.fullmatch(p.name)
        if not m or m.group(1) not in wanted:
            continue
        stamp = m.group(1)
        if stamp in out:
            raise ValueError("Dubbele dagbron voor %s %s: %s en %s" %
                             (prefix, stamp, out[stamp], p))
        out[stamp] = p
    missing = sorted(set(wanted) - set(out))
    if missing:
        raise FileNotFoundError("%s: %d dagelijkse bestanden ontbreken; eerste %s" %
                                (folder, len(missing), ", ".join(missing[:5])))
    return out


@dataclass
class FlevoPlan:
    root: Path
    ids: np.ndarray
    x: np.ndarray
    y: np.ndarray
    start_year: int
    end_year: int
    years: dict
    indices: dict
    identity: dict
    metadata: dict


def preflight(root, ids, x, y, start_year=1991, end_year=2020,
              progress: Optional[Callable[[str], None]] = print):
    """Controleer alle dagbronnen en geometrie vóór de eerste berekening.

    root is de map LWKM_run_resultaten_totaal/modflow. ids/x/y staan in exact
    dezelfde volgorde als de door de aanroeper gewenste uitvoerarrays.
    """
    root = Path(root).resolve()
    ids = np.asarray(ids, dtype=np.int64).copy()
    x, y = np.asarray(x, dtype=np.float64).copy(), np.asarray(y, dtype=np.float64).copy()
    if ids.ndim != 1 or x.shape != ids.shape or y.shape != ids.shape or not len(ids):
        raise ValueError("SVAT, X en Y moeten niet-lege vectors met gelijke lengte zijn")
    if np.any(ids <= 0) or len(np.unique(ids)) != len(ids):
        raise ValueError("Flevoland-populatie bevat ongeldige of dubbele SVAT-IDs")
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Niet-eindige SVAT-coördinaten")
    if int(start_year) != start_year or int(end_year) != end_year or not (1900 <= start_year <= end_year <= 2200):
        raise ValueError("Ongeldige jaarperiode")
    wanted = [d for yr in range(start_year, end_year + 1) for d in dates_in_year(yr)]
    indexes = {
        "flf_original": _index(root / "bdgflf", "bdgflf", wanted),
        "flf_corrected": _index(root / "bdgflf" / "diepe_slootkwel_gecorrigeerd", "bdgflf", wanted),
        "riv1_original": _index(root / "bdgriv", "bdgriv_sys1", wanted),
    }
    h = hashlib.sha256()
    for arr, dtype in ((ids, "<i8"), (x, "<f8"), (y, "<f8")):
        h.update(np.ascontiguousarray(arr, dtype=dtype).tobytes())
    selection_sha = h.hexdigest()
    years, index_cache = {}, {}
    reference = None
    all_signature = hashlib.sha256()
    for yr in range(start_year, end_year + 1):
        entries, year_hash = [], hashlib.sha256()
        for stamp in dates_in_year(yr):
            for role in ROLES:
                path = indexes[role][stamp]
                geo, nodata, st, header_sha = _read_header(path)
                if not math.isclose(geo[6], 250.0, abs_tol=1e-7) or not math.isclose(geo[7], 250.0, abs_tol=1e-7):
                    raise ValueError("MODFLOW-cel is niet 250 x 250 m: " + str(path))
                if reference is None:
                    reference = geo
                if abs((geo[2] - reference[2]) / 250.0 - round((geo[2] - reference[2]) / 250.0)) > 1e-5 or abs((reference[5] - geo[5]) / 250.0 - round((reference[5] - geo[5]) / 250.0)) > 1e-5:
                    raise ValueError("Dagbestand heeft een verschoven MODFLOW-raster: " + str(path))
                key = (geo, role != "riv1_original")
                if key not in index_cache:
                    index_cache[key] = _grid_indices(geo, x, y, key[1], path)
                entry = {"date": stamp, "role": role, "path": str(path),
                         **st, "header_sha256": header_sha, "geometry": list(geo)}
                entries.append(entry)
                year_hash.update(_json_bytes(entry))
        sig = year_hash.hexdigest()
        years[yr] = {"sources": entries, "source_signature": sig,
                     "days": len(entries) // 3}
        all_signature.update((str(yr) + ":" + sig + "\n").encode("ascii"))
        if progress:
            progress("Broncontrole Flevoland %d: %d dagbestanden en rasterligging OK" % (yr, len(entries)))
    identity = {
        "engine_format": ENGINE_FORMAT,
        "engine_code_sha256": hash_file(Path(__file__)),
        "selection_sha256": selection_sha,
        "rows": len(ids), "root": str(root),
        "sign": "FLF positive=kwel; RIV1 positive=infiltration into MODFLOW layer 1",
        "unit": "m3 per full MODFLOW cell per day, summed over source days",
        "source_sign_reference": SOURCE_REF + ":" + SOURCE_SIGN_PATH,
        "nodata_policy": "FLF full coverage required; explicit RIV1 NoData/outside package extent=0; other NaN/Inf rejected",
    }
    metadata = {
        **identity, "start_year": start_year, "end_year": end_year,
        "days": len(wanted), "source_count": len(wanted) * 3,
        "source_inventory_sha256": all_signature.hexdigest(),
        "source_signature_basis": "path,size,mtime_ns,IDF header SHA256; whole-file SHA256 recorded while calculating",
        "geometry": list(reference),
        "unique_xy": len(np.unique(np.column_stack((x, y)), axis=0)),
    }
    return FlevoPlan(root, ids, x, y, start_year, end_year, years,
                     index_cache, identity, metadata)


def read_source(entry, plan):
    """Read and hash a complete IDF once; copy sampled values before returning."""
    path = Path(entry["path"])
    expected = {k: entry[k] for k in ("size_bytes", "mtime_ns")}
    if _stat(path) != expected:
        raise RuntimeError("Bron gewijzigd na de broncontrole: " + str(path))
    with path.open("rb") as f:
        raw = f.read()
    if _stat(path) != expected or len(raw) != expected["size_bytes"]:
        raise RuntimeError("Bron gewijzigd tijdens lezen: " + str(path))
    geo, nodata = _header(raw[:52], len(raw), path)
    if list(geo) != entry["geometry"] or hashlib.sha256(raw[:52]).hexdigest() != entry["header_sha256"]:
        raise RuntimeError("IDF-kop gewijzigd na broncontrole: " + str(path))
    role = entry["role"]
    positions, flat_indices = plan.indices[(geo, role != "riv1_original")]
    data = np.frombuffer(raw, dtype="<f4", count=geo[0] * geo[1], offset=52)
    sampled = np.asarray(data[flat_indices], dtype=np.float64)
    is_nodata = np.isnan(sampled) if math.isnan(nodata) else sampled == nodata
    unexpected_bad = (~np.isfinite(sampled) | (np.abs(sampled) >= 1e35)) & ~is_nodata
    if bool(unexpected_bad.any()):
        bad = int(np.flatnonzero(unexpected_bad)[0])
        raise ValueError("Ongeldige IDF-flux voor SVAT %d: %s" %
                         (int(plan.ids[positions[bad]]), path))
    if role != "riv1_original" and bool(is_nodata.any()):
        bad = int(np.flatnonzero(is_nodata)[0])
        raise ValueError("FLF NoData voor SVAT %d: %s" %
                         (int(plan.ids[positions[bad]]), path))
    values = np.zeros(len(plan.ids), dtype=np.float64)
    values[positions] = np.where(is_nodata, 0.0, sampled)
    receipt = {**entry, "sha256": hashlib.sha256(raw).hexdigest(),
               "package_zero_svat_count": int(len(values) - len(positions) + is_nodata.sum())}
    return values, receipt


def split_day(flf_original, flf_corrected, riv1_original):
    """Apply the signed compensation BEFORE the gross directional split."""
    fo, fc, ro = (np.asarray(v, dtype=np.float64) for v in
                  (flf_original, flf_corrected, riv1_original))
    if fo.shape != fc.shape or fo.shape != ro.shape:
        raise ValueError("Ongelijke dagvectoren")
    if not np.isfinite(fo).all() or not np.isfinite(fc).all() or not np.isfinite(ro).all():
        raise ValueError("Niet-eindige dagvector")
    delta = fc - fo
    rc = ro - delta
    error = delta + (rc - ro)
    scale = np.maximum.reduce([np.ones_like(fo), np.abs(fo), np.abs(fc), np.abs(ro), np.abs(rc)])
    if np.any(np.abs(error) > 32 * np.finfo(np.float64).eps * scale):
        raise ValueError("FLF/RIV1-tegenboeking sluit niet")
    return {
        "orig_kwel": np.maximum(fo, 0.0),
        "orig_wegzijging": np.maximum(-fo, 0.0),
        "orig_riv1_in": np.maximum(ro, 0.0),
        "orig_riv1_out": np.maximum(-ro, 0.0),
        "corr_kwel": np.maximum(fc, 0.0),
        "corr_wegzijging": np.maximum(-fc, 0.0),
        "corr_riv1_in": np.maximum(rc, 0.0),
        "corr_riv1_out": np.maximum(-rc, 0.0),
        "changed": fo != fc,
        "changed_days": (fo != fc).astype(np.uint32),
        "switch_count": (((ro < 0) & (rc > 0)) | ((ro > 0) & (rc < 0))).astype(np.uint32),
        "max_compensation_roundoff_m3": float(np.max(np.abs(error))) if error.size else 0.0,
    }


def _zeros(n):
    values = {k: np.zeros(n, dtype=np.float64) for k in VALUE_FIELDS}
    values.update({k: np.zeros(n, dtype=np.uint32) for k in COUNT_FIELDS})
    values["changed"] = np.zeros(n, dtype=bool)
    return values


def _merge(target, values):
    for key in VALUE_FIELDS + COUNT_FIELDS:
        target[key] += values[key]
    target["changed"] |= values["changed"]


def _save_checkpoint(path, receipt_path, arrays, receipt):
    tmp = path.with_name(path.name + ".partial_" + uuid.uuid4().hex)
    try:
        with tmp.open("wb") as f:
            np.savez_compressed(f, **arrays)
        digest = hash_file(tmp)
        os.replace(str(tmp), str(path))
        receipt = {**receipt, "checkpoint_sha256": digest}
        _atomic_json(receipt_path, receipt)
        return receipt
    finally:
        if tmp.exists():
            tmp.unlink()


def _load_checkpoint(path, receipt_path, expected, n, progress):
    if not path.exists() or not receipt_path.exists():
        if (path.exists() or receipt_path.exists()) and progress:
            progress("Onvolledig jaarcheckpoint wordt opnieuw berekend: " + path.name)
        return None
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if any(receipt.get(k) != v for k, v in expected.items()):
            if progress:
                progress("Gewijzigde bron of selectie; jaar wordt opnieuw berekend: " + path.name)
            return None
        if hash_file(path) != receipt.get("checkpoint_sha256"):
            raise ValueError("checkpoint hash verschilt")
        with np.load(path, allow_pickle=False) as z:
            arrays = {k: z[k].copy() for k in VALUE_FIELDS + COUNT_FIELDS + ("changed",)}
        if any(v.shape != (n,) for v in arrays.values()):
            raise ValueError("checkpoint vectorlengte verschilt")
        if any(not np.isfinite(arrays[k]).all() or np.any(arrays[k] < 0) for k in VALUE_FIELDS):
            raise ValueError("checkpoint bevat ongeldige bruto-volumes")
        if arrays["changed"].dtype != np.dtype(bool):
            raise ValueError("checkpoint heeft onjuiste indicator")
        if any(arrays[k].dtype != np.dtype(np.uint32) for k in COUNT_FIELDS):
            raise ValueError("checkpoint heeft onjuiste dagtellers")
        if not np.array_equal(arrays["changed"], arrays["changed_days"] > 0):
            raise ValueError("checkpoint indicator en dagteller verschillen")
        return arrays, receipt
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile) as exc:
        if progress:
            progress("Onbruikbaar jaarcheckpoint wordt opnieuw berekend (%s): %s" % (exc, path.name))
        return None


def compute(plan, cache_dir, progress: Optional[Callable[[str], None]] = print):
    """Calculate or reuse complete annual results, returning arrays in plan order.

    Reuse validates input path/size/mtime/header and checkpoint SHA256. Whole-IDF
    SHA256 hashes are retained from the original read, but not reread on reuse.
    The caller must serialize writers to cache_dir (the package launcher does).
    """
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    total = _zeros(len(plan.ids))
    year_reports = []
    created = reused = 0
    for year in range(plan.start_year, plan.end_year + 1):
        source = plan.years[year]
        for entry in source["sources"]:
            if _stat(entry["path"]) != {k: entry[k] for k in ("size_bytes", "mtime_ns")}:
                raise RuntimeError("Bron gewijzigd na de broncontrole: " + entry["path"])
        npz_path = cache_dir / ("FLEVO_%d.npz" % year)
        json_path = cache_dir / ("FLEVO_%d.json" % year)
        expected = {"engine_identity": plan.identity, "year": year, "complete": True,
                    "source_signature": source["source_signature"], "days": source["days"]}
        cached = _load_checkpoint(npz_path, json_path, expected, len(plan.ids), progress)
        if cached is not None:
            sums, receipt = cached
            reused += 1
            if progress:
                progress("Hergebruik Flevoland %d: %d gecontroleerde dagen" % (year, source["days"]))
        else:
            sums = _zeros(len(plan.ids))
            source_receipts, max_error = [], 0.0
            for i in range(0, len(source["sources"]), 3):
                entries = source["sources"][i:i + 3]
                values = {}
                for entry in entries:
                    values[entry["role"]], rec = read_source(entry, plan)
                    source_receipts.append(rec)
                daily = split_day(values["flf_original"], values["flf_corrected"], values["riv1_original"])
                _merge(sums, daily)
                max_error = max(max_error, daily["max_compensation_roundoff_m3"])
                count = i // 3 + 1
                if progress and (count % 30 == 0 or count == source["days"]):
                    progress("Flevoland %d: %d / %d dagen" % (year, count, source["days"]))
            # Check source metadata again before publishing a reusable year.
            for entry in source["sources"]:
                if _stat(entry["path"]) != {k: entry[k] for k in ("size_bytes", "mtime_ns")}:
                    raise RuntimeError("Bron gewijzigd tijdens jaarberekening: " + entry["path"])
            receipt = _save_checkpoint(npz_path, json_path, sums, {
                **expected, "sources": source_receipts,
                "changed_svat_count": int(sums["changed"].sum()),
                "max_daily_compensation_roundoff_m3": max_error,
                "complete": True,
            })
            created += 1
        _merge(total, sums)
        year_reports.append({"year": year, "days": source["days"],
                             "source_signature": source["source_signature"],
                             "checkpoint": str(npz_path), "receipt": str(json_path),
                             "checkpoint_sha256": receipt["checkpoint_sha256"],
                             "receipt_sha256": hash_file(json_path),
                             "changed_svat_count": int(sums["changed"].sum()),
                             "max_daily_compensation_roundoff_m3": receipt["max_daily_compensation_roundoff_m3"]})
    delta_flf = ((total["corr_kwel"] - total["corr_wegzijging"]) -
                 (total["orig_kwel"] - total["orig_wegzijging"]))
    delta_riv = ((total["corr_riv1_in"] - total["corr_riv1_out"]) -
                 (total["orig_riv1_in"] - total["orig_riv1_out"]))
    error = delta_flf + delta_riv
    scale = np.maximum(1.0, sum(total[k] for k in VALUE_FIELDS))
    if np.any(np.abs(error) > 2e-12 * scale + 1e-7):
        raise ValueError("Geaccumuleerde FLF/RIV1-tegenboeking sluit niet")
    # A source read in an earlier year must still belong to the same input snapshot.
    for source_year in plan.years.values():
        for entry in source_year["sources"]:
            if _stat(entry["path"]) != {k: entry[k] for k in ("size_bytes", "mtime_ns")}:
                raise RuntimeError("Bron gewijzigd tijdens de totale berekening: " + entry["path"])
    metadata = {
        **plan.metadata, "years": year_reports,
        "created_years": created, "reused_years": reused,
        "changed_svat_count": int(total["changed"].sum()),
        "switch_svat_count": int((total["switch_count"] > 0).sum()),
        "max_accumulated_compensation_roundoff_m3": float(np.max(np.abs(error))),
        "reuse_validation": "Source path/size/mtime_ns/header SHA256 plus checkpoint SHA256; stored whole-IDF hashes are not rehashed on reuse",
        "status": "COMPLETE_DAILY_BOOKKEEPING_CORRECTION_NOT_NEW_MODEL_RUN",
    }
    return {"arrays": total, "metadata": metadata}
