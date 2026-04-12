# """
# main.py – First Break Picking Pipeline (multi-dataset)

# Processes all four seismic assets:
#   Brunswick, Halfmile, Lalor, Sudbury

# For each asset the pipeline:
#   1. Loads HDF5 with coordinate scaling applied
#   2. Selects the best labelled shot
#   3. Auto-tunes picker parameters from that shot's offset distribution
#   4. Picks first breaks (adaptive STA/LTA + AIC + Gradient)
#   5. Removes outliers
#   6. Evaluates against manual labels
#   7. Generates per-asset QC figures
#   8. Aggregates results into a cross-dataset comparison figure

# Directory layout expected:
#   data/raw/<asset>.hdf5      (one file per asset)
#   src/data_loader.py
#   src/picker.py
#   src/utils.py
#   src/visualize.py

# Run:
#   python main.py
#   python main.py --assets halfmile sudbury    # subset
#   python main.py --no-cache                  # force re-load from HDF5
#   python main.py --full-eval                 # evaluate ALL shots (slow)
# """
# import argparse
# import logging
# import sys
# from pathlib import Path
# from typing import Dict, List, Optional

# import numpy as np

# from src.data_loader import (
#     load_seismic_data,
#     find_best_shot,
#     compute_offsets,
#     iterate_shots,
# )
# from src.picker import FirstBreakPicker, PickerConfig
# from src.utils import (
#     calculate_metrics,
#     remove_outliers,
#     save_metrics,
#     estimate_snr,
#     summarise_dataset_metrics,
#     save_cross_dataset_summary,
# )
# from src.visualize import (
#     plot_seismic_section,
#     plot_results,
#     plot_trace_examples,
#     plot_error_vs_offset,
#     plot_travel_time_curve,
#     plot_residual_analysis,
#     plot_snr_distribution,
#     plot_pick_confidence,
#     plot_offset_velocity_fit,
#     plot_filter_comparison,
#     plot_cross_dataset_summary,
# )

# logger = logging.getLogger(__name__)

# # ---------------------------------------------------------------------------
# # Asset registry
# # Filenames as downloaded; adjust if yours differ.
# # ---------------------------------------------------------------------------

# ASSETS = {
#     "brunswick": "Brunswick_orig_1500ms_V2.hdf5",
#     "halfmile":  "Halfmile3D_add_geom_sorted.hdf5",
#     "lalor":     "Lalor_raw_z_1500ms_norp_geom_v3.hdf5",
#     "sudbury":   "preprocessed_Sudbury3D.hdf5",  # .hdf extension also accepted
# }

# # ---------------------------------------------------------------------------
# # Global picker defaults (overridden per-asset by auto-tuning)
# # ---------------------------------------------------------------------------

# BANDPASS_HZ    = (5, 50)
# GAUSSIAN_SIGMA = 1.0
# OUTLIER_WINDOW = 21
# OUTLIER_THRESH = 2.5


# # ---------------------------------------------------------------------------
# # Logging
# # ---------------------------------------------------------------------------

# def setup_logging(log_dir: Path) -> None:
#     log_dir.mkdir(parents=True, exist_ok=True)
#     fmt = "%(asctime)s | %(levelname)-8s | %(name)-22s | %(message)s"
#     logging.basicConfig(
#         level=logging.INFO, format=fmt,
#         handlers=[
#             logging.StreamHandler(sys.stdout),
#             logging.FileHandler(log_dir / "app.log", mode="w", encoding="utf-8"),
#         ],
#     )
#     logging.captureWarnings(True)


# # ---------------------------------------------------------------------------
# # Directory helpers
# # ---------------------------------------------------------------------------

# def _asset_dirs(out_base: Path, asset_name: str) -> Dict[str, Path]:
#     base = out_base / asset_name
#     dirs = {
#         "seismic": base / "figures" / "seismic_sections",
#         "error":   base / "figures" / "error_analysis",
#         "traces":  base / "figures" / "trace_examples",
#         "qc":      base / "figures" / "qc_diagnostics",
#         "results": base / "results",
#     }
#     for p in dirs.values():
#         p.mkdir(parents=True, exist_ok=True)
#     return dirs


# # ---------------------------------------------------------------------------
# # Per-asset pipeline
# # ---------------------------------------------------------------------------

# def process_asset(
#     asset_name: str,
#     hdf5_path: Path,
#     out_base: Path,
#     cache_dir: Path,
#     use_cache: bool = True,
#     full_eval: bool = False,
# ) -> Optional[Dict]:
#     """
#     Run the full picking pipeline for one seismic asset.

#     Returns a summary dict suitable for cross-dataset comparison,
#     or None if the asset file is missing.
#     """
#     if not hdf5_path.exists():
#         # Try .hdf extension (Sudbury sometimes shipped as .hdf)
#         alt = hdf5_path.with_suffix(".hdf")
#         if alt.exists():
#             hdf5_path = alt
#         else:
#             logger.warning("[%s] File not found: %s – skipping.", asset_name, hdf5_path)
#             return None

#     logger.info("")
#     logger.info("=" * 70)
#     logger.info("  ASSET: %s", asset_name.upper())
#     logger.info("=" * 70)

#     dirs = _asset_dirs(out_base, asset_name)

#     # ── 1. Load ────────────────────────────────────────────────────────────
#     logger.info("[%s] 1. Loading data…", asset_name)
#     data = load_seismic_data(
#         str(hdf5_path),
#         use_cache=use_cache,
#         cache_dir=str(cache_dir / asset_name),
#     )
#     logger.info("[%s]    %d traces  |  %d samples  |  Δt=%.1f ms",
#                 asset_name,
#                 data["traces"].shape[0], data["traces"].shape[1],
#                 data["samp_rate_ms"])

#     valid_total = int(np.sum(data["first_breaks"] > 0))
#     logger.info("[%s]    Labelled traces: %d / %d  (%.1f%%)",
#                 asset_name, valid_total, data["traces"].shape[0],
#                 100 * valid_total / data["traces"].shape[0])

#     # ── 2. Select reference shot & auto-tune ───────────────────────────────
#     logger.info("[%s] 2. Selecting reference shot…", asset_name)
#     shot_id, shot_data = find_best_shot(data)
#     offsets = compute_offsets(shot_data)

#     logger.info("[%s]    Auto-tuning picker from shot %d…", asset_name, shot_id)
#     picker = FirstBreakPicker.from_reference_shot(
#         shot_data, offsets,
#         samp_rate_ms=data["samp_rate_ms"],
#         bandpass=BANDPASS_HZ,
#         gaussian_sigma=GAUSSIAN_SIGMA,
#     )

#     # ── 3. Pick reference shot ─────────────────────────────────────────────
#     cache_file  = dirs["results"] / f"picks_shot_{shot_id}.npz"
#     n_traces    = shot_data["n_traces"]
#     cache_valid = False

#     if use_cache and cache_file.exists():
#         cached = np.load(cache_file, allow_pickle=False)
#         if cached["predictions"].shape[0] == n_traces:
#             logger.info("[%s] 3. Loading cached picks…", asset_name)
#             picks        = cached["predictions"]
#             picks_smooth = cached["smoothed_predictions"]
#             outliers     = cached["outliers"]
#             offsets      = cached["offsets"] if "offsets" in cached else offsets
#             cache_valid  = True
#         else:
#             logger.warning("[%s]    Cache length mismatch – re-picking.", asset_name)

#     if not cache_valid:
#         logger.info("[%s] 3. Picking first breaks…", asset_name)
#         picks = picker.pick_batch(
#             shot_data["traces"], offsets=offsets, apply_filters=True
#         )
#         picks_smooth, outliers = remove_outliers(
#             picks, window_size=OUTLIER_WINDOW, threshold=OUTLIER_THRESH
#         )
#         logger.info("[%s]    Outliers corrected: %d", asset_name, int(np.sum(outliers)))
#         np.savez_compressed(
#             cache_file,
#             predictions=picks,
#             smoothed_predictions=picks_smooth,
#             outliers=outliers,
#             offsets=offsets,
#         )

#     # ── 4. Evaluate reference shot ─────────────────────────────────────────
#     logger.info("[%s] 4. Evaluating reference shot…", asset_name)
#     fb      = shot_data["first_breaks"]
#     metrics = calculate_metrics(fb, picks_smooth)
#     logger.info("[%s]    MAE=%.1f ms  |  Median=%.1f ms  |  Within50ms=%.1f%%",
#                 asset_name, metrics["mae"],
#                 metrics["median_absolute_error"], metrics["within_50ms"])
#     save_metrics(metrics, str(dirs["results"] / "metrics_reference_shot.json"))

#     # ── 5. Visualise reference shot ────────────────────────────────────────
#     logger.info("[%s] 5. Generating QC figures…", asset_name)
#     tr   = shot_data["traces"]
#     t_ax = np.arange(tr.shape[1]) * data["samp_rate_ms"]

#     plot_seismic_section(
#         tr[:300], t_ax, fb[:300], picks_smooth[:300],
#         title=f"{asset_name.title()} – Shot {shot_id}",
#         save_path=str(dirs["seismic"] / "seismic_section.png"),
#         gaussian_sigma=0.8, show_filtered=True,
#     )
#     plot_trace_examples(
#         tr, fb, picks_smooth, t_ax,
#         indices=[0, 50, 100, 200, 300, 400] if n_traces > 400 else None,
#         save_path=str(dirs["traces"] / "example_traces.png"),
#         gaussian_sigma=GAUSSIAN_SIGMA, show_comparison=True,
#     )
#     plot_results(fb, picks_smooth, metrics,
#                  title_prefix=asset_name.title(),
#                  save_path=str(dirs["error"] / "results_summary.png"))
#     plot_error_vs_offset(fb, picks_smooth, offsets,
#                          save_path=str(dirs["qc"] / "error_vs_offset.png"))
#     plot_travel_time_curve(fb, picks_smooth, offsets,
#                            save_path=str(dirs["qc"] / "travel_time_curve.png"))
#     plot_residual_analysis(fb, picks_smooth, offsets, metrics,
#                            save_path=str(dirs["qc"] / "residual_analysis.png"))
#     plot_snr_distribution(tr, picks_smooth, data["samp_rate_ms"],
#                           save_path=str(dirs["qc"] / "snr_distribution.png"))
#     plot_pick_confidence(fb, picks_smooth, offsets,
#                          save_path=str(dirs["qc"] / "pick_confidence.png"))
#     plot_offset_velocity_fit(fb, picks_smooth, offsets,
#                              save_path=str(dirs["qc"] / "velocity_fit.png"))

#     first_valid = int(np.argmax(fb > 0))
#     plot_filter_comparison(
#         tr[first_valid], t_ax, data["samp_rate_ms"],
#         true_pick_ms=float(fb[first_valid]),
#         pred_pick_ms=float(picks_smooth[first_valid]),
#         bandpass=BANDPASS_HZ, gaussian_sigma=GAUSSIAN_SIGMA,
#         save_path=str(dirs["qc"] / "filter_comparison.png"),
#     )

#     # ── 6. Optional full-dataset evaluation ───────────────────────────────
#     dataset_summary = None
#     if full_eval:
#         logger.info("[%s] 6. Full-dataset evaluation (all shots)…", asset_name)
#         per_shot = []
#         for sid, sd in iterate_shots(data, min_valid=10):
#             off = compute_offsets(sd)
#             p   = picker.pick_batch(sd["traces"], offsets=off, apply_filters=True)
#             ps, _ = remove_outliers(p, window_size=OUTLIER_WINDOW,
#                                     threshold=OUTLIER_THRESH)
#             m = calculate_metrics(sd["first_breaks"], ps)
#             if m["n_valid"] > 0:
#                 per_shot.append(m)

#         dataset_summary = summarise_dataset_metrics(per_shot, asset_name)
#         save_metrics(
#             {k: v for k, v in dataset_summary.items() if isinstance(v, (int, float, str))},
#             str(dirs["results"] / "metrics_full_dataset.json"),
#         )
#     else:
#         # Use reference-shot metrics as proxy for the summary
#         dataset_summary = {
#             "asset":                  asset_name,
#             "n_shots_evaluated":      1,
#             "total_valid_traces":     int(metrics["n_valid"]),
#             "mean_mae_ms":            float(metrics["mae"]),
#             "mean_median_ae_ms":      float(metrics["median_absolute_error"]),
#             "mean_within_50ms_pct":   float(metrics["within_50ms"]),
#         }

#     return dataset_summary


# # ---------------------------------------------------------------------------
# # Entry point
# # ---------------------------------------------------------------------------

# def parse_args() -> argparse.Namespace:
#     p = argparse.ArgumentParser(description="First Break Picking – Multi-Dataset")
#     p.add_argument(
#         "--assets", nargs="+",
#         choices=list(ASSETS.keys()),
#         default=list(ASSETS.keys()),
#         help="Assets to process (default: all four)",
#     )
#     p.add_argument(
#         "--data-dir", type=Path, default=Path("data/raw"),
#         help="Directory containing the HDF5 files",
#     )
#     p.add_argument(
#         "--out-dir", type=Path, default=Path("outputs"),
#         help="Root output directory",
#     )
#     p.add_argument(
#         "--no-cache", action="store_true",
#         help="Force reload from HDF5 (ignore NPZ caches)",
#     )
#     p.add_argument(
#         "--full-eval", action="store_true",
#         help="Evaluate ALL shots per asset (slow; better statistics)",
#     )
#     return p.parse_args()


# def main() -> None:
#     args      = parse_args()
#     base_dir  = Path(__file__).resolve().parent
#     out_dir   = base_dir / args.out_dir
#     cache_dir = base_dir / "data" / "processed"

#     setup_logging(out_dir / "logs")

#     logger.info("=" * 70)
#     logger.info("FIRST BREAK PICKING – Multi-Dataset Pipeline")
#     logger.info("Assets: %s", ", ".join(args.assets))
#     logger.info("=" * 70)

#     summaries: List[Dict] = []

#     for asset_name in args.assets:
#         hdf5_path = base_dir / args.data_dir / ASSETS[asset_name]
#         summary   = process_asset(
#             asset_name    = asset_name,
#             hdf5_path     = hdf5_path,
#             out_base      = out_dir,
#             cache_dir     = cache_dir,
#             use_cache     = not args.no_cache,
#             full_eval     = args.full_eval,
#         )
#         if summary is not None:
#             summaries.append(summary)

#     # ── Cross-dataset comparison ───────────────────────────────────────────
#     if len(summaries) > 1:
#         logger.info("")
#         logger.info("Generating cross-dataset comparison figure…")
#         plot_cross_dataset_summary(
#             summaries,
#             save_path=str(out_dir / "cross_dataset_comparison.png"),
#         )
#         save_cross_dataset_summary(
#             summaries,
#             str(out_dir / "cross_dataset_summary.json"),
#         )

#     logger.info("")
#     logger.info("=" * 70)
#     logger.info("ALL DONE.  Results in: %s", out_dir)
#     logger.info("=" * 70)


# if __name__ == "__main__":
#     try:
#         main()
#     except Exception:
#         logger.exception("Pipeline failed.")
#         raise


"""
main.py – First Break Picking Pipeline (multi-dataset)

Processes all four seismic assets (hopefully):
  Brunswick, Halfmile, Lalor, Sudbury

For each asset the pipeline:
  1. Loads HDF5 with coordinate scaling and sanity checks applied
  2. Collects several well-labelled shots for robust multi-shot tuning
  3. Auto-tunes picker parameters from averaged offset distributions
  4. Selects the single best reference shot for QC visualisation
  5. Picks first breaks (adaptive STA/LTA + AIC + Gradient)
  6. Removes outliers
  7. Evaluates against manual labels
  8. Generates per-asset QC figures
  9. Aggregates results into a cross-dataset comparison figure

Directory layout expected:
  data/raw/<asset>.hdf5      (one file per asset)
  src/data_loader.py
  src/picker.py
  src/utils.py
  src/visualize.py

Run:
  python main.py
  python main.py --assets halfmile sudbury    # subset
  python main.py --no-cache                  # force re-load from HDF5
  python main.py --full-eval                 # evaluate ALL shots (slow)
"""
import argparse
import logging
import sys
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from src.data_loader import (
    load_seismic_data,
    find_best_shot,
    collect_tuning_shots,
    compute_offsets,
    iterate_shots,
)
from src.picker import FirstBreakPicker, PickerConfig
from src.utils import (
    calculate_metrics,
    remove_outliers,
    save_metrics,
    estimate_snr,
    summarise_dataset_metrics,
    save_cross_dataset_summary,
)
from src.visualize import (
    plot_seismic_section,
    plot_results,
    plot_trace_examples,
    plot_error_vs_offset,
    plot_travel_time_curve,
    plot_residual_analysis,
    plot_snr_distribution,
    plot_pick_confidence,
    plot_offset_velocity_fit,
    plot_filter_comparison,
    plot_cross_dataset_summary,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Asset registry
# ---------------------------------------------------------------------------

ASSETS = {
    "brunswick": "Brunswick_orig_1500ms_V2.hdf5",
    "halfmile":  "Halfmile3D_add_geom_sorted.hdf5",
    "lalor":     "Lalor_raw_z_1500ms_norp_geom_v3.hdf5",
    "sudbury":   "preprocessed_Sudbury3D.hdf5",  # .hdf extension also accepted
}

# ---------------------------------------------------------------------------
# Global picker defaults (fine-tuned per-asset by multi-shot auto-tuning)
# ---------------------------------------------------------------------------

BANDPASS_HZ    = (5, 50)
GAUSSIAN_SIGMA = 1.0
OUTLIER_WINDOW = 21
OUTLIER_THRESH = 2.5
N_TUNING_SHOTS = 7   # shots used for multi-shot regime auto-tuning


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s | %(levelname)-8s | %(name)-22s | %(message)s"
    logging.basicConfig(
        level=logging.INFO, format=fmt,
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_dir / "app.log", mode="w", encoding="utf-8"),
        ],
    )
    logging.captureWarnings(True)


# ---------------------------------------------------------------------------
# Directory helpers
# ---------------------------------------------------------------------------

def _asset_dirs(out_base: Path, asset_name: str) -> Dict[str, Path]:
    base = out_base / asset_name
    dirs = {
        "seismic": base / "figures" / "seismic_sections",
        "error":   base / "figures" / "error_analysis",
        "traces":  base / "figures" / "trace_examples",
        "qc":      base / "figures" / "qc_diagnostics",
        "results": base / "results",
    }
    for p in dirs.values():
        p.mkdir(parents=True, exist_ok=True)
    return dirs


# ---------------------------------------------------------------------------
# Per-asset pipeline
# ---------------------------------------------------------------------------

def process_asset(
    asset_name: str,
    hdf5_path: Path,
    out_base: Path,
    cache_dir: Path,
    use_cache: bool = True,
    full_eval: bool = False,
) -> Optional[Dict]:
    """
    Run the full picking pipeline for one seismic asset.

    Returns a summary dict suitable for cross-dataset comparison,
    or None if the asset file is missing.
    """

    logger.info("")
    logger.info("=" * 70)
    logger.info("  ASSET: %s", asset_name.upper())
    logger.info("=" * 70)

    dirs = _asset_dirs(out_base, asset_name)

    # ── 1. Load ────────────────────────────────────────────────────────────────────
    # load_seismic_data is cache-first: it will succeed from the NPZ cache
    # even when the HDF5 source file no longer exists.  We only skip the
    # asset if neither cache nor HDF5 is available.
    logger.info("[%s] 1. Loading data…", asset_name)
    try:
        data = load_seismic_data(
            str(hdf5_path),
            use_cache=use_cache,
            cache_dir=str(cache_dir / asset_name),
        )
    except FileNotFoundError as exc:
        logger.warning("%s – skipping.", exc)
        return None
    logger.info("[%s]    %d traces  |  %d samples  |  Δt=%.1f ms",
                asset_name,
                data["traces"].shape[0], data["traces"].shape[1],
                data["samp_rate_ms"])

    valid_total = int(np.sum(data["first_breaks"] > 0))
    logger.info("[%s]    Labelled traces: %d / %d  (%.1f%%)",
                asset_name, valid_total, data["traces"].shape[0],
                100 * valid_total / data["traces"].shape[0])

    # ── 2. Multi-shot auto-tuning ──────────────────────────────────────────
    logger.info("[%s] 2. Collecting tuning shots for multi-shot auto-tuning…",
                asset_name)
    tuning_shots = collect_tuning_shots(
        data, n_shots=N_TUNING_SHOTS, min_valid=15
    )
    logger.info("[%s]    Using %d shots for tuning.", asset_name, len(tuning_shots))

    picker = FirstBreakPicker.from_reference_shots(
        tuning_shots,
        samp_rate_ms=data["samp_rate_ms"],
        bandpass=BANDPASS_HZ,
        gaussian_sigma=GAUSSIAN_SIGMA,
    )

    # ── 3. Select best reference shot for QC visualisation ─────────────────
    logger.info("[%s] 3. Selecting reference shot for QC…", asset_name)
    shot_id, shot_data = find_best_shot(data)
    offsets = compute_offsets(shot_data)
    n_traces = shot_data["n_traces"]

    # ── 4. Pick reference shot ─────────────────────────────────────────────
    cache_file  = dirs["results"] / f"picks_shot_{shot_id}.npz"
    cache_valid = False

    if use_cache and cache_file.exists():
        cached = np.load(cache_file, allow_pickle=False)
        if cached["predictions"].shape[0] == n_traces:
            logger.info("[%s] 4. Loading cached picks…", asset_name)
            picks        = cached["predictions"]
            picks_smooth = cached["smoothed_predictions"]
            outliers     = cached["outliers"]
            offsets      = cached["offsets"] if "offsets" in cached else offsets
            cache_valid  = True
        else:
            logger.warning("[%s]    Cache length mismatch – re-picking.", asset_name)

    if not cache_valid:
        logger.info("[%s] 4. Picking first breaks…", asset_name)
        picks = picker.pick_batch(
            shot_data["traces"], offsets=offsets, apply_filters=True
        )
        picks_smooth, outliers = remove_outliers(
            picks, window_size=OUTLIER_WINDOW, threshold=OUTLIER_THRESH
        )
        logger.info("[%s]    Outliers corrected: %d", asset_name,
                    int(np.sum(outliers)))
        np.savez_compressed(
            cache_file,
            predictions=picks,
            smoothed_predictions=picks_smooth,
            outliers=outliers,
            offsets=offsets,
        )

    # ── 5. Evaluate reference shot ─────────────────────────────────────────
    logger.info("[%s] 5. Evaluating reference shot…", asset_name)
    fb      = shot_data["first_breaks"]
    metrics = calculate_metrics(fb, picks_smooth)
    logger.info(
        "[%s]    MAE=%.1f ms  |  Median=%.1f ms  |  Within50ms=%.1f%%",
        asset_name, metrics["mae"],
        metrics["median_absolute_error"], metrics["within_50ms"],
    )
    save_metrics(metrics, str(dirs["results"] / "metrics_reference_shot.json"))

    # ── 6. Visualise reference shot ────────────────────────────────────────
    logger.info("[%s] 6. Generating QC figures…", asset_name)
    tr   = shot_data["traces"]
    t_ax = np.arange(tr.shape[1]) * data["samp_rate_ms"]

    plot_seismic_section(
        tr[:300], t_ax, fb[:300], picks_smooth[:300],
        title=f"{asset_name.title()} – Shot {shot_id}",
        save_path=str(dirs["seismic"] / "seismic_section.png"),
        gaussian_sigma=0.8, show_filtered=True,
    )
    plot_trace_examples(
        tr, fb, picks_smooth, t_ax,
        indices=[0, 50, 100, 200, 300, 400] if n_traces > 400 else None,
        save_path=str(dirs["traces"] / "example_traces.png"),
        gaussian_sigma=GAUSSIAN_SIGMA, show_comparison=True,
    )
    plot_results(
        fb, picks_smooth, metrics,
        title_prefix=asset_name.title(),
        save_path=str(dirs["error"] / "results_summary.png"),
    )
    plot_error_vs_offset(
        fb, picks_smooth, offsets,
        save_path=str(dirs["qc"] / "error_vs_offset.png"),
    )
    plot_travel_time_curve(
        fb, picks_smooth, offsets,
        save_path=str(dirs["qc"] / "travel_time_curve.png"),
    )
    plot_residual_analysis(
        fb, picks_smooth, offsets, metrics,
        save_path=str(dirs["qc"] / "residual_analysis.png"),
    )
    plot_snr_distribution(
        tr, picks_smooth, data["samp_rate_ms"],
        save_path=str(dirs["qc"] / "snr_distribution.png"),
    )
    plot_pick_confidence(
        fb, picks_smooth, offsets,
        save_path=str(dirs["qc"] / "pick_confidence.png"),
    )
    plot_offset_velocity_fit(
        fb, picks_smooth, offsets,
        save_path=str(dirs["qc"] / "velocity_fit.png"),
    )

    first_valid = int(np.argmax(fb > 0))
    plot_filter_comparison(
        tr[first_valid], t_ax, data["samp_rate_ms"],
        true_pick_ms=float(fb[first_valid]),
        pred_pick_ms=float(picks_smooth[first_valid]),
        bandpass=BANDPASS_HZ, gaussian_sigma=GAUSSIAN_SIGMA,
        save_path=str(dirs["qc"] / "filter_comparison.png"),
    )

    # ── 7. Optional full-dataset evaluation ────────────────────────────────
    dataset_summary: Dict
    if full_eval:
        logger.info("[%s] 7. Full-dataset evaluation (all shots)…", asset_name)
        per_shot = []
        for sid, sd in iterate_shots(data, min_valid=10):
            off = compute_offsets(sd)
            p   = picker.pick_batch(sd["traces"], offsets=off, apply_filters=True)
            ps, _ = remove_outliers(p, window_size=OUTLIER_WINDOW,
                                    threshold=OUTLIER_THRESH)
            m = calculate_metrics(sd["first_breaks"], ps)
            if m["n_valid"] > 0:
                per_shot.append(m)

        dataset_summary = summarise_dataset_metrics(per_shot, asset_name)
        save_metrics(
            {k: v for k, v in dataset_summary.items()
             if isinstance(v, (int, float, str))},
            str(dirs["results"] / "metrics_full_dataset.json"),
        )
    else:
        dataset_summary = {
            "asset":                asset_name,
            "n_shots_evaluated":    1,
            "total_valid_traces":   int(metrics["n_valid"]),
            "mean_mae_ms":          float(metrics["mae"]),
            "mean_median_ae_ms":    float(metrics["median_absolute_error"]),
            "mean_within_50ms_pct": float(metrics["within_50ms"]),
        }

    return dataset_summary


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="First Break Picking – Multi-Dataset Pipeline"
    )
    p.add_argument(
        "--assets", nargs="+",
        choices=list(ASSETS.keys()),
        default=list(ASSETS.keys()),
        help="Assets to process (default: all four)",
    )
    p.add_argument(
        "--data-dir", type=Path, default=Path("data/raw"),
        help="Directory containing the HDF5 files",
    )
    p.add_argument(
        "--out-dir", type=Path, default=Path("outputs"),
        help="Root output directory",
    )
    p.add_argument(
        "--no-cache", action="store_true",
        help="Force reload from HDF5 (ignore NPZ caches)",
    )
    p.add_argument(
        "--full-eval", action="store_true",
        help="Evaluate ALL shots per asset (slow; better statistics)",
    )
    return p.parse_args()


def main() -> None:
    args      = parse_args()
    base_dir  = Path(__file__).resolve().parent
    out_dir   = base_dir / args.out_dir
    cache_dir = base_dir / "data" / "processed"

    setup_logging(out_dir / "logs")

    logger.info("=" * 70)
    logger.info("FIRST BREAK PICKING – Multi-Dataset Pipeline")
    logger.info("Assets : %s", ", ".join(args.assets))
    logger.info("=" * 70)

    summaries: List[Dict] = []

    for asset_name in args.assets:
        hdf5_path = base_dir / args.data_dir / ASSETS[asset_name]
        summary   = process_asset(
            asset_name=asset_name,
            hdf5_path=hdf5_path,
            out_base=out_dir,
            cache_dir=cache_dir,
            use_cache=not args.no_cache,
            full_eval=args.full_eval,
        )
        if summary is not None:
            summaries.append(summary)

    # ── Cross-dataset comparison ───────────────────────────────────────────
    if len(summaries) > 1:
        logger.info("")
        logger.info("Generating cross-dataset comparison figure…")
        plot_cross_dataset_summary(
            summaries,
            save_path=str(out_dir / "cross_dataset_comparison.png"),
        )
        save_cross_dataset_summary(
            summaries,
            str(out_dir / "cross_dataset_summary.json"),
        )

    logger.info("")
    logger.info("=" * 70)
    logger.info("ALL DONE.  Results in: %s", out_dir)
    logger.info("=" * 70)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("Pipeline failed.")
        raise
