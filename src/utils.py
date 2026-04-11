# """
# utils.py – Metrics, outlier removal, SNR, and cross-dataset helpers.
# """
# import json
# import logging
# from pathlib import Path
# from typing import Dict, List, Optional, Tuple

# import numpy as np
# from scipy.signal import butter, filtfilt

# logger = logging.getLogger(__name__)


# # ---------------------------------------------------------------------------
# # Metrics
# # ---------------------------------------------------------------------------

# def calculate_metrics(
#     true_labels: np.ndarray,
#     predictions: np.ndarray,
# ) -> Dict[str, object]:
#     """
#     Compute standard first-break accuracy metrics on labelled traces only.
#     Labels ≤ 0 are treated as unlabelled and excluded.
#     """
#     valid = true_labels > 0
#     tv, pv = true_labels[valid], predictions[valid]

#     if len(tv) == 0:
#         logger.warning("No valid labels; metrics set to zero.")
#         return {k: 0.0 for k in (
#             "mae", "median_absolute_error", "std_error", "mean_error",
#             "within_25ms", "within_50ms", "within_100ms", "n_valid",
#         )}

#     errors     = pv - tv
#     abs_errors = np.abs(errors)
#     n          = len(tv)

#     return {
#         "mae":                   float(np.mean(abs_errors)),
#         "median_absolute_error": float(np.median(abs_errors)),
#         "std_error":             float(np.std(errors)),
#         "mean_error":            float(np.mean(errors)),
#         "within_25ms":           float(np.sum(abs_errors <= 25) / n * 100),
#         "within_50ms":           float(np.sum(abs_errors <= 50) / n * 100),
#         "within_100ms":          float(np.sum(abs_errors <= 100) / n * 100),
#         "n_valid":               int(n),
#         "errors":                errors,        # kept as array for plots
#         "abs_errors":            abs_errors,
#     }


# def summarise_dataset_metrics(
#     per_shot_metrics: List[Dict],
#     asset_name: str = "",
# ) -> Dict[str, float]:
#     """
#     Aggregate per-shot metrics into a single dataset-level summary.

#     Called when iterating over all shots for a full-dataset evaluation.
#     """
#     if not per_shot_metrics:
#         return {}

#     maes    = [m["mae"]                   for m in per_shot_metrics if m["n_valid"] > 0]
#     medians = [m["median_absolute_error"] for m in per_shot_metrics if m["n_valid"] > 0]
#     w50     = [m["within_50ms"]           for m in per_shot_metrics if m["n_valid"] > 0]
#     n_valid = sum(m["n_valid"]            for m in per_shot_metrics)

#     summary = {
#         "asset":                  asset_name,
#         "n_shots_evaluated":      len(per_shot_metrics),
#         "total_valid_traces":     n_valid,
#         "mean_mae_ms":            float(np.mean(maes)),
#         "median_mae_ms":          float(np.median(maes)),
#         "mean_median_ae_ms":      float(np.mean(medians)),
#         "mean_within_50ms_pct":   float(np.mean(w50)),
#     }
#     logger.info(
#         "[%s] Dataset summary: %d shots, %d traces, mean MAE=%.1f ms, within50ms=%.1f%%",
#         asset_name, len(per_shot_metrics), n_valid,
#         summary["mean_mae_ms"], summary["mean_within_50ms_pct"],
#     )
#     return summary


# # ---------------------------------------------------------------------------
# # Outlier removal
# # ---------------------------------------------------------------------------

# def remove_outliers(
#     picks: np.ndarray,
#     window_size: int = 21,
#     threshold: float = 2.5,
# ) -> Tuple[np.ndarray, np.ndarray]:
#     """
#     Sliding-median outlier filter.  Outliers are replaced by the local median.

#     Returns (smoothed_picks, outlier_bool_mask).
#     """
#     picks       = np.asarray(picks, dtype=float).ravel()
#     smoothed    = picks.copy()
#     outlier_mask = np.zeros(len(picks), dtype=bool)
#     half        = window_size // 2

#     for i in range(len(picks)):
#         lo, hi  = max(0, i - half), min(len(picks), i + half + 1)
#         local   = picks[lo:hi]
#         med     = np.median(local)
#         std     = max(float(np.std(local)), 1e-6)
#         if abs(picks[i] - med) > threshold * std:
#             outlier_mask[i] = True
#             smoothed[i]     = med

#     return smoothed, outlier_mask


# # ---------------------------------------------------------------------------
# # SNR
# # ---------------------------------------------------------------------------

# def estimate_snr(
#     trace: np.ndarray,
#     pick_idx: Optional[int] = None,
#     pre_window: int = 20,
#     post_window: int = 10,
# ) -> float:
#     """
#     Estimate SNR (dB) around a first-break pick.

#     noise  = mean energy of ``pre_window`` samples before the pick
#     signal = mean energy of ``post_window`` samples after the pick
#     """
#     trace = np.asarray(trace, dtype=float).ravel()
#     n     = len(trace)

#     if pick_idx is None:
#         energy   = np.convolve(trace ** 2, np.ones(10) / 10, mode="same")
#         pick_idx = int(np.argmax(energy))

#     sig   = trace[max(0, pick_idx): min(n, pick_idx + post_window)] ** 2
#     noise = trace[max(0, pick_idx - pre_window): max(0, pick_idx)]  ** 2

#     sig_p   = float(np.mean(sig))   if sig.size   > 0 else 1e-8
#     noise_p = float(np.mean(noise)) if noise.size > 0 else 1e-8
#     return 10.0 * np.log10(sig_p / (noise_p + 1e-8) + 1e-8)


# # ---------------------------------------------------------------------------
# # Standalone bandpass (for utils-level usage)
# # ---------------------------------------------------------------------------

# def bandpass_filter(
#     trace: np.ndarray,
#     samp_rate_ms: float,
#     low_hz: float = 5.0,
#     high_hz: float = 50.0,
# ) -> np.ndarray:
#     """Zero-phase 4th-order Butterworth bandpass."""
#     trace = np.asarray(trace, dtype=float).ravel()
#     nyq   = 0.5 / (samp_rate_ms / 1000.0)
#     low   = np.clip(low_hz  / nyq, 1e-4, 0.999)
#     high  = np.clip(high_hz / nyq, 1e-4, 0.999)
#     if low >= high:
#         return trace
#     b, a = butter(4, [low, high], btype="band")
#     return filtfilt(b, a, trace)


# # ---------------------------------------------------------------------------
# # I/O
# # ---------------------------------------------------------------------------

# def save_metrics(metrics: Dict, file_path: str) -> None:
#     """Write metrics to a pretty-printed JSON file (NumPy arrays excluded)."""
#     Path(file_path).parent.mkdir(parents=True, exist_ok=True)
#     out = {k: v for k, v in metrics.items() if not isinstance(v, np.ndarray)}
#     with open(file_path, "w", encoding="utf-8") as fh:
#         json.dump(out, fh, indent=2)
#     logger.info("Metrics saved: %s", file_path)


# def save_cross_dataset_summary(
#     summaries: List[Dict],
#     file_path: str,
# ) -> None:
#     """Save a list of per-asset summary dicts to JSON."""
#     Path(file_path).parent.mkdir(parents=True, exist_ok=True)
#     with open(file_path, "w", encoding="utf-8") as fh:
#         json.dump(summaries, fh, indent=2)
#     logger.info("Cross-dataset summary saved: %s", file_path)



"""
utils.py – Metrics, outlier removal, SNR, bandpass, and cross-dataset helpers.

Fix vs previous version:
  • calculate_metrics returns scalar metrics and array metrics in separate
    structures so save_metrics never silently drops data.
  • Arrays (errors, abs_errors) are returned under a dedicated sub-key
    "arrays" rather than mixed into the flat scalar dict.
  • create_time_axis() added (was referenced by predict_new_data but missing).
  • summarise_dataset_metrics / save_cross_dataset_summary unchanged.
"""
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.signal import butter, filtfilt

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def calculate_metrics(
    true_labels: np.ndarray,
    predictions: np.ndarray,
) -> Dict:
    """
    Compute standard first-break accuracy metrics on labelled traces only.
    Labels ≤ 0 are treated as unlabelled and excluded.

    Returns
    -------
    dict with scalar keys:
        mae, median_absolute_error, std_error, mean_error,
        within_25ms, within_50ms, within_100ms, n_valid
    and one sub-dict:
        "arrays": {"errors": np.ndarray, "abs_errors": np.ndarray}

    The "arrays" sub-dict is excluded by save_metrics automatically.
    All other values are JSON-serialisable floats / ints.
    """
    valid = true_labels > 0
    tv, pv = true_labels[valid], predictions[valid]

    if len(tv) == 0:
        logger.warning("No valid labels; metrics set to zero.")
        empty = np.array([], dtype=float)
        return {
            "mae": 0.0, "median_absolute_error": 0.0,
            "std_error": 0.0, "mean_error": 0.0,
            "within_25ms": 0.0, "within_50ms": 0.0, "within_100ms": 0.0,
            "n_valid": 0,
            "arrays": {"errors": empty, "abs_errors": empty},
        }

    errors     = pv - tv
    abs_errors = np.abs(errors)
    n          = len(tv)

    return {
        "mae":                   float(np.mean(abs_errors)),
        "median_absolute_error": float(np.median(abs_errors)),
        "std_error":             float(np.std(errors)),
        "mean_error":            float(np.mean(errors)),
        "within_25ms":           float(np.sum(abs_errors <= 25)  / n * 100),
        "within_50ms":           float(np.sum(abs_errors <= 50)  / n * 100),
        "within_100ms":          float(np.sum(abs_errors <= 100) / n * 100),
        "n_valid":               int(n),
        # Arrays kept separate so callers can pass metrics directly to
        # save_metrics without worrying about filtering numpy arrays.
        "arrays": {
            "errors":     errors,
            "abs_errors": abs_errors,
        },
    }


def summarise_dataset_metrics(
    per_shot_metrics: List[Dict],
    asset_name: str = "",
) -> Dict:
    """
    Aggregate per-shot metrics into a dataset-level summary.
    Called when iterating over all shots for a full-dataset evaluation.
    """
    if not per_shot_metrics:
        return {}

    maes    = [m["mae"]                   for m in per_shot_metrics if m["n_valid"] > 0]
    medians = [m["median_absolute_error"] for m in per_shot_metrics if m["n_valid"] > 0]
    w50     = [m["within_50ms"]           for m in per_shot_metrics if m["n_valid"] > 0]
    n_valid = sum(m["n_valid"]            for m in per_shot_metrics)

    summary = {
        "asset":                asset_name,
        "n_shots_evaluated":    len(per_shot_metrics),
        "total_valid_traces":   n_valid,
        "mean_mae_ms":          float(np.mean(maes)),
        "median_mae_ms":        float(np.median(maes)),
        "mean_median_ae_ms":    float(np.mean(medians)),
        "mean_within_50ms_pct": float(np.mean(w50)),
    }
    logger.info(
        "[%s] Dataset summary: %d shots, %d traces, "
        "mean MAE=%.1f ms, within50ms=%.1f%%",
        asset_name, len(per_shot_metrics), n_valid,
        summary["mean_mae_ms"], summary["mean_within_50ms_pct"],
    )
    return summary


# ---------------------------------------------------------------------------
# Outlier removal
# ---------------------------------------------------------------------------

def remove_outliers(
    picks: np.ndarray,
    window_size: int = 21,
    threshold: float = 2.5,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Sliding-median outlier filter.  Outliers replaced by local median.

    Returns (smoothed_picks, outlier_bool_mask).
    """
    picks        = np.asarray(picks, dtype=float).ravel()
    smoothed     = picks.copy()
    outlier_mask = np.zeros(len(picks), dtype=bool)
    half         = window_size // 2

    for i in range(len(picks)):
        lo, hi = max(0, i - half), min(len(picks), i + half + 1)
        local  = picks[lo:hi]
        med    = float(np.median(local))
        std    = max(float(np.std(local)), 1e-6)
        if abs(picks[i] - med) > threshold * std:
            outlier_mask[i] = True
            smoothed[i]     = med

    return smoothed, outlier_mask


# ---------------------------------------------------------------------------
# SNR
# ---------------------------------------------------------------------------

def estimate_snr(
    trace: np.ndarray,
    pick_idx: Optional[int] = None,
    pre_window: int = 20,
    post_window: int = 10,
) -> float:
    """
    Estimate SNR (dB) around a first-break pick.

    noise  = mean energy of ``pre_window`` samples before the pick
    signal = mean energy of ``post_window`` samples after the pick
    """
    trace = np.asarray(trace, dtype=float).ravel()
    n     = len(trace)

    if pick_idx is None:
        energy   = np.convolve(trace ** 2, np.ones(10) / 10, mode="same")
        pick_idx = int(np.argmax(energy))

    sig   = trace[max(0, pick_idx): min(n, pick_idx + post_window)] ** 2
    noise = trace[max(0, pick_idx - pre_window): max(0, pick_idx)] ** 2

    sig_p   = float(np.mean(sig))   if sig.size   > 0 else 1e-8
    noise_p = float(np.mean(noise)) if noise.size > 0 else 1e-8
    return 10.0 * np.log10(sig_p / (noise_p + 1e-8) + 1e-8)


# ---------------------------------------------------------------------------
# Bandpass filter (standalone, for use outside the picker)
# ---------------------------------------------------------------------------

def bandpass_filter(
    trace: np.ndarray,
    samp_rate_ms: float,
    low_hz: float = 5.0,
    high_hz: float = 50.0,
) -> np.ndarray:
    """Zero-phase 4th-order Butterworth bandpass."""
    trace = np.asarray(trace, dtype=float).ravel()
    nyq   = 0.5 / (samp_rate_ms / 1000.0)
    low   = np.clip(low_hz  / nyq, 1e-4, 0.999)
    high  = np.clip(high_hz / nyq, 1e-4, 0.999)
    if low >= high:
        return trace
    b, a = butter(4, [low, high], btype="band")
    return filtfilt(b, a, trace)


# ---------------------------------------------------------------------------
# Time axis helper (was missing; referenced by predict_new_data)
# ---------------------------------------------------------------------------

def create_time_axis(n_samples: int, samp_rate_ms: float) -> np.ndarray:
    """Return a 1-D time axis in milliseconds of length ``n_samples``."""
    return np.arange(n_samples, dtype=float) * samp_rate_ms


# ---------------------------------------------------------------------------
# I/O
# ---------------------------------------------------------------------------

def save_metrics(metrics: Dict, file_path: str) -> None:
    """
    Write metrics to a pretty-printed JSON file.

    Automatically skips the "arrays" sub-dict and any other numpy arrays
    so the output is always valid JSON.  Previously arrays (errors,
    abs_errors) were mixed directly into the metrics dict and silently
    dropped here without any indication — now they live under "arrays"
    and this function explicitly ignores that key.
    """
    Path(file_path).parent.mkdir(parents=True, exist_ok=True)
    out = {
        k: v for k, v in metrics.items()
        if k != "arrays" and not isinstance(v, np.ndarray)
    }
    with open(file_path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    logger.info("Metrics saved: %s", file_path)


def save_cross_dataset_summary(
    summaries: List[Dict],
    file_path: str,
) -> None:
    """Save a list of per-asset summary dicts to JSON."""
    Path(file_path).parent.mkdir(parents=True, exist_ok=True)
    # Strip any numpy arrays that may have crept in
    clean = [
        {k: v for k, v in s.items()
         if k != "arrays" and not isinstance(v, np.ndarray)}
        for s in summaries
    ]
    with open(file_path, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, indent=2)
    logger.info("Cross-dataset summary saved: %s", file_path)