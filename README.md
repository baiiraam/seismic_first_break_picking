```markdown
# LOOK AT THIS Seismic Data – First Break Picking

Adaptive first‑break picking for four 3‑D seismic datasets (Brunswick, Halfmile, Lalor, Sudbury) (All of them could not be stored and processed, instead, only two: Halfmile and Sudbury). The pipeline loads HDF5 files, applies SEG‑Y coordinate scaling, auto‑tunes picker parameters from multiple shots, and evaluates results against manual labels.

## Key Features

- **Multi‑dataset support** – processes all four assets with a unified interface
- **Adaptive picking** – hybrid method combining STA/LTA (near offsets), AIC (mid offsets) and gradient threshold (far offsets)
- **Multi‑shot auto‑tuning** – regime boundaries (near/far) are averaged from several representative shots for robust cross‑dataset performance
- **Outlier correction** – sliding‑median filter removes spurious picks
- **Comprehensive QC** – generates seismic sections, error distributions, travel‑time curves, SNR analysis, confidence maps and velocity fits
- **Full‑dataset evaluation** – optionally evaluate all shots (not just the reference shot)
- **Caching** – NPZ cache avoids reloading HDF5; results survive even after source files are removed

## Requirements

- Python 3.9+
- NumPy, SciPy, Matplotlib, h5py, tqdm

## Installation

```bash
git clone https://github.com/your-repo/look-at-this-seismic-data.git
cd look-at-this-seismic-data
pip install -r requirements.txt
```

## Directory Structure

```
look-at-this-seismic-data/
├── data/
│   ├── raw/                      # HDF5 source files (one per asset)
│   │   ├── Brunswick_orig_1500ms_V2.hdf5
│   │   ├── Halfmile3D_add_geom_sorted.hdf5
│   │   ├── Lalor_raw_z_1500ms_norp_geom_v3.hdf5
│   │   └── preprocessed_Sudbury3D.hdf5
│   └── processed/                # NPZ caches (auto‑generated)
├── outputs/                      # Results: figures, metrics, logs
├── src/
│   ├── data_loader.py            # HDF5 loading + coordinate scaling
│   ├── picker.py                 # FirstBreakPicker with auto‑tuning
│   ├── utils.py                  # Metrics, SNR, bandpass, I/O
│   └── visualize.py              # All QC plotting routines
├── notebooks/                    # Exploration & validation notebooks
│   ├── 01_data_exploration_improved.ipynb
│   ├── 02_feature_analysis_improved.ipynb
│   └── 03_results_visualization_fixed.ipynb
└── main.py                       # Main pipeline entry point
```

## Quick Start

Run the full pipeline on all four assets:

```bash
python main.py (recommended)
```

Run only specific assets:

```bash
python main.py --assets halfmile sudbury
```

Force reload from HDF5 (ignore caches):

```bash
python main.py --no-cache
```

Evaluate **all** shots per asset (slower but more complete statistics):

```bash
python main.py --full-eval
```

## Outputs

For each asset, the pipeline creates:

```
outputs/<asset>/
├── figures/
│   ├── seismic_sections/     # Seismic section with picks overlaid
│   ├── error_analysis/       # Scatter plots, error histograms
│   ├── trace_examples/       # Individual trace panels (raw vs filtered)
│   └── qc_diagnostics/       # SNR, confidence, velocity fit, residuals
├── results/
│   ├── picks_shot_<id>.npz   # Predicted picks, outliers, offsets
│   ├── metrics_reference_shot.json
│   └── metrics_full_dataset.json (if --full-eval)
└── logs/app.log
```

A **cross‑dataset comparison** figure and summary JSON are written to `outputs/`.

## Algorithm Overview

The picker adapts to offset:

| Offset Range | Picker          | Characteristics                     |
|--------------|----------------|-------------------------------------|
| Near         | STA/LTA         | sharp, high‑amplitude onset         |
| Mid          | AIC             | gradual onset, moderate SNR         |
| Far          | Gradient threshold | attenuated, smooth arrivals      |

**Auto‑tuning** collects several labelled shots, computes the 25th/75th percentiles of their labelled offsets, and sets `near_max_m` and `far_min_m` as the averages across shots.
