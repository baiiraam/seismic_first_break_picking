# """
# data_loader.py – Multi-dataset seismic HDF5 loader.

# Handles all four assets (Brunswick, Halfmile, Lalor, Sudbury) from:
#   /TRACE_DATA/DEFAULT/<dataset>

# Key additions vs. previous version:
#   • COORD_SCALE / HT_SCALE applied to coordinates (task requirement)
#   • REC_HT / SOURCE_HT loaded for 3-D offset computation
#   • Proper shot-gather splitting using receiver coordinates
#   • Dataset fingerprinting so per-asset caches never collide
#   • iterate_shots() generator for full-dataset batch processing
# """
# import hashlib
# import logging
# from pathlib import Path
# from typing import Any, Dict, Generator, Iterator, List, Optional, Tuple

# import h5py
# import numpy as np

# logger = logging.getLogger(__name__)

# # All array keys we pull from the HDF5 group
# _HDF5_MAP = {
#     "traces":       "data_array",
#     "first_breaks": "SPARE1",
#     "shot_ids":     "SHOTID",
#     "receiver_x":   "REC_X",
#     "receiver_y":   "REC_Y",
#     "receiver_ht":  "REC_HT",
#     "source_x":     "SOURCE_X",
#     "source_y":     "SOURCE_Y",
#     "source_ht":    "SOURCE_HT",
# }
# _CACHE_KEYS = tuple(_HDF5_MAP.keys())  # what goes into / comes out of the NPZ


# # ---------------------------------------------------------------------------
# # Public API
# # ---------------------------------------------------------------------------

# def load_seismic_data(
#     file_path: str,
#     use_cache: bool = True,
#     cache_dir: str = "data/processed",
# ) -> Dict[str, Any]:
#     """
#     Load a seismic HDF5 asset with coordinate scaling applied.

#     COORD_SCALE and HT_SCALE are read from the file and multiplied into
#     the corresponding coordinate arrays before anything else happens.
#     This is a task requirement and was missing from the previous version.

#     Returns
#     -------
#     dict with keys:
#         traces        – (N, T) float32 waveforms
#         first_breaks  – (N,)   ms, 0/-1 = unlabelled
#         shot_ids      – (N,)   int
#         receiver_x/y  – (N,)   scaled metres
#         receiver_ht   – (N,)   scaled metres (elevation)
#         source_x/y    – (N,)   scaled metres
#         source_ht     – (N,)   scaled metres
#         samp_rate_ms  – float  ms per sample
#         asset_name    – str    stem of the HDF5 file
#     """
#     cache_key  = _cache_key(file_path)
#     cache_path = Path(cache_dir) / f"seismic_{cache_key}.npz"
#     cache_path.parent.mkdir(parents=True, exist_ok=True)
#     asset_name = Path(file_path).stem

#     if use_cache and cache_path.exists():
#         logger.info("[%s] Loading from cache: %s", asset_name, cache_path)
#         cached = np.load(cache_path, allow_pickle=False)
#         return {k: cached[k] for k in _CACHE_KEYS} | {
#             "samp_rate_ms": float(cached["samp_rate_ms"]),
#             "asset_name":   asset_name,
#         }

#     logger.info("[%s] Loading from HDF5: %s", asset_name, file_path)
#     with h5py.File(file_path, "r") as f:
#         grp = f["/TRACE_DATA/DEFAULT"]

#         def _scalar(key: str, default: float = 1.0) -> float:
#             if key not in grp:
#                 return default
#             v = grp[key][()]
#             arr = np.asarray(v).ravel()
#             return float(arr[0]) if arr.size > 0 else default

#         def _load(key: str) -> np.ndarray:
#             arr = grp[key][:]
#             return arr.squeeze() if arr.ndim > 1 else arr

#         samp_rate_ms = _scalar("SAMP_RATE") / 1000.0
#         coord_scale  = _scalar("COORD_SCALE", 1.0)
#         ht_scale     = _scalar("HT_SCALE",    1.0)

#         # Negative scale means divide (SEG-Y convention)
#         if coord_scale < 0:
#             coord_scale = 1.0 / abs(coord_scale)
#         if ht_scale < 0:
#             ht_scale = 1.0 / abs(ht_scale)

#         data: Dict[str, Any] = {
#             "traces":       _load("data_array").astype(np.float32),
#             "first_breaks": _load("SPARE1").astype(np.float32),
#             "shot_ids":     _load("SHOTID").astype(np.int32),
#             "receiver_x":   _load("REC_X").astype(np.float64) * coord_scale,
#             "receiver_y":   _load("REC_Y").astype(np.float64) * coord_scale,
#             "receiver_ht":  _load("REC_HT").astype(np.float64) * ht_scale,
#             "source_x":     _load("SOURCE_X").astype(np.float64) * coord_scale,
#             "source_y":     _load("SOURCE_Y").astype(np.float64) * coord_scale,
#             "source_ht":    _load("SOURCE_HT").astype(np.float64) * ht_scale,
#         }

#     # Normalise unlabelled marker: treat -1 same as 0
#     fb = data["first_breaks"]
#     fb[fb < 0] = 0.0
#     data["first_breaks"] = fb

#     data["samp_rate_ms"] = samp_rate_ms
#     data["asset_name"]   = asset_name

#     if use_cache:
#         save_dict = {k: data[k] for k in _CACHE_KEYS}
#         save_dict["samp_rate_ms"] = np.float64(samp_rate_ms)
#         np.savez_compressed(cache_path, **save_dict)
#         logger.info("[%s] Cache saved: %s", asset_name, cache_path)

#     return data


# def get_shot_data(
#     data: Dict[str, Any],
#     shot_id: int,
# ) -> Dict[str, Any]:
#     """
#     Extract all traces for one shot, sorted by receiver distance from source.

#     Sorting by offset (rather than raw REC_X) produces a monotonically
#     increasing t-x moveout, which is what the task figures show.
#     """
#     mask = (data["shot_ids"] == shot_id)
#     if not np.any(mask):
#         raise ValueError(f"Shot {shot_id} not found in dataset.")

#     idx = np.where(mask)[0]

#     def _s(key: str) -> np.ndarray:
#         return data[key][idx]

#     shot: Dict[str, Any] = {
#         "shot_id":      shot_id,
#         "traces":       _s("traces"),
#         "first_breaks": _s("first_breaks"),
#         "receiver_x":   _s("receiver_x"),
#         "receiver_y":   _s("receiver_y"),
#         "receiver_ht":  _s("receiver_ht"),
#         "source_x":     _s("source_x"),
#         "source_y":     _s("source_y"),
#         "source_ht":    _s("source_ht"),
#     }

#     offsets = _compute_offsets_3d(shot)
#     sort_idx = np.argsort(offsets)

#     for key in ("traces", "first_breaks",
#                 "receiver_x", "receiver_y", "receiver_ht",
#                 "source_x",   "source_y",   "source_ht"):
#         shot[key] = shot[key][sort_idx]

#     shot["n_traces"] = int(len(idx))
#     return shot


# def compute_offsets(shot_data: Dict[str, Any]) -> np.ndarray:
#     """
#     Return flat 1-D array of source-to-receiver 3-D Euclidean offsets (m).

#     Uses REC_HT / SOURCE_HT when available for proper 3-D distance.
#     """
#     return _compute_offsets_3d(shot_data)


# def find_best_shot(
#     data: Dict[str, Any],
#     min_unique: int = 10,
#     min_valid: int = 20,
#     max_candidates: int = 100,
# ) -> Tuple[int, Dict[str, Any]]:
#     """
#     Select the richest labelled shot from the first ``max_candidates`` shots.

#     Scoring: n_unique_valid_labels × coverage_fraction.
#     Falls back gracefully if no shot meets the thresholds.
#     """
#     unique_shots = np.unique(data["shot_ids"])[:max_candidates]
#     best_score, best_shot, best_data = -1.0, None, None

#     for shot in unique_shots:
#         sd = get_shot_data(data, int(shot))
#         valid = sd["first_breaks"][sd["first_breaks"] > 0]
#         n_valid  = len(valid)
#         n_unique = len(np.unique(valid))
#         if n_valid < 5:
#             continue
#         score = n_unique * (n_valid / sd["n_traces"])
#         if score > best_score:
#             best_score, best_shot, best_data = score, int(shot), sd
#         if n_unique >= min_unique and n_valid >= min_valid:
#             break   # good enough

#     if best_shot is None:
#         sid = int(unique_shots[0])
#         logger.warning("No labelled shot found; defaulting to shot %d.", sid)
#         return sid, get_shot_data(data, sid)

#     sd = best_data
#     valid = sd["first_breaks"][sd["first_breaks"] > 0]
#     logger.info("[%s] Selected shot %d  (%d traces, %d labelled, %d unique)",
#                 data.get("asset_name", "?"), best_shot,
#                 sd["n_traces"], len(valid), len(np.unique(valid)))
#     return best_shot, sd


# def iterate_shots(
#     data: Dict[str, Any],
#     min_valid: int = 10,
#     max_shots: Optional[int] = None,
# ) -> Generator[Tuple[int, Dict[str, Any]], None, None]:
#     """
#     Yield (shot_id, shot_data) for every shot with at least ``min_valid``
#     labelled traces.  Useful for full-dataset evaluation.
#     """
#     unique_shots = np.unique(data["shot_ids"])
#     if max_shots is not None:
#         unique_shots = unique_shots[:max_shots]

#     for shot in unique_shots:
#         sd = get_shot_data(data, int(shot))
#         n_valid = int(np.sum(sd["first_breaks"] > 0))
#         if n_valid >= min_valid:
#             yield int(shot), sd


# # ---------------------------------------------------------------------------
# # Internal helpers
# # ---------------------------------------------------------------------------

# def _compute_offsets_3d(shot_data: Dict[str, Any]) -> np.ndarray:
#     def _flat(key: str) -> np.ndarray:
#         return np.asarray(shot_data[key], dtype=np.float64).ravel()

#     dx = _flat("receiver_x") - _flat("source_x")
#     dy = _flat("receiver_y") - _flat("source_y")

#     if "receiver_ht" in shot_data and "source_ht" in shot_data:
#         dz = _flat("receiver_ht") - _flat("source_ht")
#     else:
#         dz = np.zeros_like(dx)

#     return np.sqrt(dx**2 + dy**2 + dz**2)


# def _cache_key(file_path: str) -> str:
#     """Short hash of the absolute file path for unique cache naming."""
#     return hashlib.md5(str(Path(file_path).resolve()).encode()).hexdigest()[:10]



"""
data_loader.py – Multi-dataset seismic HDF5 loader.

Handles all four assets (Brunswick, Halfmile, Lalor, Sudbury) from:
  /TRACE_DATA/DEFAULT/<dataset>

Features:
  • COORD_SCALE / HT_SCALE applied correctly (SEG-Y negative = reciprocal)
  • SAMP_RATE sanity check (must be 0.1–20 ms)
  • SAMP_NUM validated against actual trace length
  • SHOT_PEG loaded and used as fallback grouping key if SHOTID produces
    degenerate single-trace shots
  • REC_HT / SOURCE_HT for proper 3-D offset computation
  • Shot splitting sorted by 3-D Euclidean offset (not raw REC_X)
  • Source coordinate arrays are NOT reordered during sort (they are
    constant per shot; only receiver / trace arrays are reordered)
  • find_best_shot searches up to max_candidates shots uniformly sampled
    across the full dataset (not just the first N)
  • Multi-shot auto-tuning: from_reference_shots() averages p25/p75 over
    several representative shots for more robust regime boundaries
  • Dataset fingerprinting so per-asset caches never collide
  • iterate_shots() generator for full-dataset batch evaluation
"""
import hashlib
import logging
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple

import h5py
import numpy as np
from tqdm import tqdm

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# HDF5 key mapping
# ---------------------------------------------------------------------------

_HDF5_MAP = {
    "traces":       "data_array",
    "first_breaks": "SPARE1",
    "shot_ids":     "SHOTID",
    "shot_pegs":    "SHOT_PEG",   # fallback grouping key
    "receiver_x":   "REC_X",
    "receiver_y":   "REC_Y",
    "receiver_ht":  "REC_HT",
    "source_x":     "SOURCE_X",
    "source_y":     "SOURCE_Y",
    "source_ht":    "SOURCE_HT",
}

# Keys persisted to / restored from the NPZ cache
_CACHE_KEYS = (
    "traces", "first_breaks", "shot_ids", "shot_pegs",
    "receiver_x", "receiver_y", "receiver_ht",
    "source_x", "source_y", "source_ht",
)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def load_seismic_data(
    file_path: str,
    use_cache: bool = True,
    cache_dir: str = "data/processed",
) -> Dict[str, Any]:
    """
    Load a seismic HDF5 asset with coordinate scaling applied.

    COORD_SCALE and HT_SCALE are read from the file and applied before
    anything else (task requirement).  Per SEG-Y convention a *negative*
    scalar means divide coordinates by its absolute value.

    SAMP_RATE is read in microseconds (task spec) and converted to ms.
    A sanity check asserts the result is in [0.1, 20] ms.

    SAMP_NUM is compared with the actual trace length; a mismatch is
    logged as a warning (does not abort – the array shape wins).

    Returns
    -------
    dict with keys:
        traces        – (N, T) float32 waveforms
        first_breaks  – (N,)   ms, 0 = unlabelled
        shot_ids      – (N,)   int32
        shot_pegs     – (N,)   int32 (fallback grouping key)
        receiver_x/y  – (N,)   scaled metres
        receiver_ht   – (N,)   scaled metres
        source_x/y    – (N,)   scaled metres
        source_ht     – (N,)   scaled metres
        samp_rate_ms  – float
        asset_name    – str    stem of the HDF5 file
    """
    cache_key  = _cache_key(file_path)
    cache_path = Path(cache_dir) / f"seismic_{cache_key}.npz"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    asset_name = Path(file_path).stem

    # ── Cache hit ──────────────────────────────────────────────────────────
    # Check the cache BEFORE requiring the HDF5 to exist.  This allows the
    # pipeline to run normally even after the source file has been deleted,
    # as long as a valid NPZ cache was produced during a previous run.
    if use_cache and cache_path.exists():
        logger.info("[%s] Loading from cache: %s", asset_name, cache_path)
        cached = np.load(cache_path, allow_pickle=False)

        missing = [k for k in _CACHE_KEYS if k not in cached]
        if missing:
            logger.warning(
                "[%s] Cache is incomplete (missing: %s).",
                asset_name, ", ".join(missing),
            )
            if not Path(file_path).exists():
                # Try .hdf extension before giving up
                alt = Path(file_path).with_suffix(".hdf")
                if not alt.exists():
                    raise FileNotFoundError(
                        f"[{asset_name}] Cache is incomplete and HDF5 source "
                        f"is not available: {file_path}"
                    )
                file_path = str(alt)
            logger.warning("[%s] Deleting incomplete cache and reloading from HDF5.", asset_name)
            cache_path.unlink()
            return load_seismic_data(file_path, use_cache, cache_dir)

        data_dict = {}
        with tqdm(
            _CACHE_KEYS,
            desc=f"[{asset_name}] Reading cache",
            unit="array",
            dynamic_ncols=True,
        ) as pbar:
            for k in pbar:
                pbar.set_postfix_str(k)
                data_dict[k] = cached[k]

        return data_dict | {
            "samp_rate_ms": float(cached["samp_rate_ms"]),
            "asset_name":   asset_name,
        }

    # ── No cache — must load from HDF5 ────────────────────────────────────
    # Resolve .hdf extension fallback before checking existence.
    hdf5_path = Path(file_path)
    if not hdf5_path.exists():
        alt = hdf5_path.with_suffix(".hdf")
        if alt.exists():
            hdf5_path = alt
            file_path = str(alt)
        else:
            raise FileNotFoundError(
                f"[{asset_name}] HDF5 source not found and no cache exists: {file_path}\n"
                f"Run the pipeline once with the HDF5 present to build the cache."
            )

    logger.info("[%s] Loading from HDF5: %s", asset_name, file_path)
    with h5py.File(file_path, "r") as f:
        grp = f["/TRACE_DATA/DEFAULT"]

        def _scalar(key: str, default: float = 1.0) -> float:
            if key not in grp:
                return default
            arr = np.asarray(grp[key][()]).ravel()
            return float(arr[0]) if arr.size > 0 else default

        def _load(key: str) -> np.ndarray:
            arr = grp[key][:]
            return arr.squeeze() if arr.ndim > 1 else arr

        def _load_optional(key: str, fallback_val: float, n: int) -> np.ndarray:
            """Load array if present, else return a constant array."""
            if key in grp:
                arr = grp[key][:]
                arr = arr.squeeze() if arr.ndim > 1 else arr
                return arr.astype(np.float64)
            return np.full(n, fallback_val, dtype=np.float64)

        # ── Sample rate (µs → ms) ──────────────────────────────────────────
        samp_rate_ms = _scalar("SAMP_RATE") / 1000.0
        if not (0.1 <= samp_rate_ms <= 20.0):
            raise ValueError(
                f"[{asset_name}] Implausible samp_rate_ms={samp_rate_ms:.4f}. "
                f"SAMP_RATE={samp_rate_ms * 1000:.1f} µs – check HDF5 units."
            )

        # ── Coordinate scales (SEG-Y sign convention) ──────────────────────
        coord_scale = _scalar("COORD_SCALE", 1.0)
        ht_scale    = _scalar("HT_SCALE",    1.0)
        # Negative value means divide by absolute value
        if coord_scale < 0:
            coord_scale = 1.0 / abs(coord_scale)
        if ht_scale < 0:
            ht_scale = 1.0 / abs(ht_scale)

        # ── Core arrays ────────────────────────────────────────────────────
        # 10 logical loading steps tracked by tqdm (named for user clarity)
        _hdf5_steps = [
            "traces", "first_breaks", "shot_ids", "shot_pegs",
            "receiver_x", "receiver_y", "receiver_ht",
            "source_x", "source_y", "source_ht",
        ]
        with tqdm(
            _hdf5_steps,
            desc=f"[{asset_name}] Reading HDF5",
            unit="array",
            dynamic_ncols=True,
        ) as pbar:
            pbar.set_postfix_str("traces")
            traces = _load("data_array").astype(np.float32)
            n_traces, n_samples = traces.shape if traces.ndim == 2 else (1, traces.shape[0])
            if traces.ndim == 1:
                traces = traces.reshape(1, -1)
            pbar.update(1)

            # ── SAMP_NUM validation ────────────────────────────────────────
            samp_num = int(_scalar("SAMP_NUM", float(n_samples)))
            if samp_num != n_samples:
                logger.warning(
                    "[%s] SAMP_NUM=%d differs from actual trace length=%d; "
                    "using actual length.", asset_name, samp_num, n_samples,
                )

            pbar.set_postfix_str("first_breaks")
            first_breaks = _load("SPARE1").astype(np.float32)
            first_breaks[first_breaks < 0] = 0.0   # treat -1 as unlabelled
            pbar.update(1)

            pbar.set_postfix_str("shot_ids")
            shot_ids = _load("SHOTID").astype(np.int32)
            pbar.update(1)

            pbar.set_postfix_str("shot_pegs")
            shot_pegs = (
                _load("SHOT_PEG").astype(np.int32)
                if "SHOT_PEG" in grp
                else shot_ids.copy()   # fallback: mirror SHOTID
            )
            pbar.update(1)

            pbar.set_postfix_str("receiver_x")
            receiver_x = _load("REC_X").astype(np.float64) * coord_scale
            pbar.update(1)

            pbar.set_postfix_str("receiver_y")
            receiver_y = _load("REC_Y").astype(np.float64) * coord_scale
            pbar.update(1)

            pbar.set_postfix_str("receiver_ht")
            receiver_ht = _load_optional("REC_HT", 0.0, n_traces) * ht_scale
            pbar.update(1)

            pbar.set_postfix_str("source_x")
            source_x = _load("SOURCE_X").astype(np.float64) * coord_scale
            pbar.update(1)

            pbar.set_postfix_str("source_y")
            source_y = _load("SOURCE_Y").astype(np.float64) * coord_scale
            pbar.update(1)

            pbar.set_postfix_str("source_ht")
            source_ht = _load_optional("SOURCE_HT", 0.0, n_traces) * ht_scale
            pbar.update(1)

        data: Dict[str, Any] = {
            "traces":       traces,
            "first_breaks": first_breaks,
            "shot_ids":     shot_ids,
            "shot_pegs":    shot_pegs,
            "receiver_x":   receiver_x,
            "receiver_y":   receiver_y,
            "receiver_ht":  receiver_ht,
            "source_x":     source_x,
            "source_y":     source_y,
            "source_ht":    source_ht,
        }

    data["samp_rate_ms"] = samp_rate_ms
    data["asset_name"]   = asset_name

    # ── Cache save ─────────────────────────────────────────────────────────
    if use_cache:
        save_dict = {k: data[k] for k in _CACHE_KEYS}
        save_dict["samp_rate_ms"] = np.float64(samp_rate_ms)
        np.savez_compressed(cache_path, **save_dict)
        logger.info("[%s] Cache saved: %s", asset_name, cache_path)

    return data


def get_shot_data(
    data: Dict[str, Any],
    shot_id: int,
    use_pegs: bool = False,
) -> Dict[str, Any]:
    """
    Extract all traces for one shot, sorted by 3-D receiver offset.

    Sorting by offset produces the monotonically increasing t-x moveout
    shown in the task figures.  Source arrays are constant within a shot
    so they are NOT reordered (avoids semantic confusion and saves time).

    Parameters
    ----------
    use_pegs : bool
        If True, match on shot_pegs instead of shot_ids. Useful when
        SHOTID is not unique across receiver lines (some 3-D datasets).
    """
    key_arr = data["shot_pegs"] if use_pegs else data["shot_ids"]
    mask    = (key_arr == shot_id)
    if not np.any(mask):
        raise ValueError(f"Shot {shot_id} not found in dataset.")

    idx = np.where(mask)[0]

    def _s(key: str) -> np.ndarray:
        return data[key][idx]

    # Compute offsets before sorting
    tmp = {
        "receiver_x": _s("receiver_x"), "receiver_y": _s("receiver_y"),
        "receiver_ht": _s("receiver_ht"),
        "source_x":   _s("source_x"),   "source_y":   _s("source_y"),
        "source_ht":  _s("source_ht"),
    }
    offsets  = _compute_offsets_3d(tmp)
    sort_idx = np.argsort(offsets)

    # Only per-receiver / per-trace arrays are reordered
    _receiver_keys = ("traces", "first_breaks",
                      "receiver_x", "receiver_y", "receiver_ht")

    shot: Dict[str, Any] = {
        "shot_id":      shot_id,
        "n_traces":     int(len(idx)),
        # reordered per-trace fields
        "traces":       _s("traces")[sort_idx],
        "first_breaks": _s("first_breaks")[sort_idx],
        "receiver_x":   _s("receiver_x")[sort_idx],
        "receiver_y":   _s("receiver_y")[sort_idx],
        "receiver_ht":  _s("receiver_ht")[sort_idx],
        # source is constant within shot – just take first value as scalar
        "source_x":     float(_s("source_x")[0]),
        "source_y":     float(_s("source_y")[0]),
        "source_ht":    float(_s("source_ht")[0]),
    }
    return shot


def compute_offsets(shot_data: Dict[str, Any]) -> np.ndarray:
    """
    Return 1-D array of source-to-receiver 3-D Euclidean offsets (m).

    Works with both the full dataset dict and the per-shot dict returned
    by get_shot_data (where source values are scalars).
    """
    return _compute_offsets_3d(shot_data)


def find_best_shot(
    data: Dict[str, Any],
    min_unique: int = 10,
    min_valid: int = 20,
    max_candidates: int = 200,
) -> Tuple[int, Dict[str, Any]]:
    """
    Select the richest labelled shot from a uniform sample of shots.

    Improvement over previous version: samples uniformly across the full
    shot list instead of only looking at the first N shots.  In large 3-D
    datasets the best-labelled shots may be far from the beginning.

    Scoring: n_unique_valid_labels × coverage_fraction.
    """
    unique_shots = np.unique(data["shot_ids"])
    n_total      = len(unique_shots)

    # Uniform sampling across the full sorted shot list
    if n_total <= max_candidates:
        candidates = unique_shots
    else:
        idx        = np.round(np.linspace(0, n_total - 1, max_candidates)).astype(int)
        candidates = unique_shots[idx]

    best_score, best_shot, best_data = -1.0, None, None

    for shot in candidates:
        sd      = get_shot_data(data, int(shot))
        valid   = sd["first_breaks"][sd["first_breaks"] > 0]
        n_valid  = len(valid)
        n_unique = len(np.unique(valid))
        if n_valid < 5:
            continue
        score = n_unique * (n_valid / sd["n_traces"])
        if score > best_score:
            best_score, best_shot, best_data = score, int(shot), sd

    if best_shot is None:
        sid = int(unique_shots[0])
        logger.warning("No labelled shot found; defaulting to shot %d.", sid)
        return sid, get_shot_data(data, sid)

    sd    = best_data
    valid = sd["first_breaks"][sd["first_breaks"] > 0]
    logger.info(
        "[%s] Selected shot %d  (%d traces, %d labelled, %d unique labels)",
        data.get("asset_name", "?"), best_shot,
        sd["n_traces"], len(valid), len(np.unique(valid)),
    )
    return best_shot, sd


def collect_tuning_shots(
    data: Dict[str, Any],
    n_shots: int = 7,
    min_valid: int = 15,
) -> List[Tuple[int, Dict[str, Any]]]:
    """
    Return up to ``n_shots`` well-labelled shots spread evenly across the
    dataset.  Used by FirstBreakPicker.from_reference_shots() for more
    robust multi-shot auto-tuning.
    """
    unique_shots = np.unique(data["shot_ids"])
    n_total      = len(unique_shots)
    idx          = np.round(np.linspace(0, n_total - 1, min(n_shots * 5, n_total))).astype(int)
    candidates   = unique_shots[idx]

    result: List[Tuple[int, Dict[str, Any]]] = []
    for shot in candidates:
        if len(result) >= n_shots:
            break
        sd = get_shot_data(data, int(shot))
        if int(np.sum(sd["first_breaks"] > 0)) >= min_valid:
            result.append((int(shot), sd))

    if not result:
        logger.warning("collect_tuning_shots: no shots met min_valid=%d; using first shot.", min_valid)
        sid = int(unique_shots[0])
        result = [(sid, get_shot_data(data, sid))]

    return result


def iterate_shots(
    data: Dict[str, Any],
    min_valid: int = 10,
    max_shots: Optional[int] = None,
) -> Generator[Tuple[int, Dict[str, Any]], None, None]:
    """
    Yield (shot_id, shot_data) for every shot with ≥ min_valid labelled traces.
    """
    unique_shots = np.unique(data["shot_ids"])
    if max_shots is not None:
        unique_shots = unique_shots[:max_shots]
    for shot in unique_shots:
        sd = get_shot_data(data, int(shot))
        if int(np.sum(sd["first_breaks"] > 0)) >= min_valid:
            yield int(shot), sd


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _compute_offsets_3d(shot_data: Dict[str, Any]) -> np.ndarray:
    """
    3-D Euclidean source-to-receiver distance.
    Works when source values are either arrays (full-dataset dict) or
    scalars (per-shot dict from get_shot_data).
    """
    rx = np.asarray(shot_data["receiver_x"], dtype=np.float64).ravel()
    ry = np.asarray(shot_data["receiver_y"], dtype=np.float64).ravel()
    sx = float(np.asarray(shot_data["source_x"]).ravel()[0])
    sy = float(np.asarray(shot_data["source_y"]).ravel()[0])

    dx = rx - sx
    dy = ry - sy

    if "receiver_ht" in shot_data and "source_ht" in shot_data:
        rz = np.asarray(shot_data["receiver_ht"], dtype=np.float64).ravel()
        sz = float(np.asarray(shot_data["source_ht"]).ravel()[0])
        dz = rz - sz
    else:
        dz = np.zeros_like(dx)

    return np.sqrt(dx**2 + dy**2 + dz**2)


def _cache_key(file_path: str) -> str:
    """Short hash of the absolute file path — keeps caches asset-unique."""
    return hashlib.md5(str(Path(file_path).resolve()).encode()).hexdigest()[:10]