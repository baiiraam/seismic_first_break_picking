# First Break Picking Strategy

An adaptive, multi-dataset seismic first-break picking pipeline for 3-D land datasets. The pipeline automatically tunes its picking parameters from the data, supports two (for now) seismic assets, and generates a comprehensive set of QC figures and evaluation metrics.

---

## Table of Contents

- [Overview](#overview)
- [Project Structure](#project-structure)
- [Datasets](#datasets)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [CLI Reference](#cli-reference)
- [Pipeline Walkthrough](#pipeline-walkthrough)
- [Picker Design](#picker-design)
- [Configuration](#configuration)
- [Outputs](#outputs)
- [Notebooks](#notebooks)
- [Known Limitations](#known-limitations)

---

## Overview

First-break picking is the process of identifying the arrival time of the direct (or refracted) wave on each seismic trace. Accurate picks are essential for near-surface velocity model building, static corrections, and full-waveform inversion.

This pipeline implements a **three-regime adaptive picker**:

| Regime | Offset range | Method | Best for |
|---|---|---|---|
| Near | `< near_max_m` | Adaptive STA/LTA | Sharp, high-amplitude onsets |
| Mid | `near_max_m – far_min_m` | AIC (Akaike Information Criterion) | Gradual onsets, moderate SNR |
| Far | `> far_min_m` | Gradient threshold | Attenuated, smooth arrivals |

Regime boundaries are **auto-tuned per dataset** by averaging offset percentiles across several representative shots (`from_reference_shots()`), making the picker robust to large spatial variability in 3-D surveys.

---

## Project Structure

```
.
├── data/
│   ├── raw/                    # Input HDF5 files (not included)
│   └── processed/              # Auto-generated NPZ caches
├── src/
│   ├── __init__.py             # Package exports
│   ├── data_loader.py          # HDF5 loading, coordinate scaling, shot utilities
│   ├── picker.py               # FirstBreakPicker + PickerConfig
│   ├── utils.py                # Metrics, SNR, bandpass, I/O helpers
│   └── visualize.py            # All plotting functions
├── notebooks/
│   ├── 01_data_exploration_improved.ipynb
│   ├── 02_feature_analysis_improved.ipynb
│   └── 03_results_visualization_fixed.ipynb
├── outputs/                    # Generated figures, metrics, logs
├── main.py                     # Entry point
└── README.md
```

---

## Datasets

The pipeline is configured for four HDF5 assets. Place them in `data/raw/` (whichever ones needed, for 1+, cross-dataset summary will be generated automatically):

| Key | Filename |
|---|---|
| `brunswick` | `Brunswick_orig_1500ms_V2.hdf5` |
| `halfmile` | `Halfmile3D_add_geom_sorted.hdf5` |
| `lalor` | `Lalor_raw_z_1500ms_norp_geom_v3.hdf5` |
| `sudbury` | `preprocessed_Sudbury3D.hdf5` (`.hdf` extension also accepted) |

All files follow the SEG-Y–derived HDF5 layout: `/TRACE_DATA/DEFAULT/<dataset>`. Manual first-break labels are stored in the `SPARE1` field (milliseconds; `0` = unlabelled).

---

## Installation

**Python 3.10+ recommended.**

```bash
# Clone the repository
git clone <repo-url>
cd first-break-picking

# Install dependencies
pip install numpy scipy h5py tqdm matplotlib seaborn pandas
```
tqdm is used for progress bars, it will be okay to implement without it (code should be changed accordingly).

---

## Quick Start Examples

```bash
# Process all available assets (uses cache if available)
python main.py

# Process a single asset
python main.py --assets halfmile

# Process two assets and force reload from HDF5
python main.py --assets brunswick sudbury --no-cache

# Full evaluation over all shots (slower, better statistics)
python main.py --full-eval

# Custom data and output directories
python main.py --data-dir /path/to/hdf5 --out-dir /path/to/results
```

---

## CLI Reference

| Flag | Default | Description |
|---|---|---|
| `--assets` | all four | Space-separated list of assets to process |
| `--data-dir` | `data/raw` | Directory containing the HDF5 files |
| `--out-dir` | `outputs` | Root directory for all outputs |
| `--no-cache` | off | Force reload from HDF5, ignoring NPZ caches |
| `--full-eval` | off | Evaluate every shot (not just the reference shot) |

---

## Pipeline Walkthrough

For each asset the pipeline executes the following steps:

1. **Load** — `load_seismic_data()` reads the HDF5, applies `COORD_SCALE` / `HT_SCALE` per the SEG-Y sign convention, validates `SAMP_RATE` (must be 0.1–20 ms), and writes an NPZ cache for fast subsequent runs.

2. **Multi-shot auto-tuning** — `collect_tuning_shots()` selects up to 7 well-labelled shots spread uniformly across the survey. `FirstBreakPicker.from_reference_shots()` averages the 25th- and 75th-percentile offsets across those shots to set the near/far regime boundaries robustly.

3. **Reference shot selection** — `find_best_shot()` uniformly samples up to 200 candidate shots and scores each by `n_unique_labels × coverage_fraction`, choosing the richest labelled shot for QC visualisation.

4. **Picking** — `pick_batch()` dispatches each trace to the appropriate regime picker. Results are cached in `outputs/<asset>/results/picks_shot_<id>.npz`.

5. **Outlier removal** — `remove_outliers()` applies a sliding-median filter (window = 21, threshold = 2.5 σ) and replaces flagged picks with the local median.

6. **Evaluation** — `calculate_metrics()` computes MAE, median absolute error, standard deviation, bias, and the fraction of picks within 25/50/100 ms of the manual label.

7. **QC figures** — ten figure types per asset (see [Outputs](#outputs)).

8. **Optional full-dataset evaluation** — iterates over all shots with ≥ 10 valid labels, picks, and aggregates per-shot metrics into a dataset-level summary.

9. **Cross-dataset comparison** — a summary figure and JSON comparing all processed assets.

---

## Picker Design

### `PickerConfig`

All tunable parameters live in one dataclass:

```python
@dataclass
class PickerConfig:
    samp_rate_ms:     float          = 2.0
    bandpass:         Optional[tuple] = (5, 50)   # Hz
    gaussian_sigma:   float          = 1.0        # samples
    near_max_m:       float          = 500.0      # set by auto-tuning
    far_min_m:        float          = 2000.0     # set by auto-tuning
    sta_ms:           float          = 3.0
    lta_ms:           float          = 20.0
    stalta_threshold: float          = 1.5
    grad_smooth_ms:   float          = 15.0
    grad_percentile:  float          = 85.0
```

### Near-offset: Adaptive STA/LTA

The STA/LTA ratio is computed on the squared trace. The trigger threshold is set to `max(hard_floor, 90th-percentile of ratio in search window)`, ensuring only the top 10% of energy jumps can trigger. This avoids false triggers on pre-arrival noise that occurred when the threshold was at the 60th percentile (it was a mistake in previous version).

### Mid-offset: AIC

A vectorised AIC (Akaike Information Criterion) picker minimises:

```
AIC(k) = k·log(var(x[0:k])) + (N-k)·log(var(x[k:N]))
```

This is effective where the amplitude contrast between noise and signal is moderate and the onset is gradual.

### Far-offset: Gradient threshold

The smoothed absolute gradient of the trace is computed and thresholded at the 85th percentile of the search window. An extra Gaussian smoothing pass (σ × 1.5) is applied to attenuated far-offset traces. The fallback pick is derived from actual trace length (no magic constants).

---

## Configuration

Global defaults in `main.py`:

```python
BANDPASS_HZ    = (5, 50)    # Hz
GAUSSIAN_SIGMA = 1.0        # samples
OUTLIER_WINDOW = 21         # traces
OUTLIER_THRESH = 2.5        # σ
N_TUNING_SHOTS = 7          # shots used for multi-shot auto-tuning
```

To disable the bandpass filter, set `BANDPASS_HZ = None`. To disable Gaussian smoothing, set `GAUSSIAN_SIGMA = 0`.

---

## Outputs

```
outputs/
├── logs/
│   └── app.log
├── cross_dataset_comparison.png
├── cross_dataset_summary.json
└── <asset>/
    ├── figures/
    │   ├── seismic_sections/
    │   │   └── seismic_section.png
    │   ├── trace_examples/
    │   │   └── example_traces.png
    │   ├── error_analysis/
    │   │   └── results_summary.png
    │   └── qc_diagnostics/
    │       ├── error_vs_offset.png
    │       ├── travel_time_curve.png
    │       ├── residual_analysis.png
    │       ├── snr_distribution.png
    │       ├── pick_confidence.png
    │       ├── velocity_fit.png
    │       └── filter_comparison.png
    └── results/
        ├── picks_shot_<id>.npz
        ├── metrics_reference_shot.json
        └── metrics_full_dataset.json   # only with --full-eval
```
Additional ones are used for convenience (e.g.: slides).

### Metrics JSON schema

```json
{
  "mae": 12.4,
  "median_absolute_error": 9.1,
  "std_error": 18.3,
  "mean_error": -1.2,
  "within_25ms": 61.3,
  "within_50ms": 84.7,
  "within_100ms": 96.2,
  "n_valid": 482
}
```

---

## Notebooks

| Notebook | Purpose |
|---|---|
| `01_data_exploration_improved.ipynb` | HDF5 structure inspection, label statistics, SNR distribution, dead-trace detection |
| `02_feature_analysis_improved.ipynb` | Offset regime analysis, filter comparisons, picker parameter sensitivity |
| `03_results_visualization_fixed.ipynb` | Full results visualisation, cross-dataset comparison, residual analysis |


## Known Limitations

- **Label sparsity** — Traces with `first_breaks == 0` are excluded from evaluation. Datasets with very few labels (< 5 per shot) may produce unreliable auto-tuning.
- **Single-file HDF5** — Each asset must be a single HDF5 file; multi-file or SEG-Y inputs are not supported.
- **Fixed filter bank** — The bandpass filter corners (5–50 Hz) are global. Assets with very different dominant frequencies (e.g. > 200 Hz) may need manual adjustment in `main.py`.
- **No GPU acceleration** — All processing is CPU-bound NumPy/SciPy. Very large datasets (> 10 M traces) may be slow without the `--full-eval` flag being omitted.
