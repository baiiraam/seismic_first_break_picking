THIS MAY NEED MODIFICATION


# First Break Picking – Seismic Processing Pipeline

Automated, physics-aware picking of **first-break arrivals** in 3-D seismic
shot gathers, with integrated noise reduction and QC visualisations.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [What is First-Break Picking?](#2-what-is-first-break-picking)
3. [Repository Structure](#3-repository-structure)
4. [Pipeline Walkthrough](#4-pipeline-walkthrough)
5. [Algorithms & Techniques](#5-algorithms--techniques)
   - 5.1 [Noise Reduction](#51-noise-reduction)
   - 5.2 [STA/LTA (Near Offsets)](#52-stalta-near-offsets)
   - 5.3 [AIC (Mid Offsets)](#53-aic-mid-offsets)
   - 5.4 [Gradient Threshold (Far Offsets)](#54-gradient-threshold-far-offsets)
   - 5.5 [Outlier Removal](#55-outlier-removal)
   - 5.6 [SNR Estimation](#56-snr-estimation)
6. [Visualisations](#6-visualisations)
7. [Metrics](#7-metrics)
8. [Critical Issues Fixed in Refactor](#8-critical-issues-fixed-in-refactor)
9. [Improvements Made](#9-improvements-made)
10. [Running the Pipeline](#10-running-the-pipeline)
11. [Dependencies](#11-dependencies)

---

## 1. Project Overview

Seismic acquisition produces thousands of waveform traces per shot.  The
**first break** is the very first wave energy to arrive at each receiver –
caused by the direct or critically refracted wave travelling through the
near-surface.  Accurate first-break picks are essential for:

- **Static corrections** – compensating for near-surface velocity variations
  before stacking
- **Refraction tomography** – building a near-surface velocity model
- **Data quality control** – identifying dead, noisy, or reversed-polarity
  traces

This project implements a classical (non-ML) adaptive picker that selects the
best algorithm for each trace based on its source-receiver **offset**, applies
configurable noise reduction, removes spatial outliers, and produces a full
suite of QC plots.

---

## 2. What is First-Break Picking?

```
   Shot point                   Receivers →
       *  ────────────────────────────────────────
           \                  /
            \  Direct wave   /
             \              /  ← First break: earliest arrival
              \            /
               ────────────
                Refractor
```

Each trace records ground motion as a function of time.  Before the first
break, the trace is purely noise.  The picker's job is to find the exact
sample where wave energy first arrives.  The difficulty:

- **Near offsets** – the break arrives early, the signal is strong but the
  onset is abrupt and easily masked by high-frequency noise.
- **Mid offsets** – gradual onset, requires statistical approaches.
- **Far offsets** – the break arrives late (~500–950 ms), long travel paths
  attenuate high frequencies, making gradient-based methods more robust.

---

## 3. Repository Structure

```
project/
├── main.py                  # Pipeline entry point
├── src/
│   ├── __init__.py
│   ├── data_loader.py       # HDF5 I/O + shot extraction
│   ├── picker.py            # FirstBreakPicker class
│   ├── utils.py             # Metrics, outlier removal, SNR
│   └── visualize.py         # All plotting routines
├── data/
│   ├── raw/                 # Input HDF5 (not tracked by git)
│   └── processed/           # NPZ cache files
└── outputs/
    ├── figures/
    │   ├── seismic_sections/
    │   ├── trace_examples/
    │   ├── error_analysis/
    │   └── qc_diagnostics/
    ├── results/             # metrics.json, cached picks
    └── logs/                # app.log
```

---

## 4. Pipeline Walkthrough

```
HDF5 file
    │
    ▼
load_seismic_data()          ← reads traces, first_breaks, coordinates
    │
    ▼
find_shot_with_variation()   ← selects a shot with ≥10 unique label values
    │
    ▼
compute_offsets()            ← Euclidean source→receiver distances (m)
    │
    ▼
FirstBreakPicker.pick_batch()
    ├─ _preprocess()         ← bandpass filter → Gaussian smooth → normalise
    ├─ _pick_near()          ← STA/LTA    (offset < 500 m)
    ├─ _pick_mid()           ← AIC        (500 – 2000 m)
    └─ _pick_far()           ← Gradient   (offset > 2000 m)
    │
    ▼
remove_outliers()            ← sliding-median spike removal
    │
    ▼
calculate_metrics()          ← MAE, median AE, within-N-ms rates
    │
    ▼
Visualisations (×10 plots)
```

---

## 5. Algorithms & Techniques

### 5.1 Noise Reduction

Two noise-reduction steps are applied **before** the picking
characteristic function is computed:

#### Butterworth Bandpass Filter

```python
b, a = butter(4, [low / nyquist, high / nyquist], btype="band")
trace_filtered = filtfilt(b, a, trace)
```

- **Why bandpass?**  Seismic body-wave energy is concentrated in the
  5–100 Hz band.  Low-frequency drift (instrument tilt, wind) and
  high-frequency electronic noise lie outside this band.
- **`filtfilt`** applies the filter twice (forward then backward) achieving
  **zero phase shift** – critical because any phase delay would shift the
  apparent pick time.
- The default passband is **5–50 Hz**, controlled by `BANDPASS_HZ` in
  `main.py`.

#### Gaussian Smoothing

```python
kernel = exp(-x² / 2σ²) / sum(kernel)
trace_smooth = convolve(trace, kernel, mode="same")
```

- Suppresses sample-level spike noise that survives the bandpass.
- Applied with a manually constructed kernel to avoid the removed
  `scipy.signal.gaussian` dependency.
- Far-offset traces receive **1.5× the base sigma** because attenuation
  at long paths increases high-frequency noise relatively.
- Setting `gaussian_sigma=0` disables this step entirely.

---

### 5.2 STA/LTA (Near Offsets, < 500 m)

The **Short-Term / Long-Term Average** ratio measures how rapidly the local
energy level increases:

```
STA(t) = (1/n_sta) Σ  x(t-k)²   over k = 0…n_sta
LTA(t) = (1/n_lta) Σ  x(t-k)²   over k = 0…n_lta
ratio(t) = STA(t) / LTA(t)
```

The first-break pick is the first sample where `ratio > 1.5`.  This
threshold means the local energy is 50 % higher than the background.

**Why STA/LTA for near offsets?**  Near-offset first breaks are sharp,
high-amplitude arrivals.  The energy ratio responds instantly to an abrupt
onset, making it the most sensitive detector in this regime.

Implementation uses `np.convolve` with rectangular windows for efficiency.
If no trigger is found, the method falls back to AIC.

---

### 5.3 AIC (Mid Offsets, 500–2000 m)

The **Akaike Information Criterion** models the trace as two zero-mean
Gaussian segments separated at sample *k*:

```
AIC(k) = k · log(var(x[0:k])) + (N-k) · log(var(x[k:N]))
```

The minimum of AIC corresponds to the split point where the two-segment
model fits best – i.e. where signal statistics change most abruptly (the
onset of wave energy).

**Vectorised implementation:**

```python
cs  = cumsum(trace)          # cumulative sum
cs2 = cumsum(trace²)         # cumulative sum of squares

# variance of segment [0, k):
var1 = cs2[k-1]/k - (cs[k-1]/k)²

# variance of segment [k, N):
var2 = (cs2[-1] - cs2[k-1])/(N-k) - ((cs[-1] - cs[k-1])/(N-k))²

aic = k·log(var1) + (N-k)·log(var2)
pick = argmin(aic)
```

Using cumulative sums reduces the computation from O(N²) to O(N), which
is essential when processing hundreds of traces.

**Why AIC for mid offsets?**  Mid-offset arrivals have a more gradual
onset that STA/LTA may miss, but the signal-to-noise ratio is still
reasonable.  AIC makes a global decision over the whole search window,
so it is less sensitive to individual noisy samples.

---

### 5.4 Gradient Threshold (Far Offsets, > 2000 m)

For far offsets, attenuation renders the wavefield smooth.  A large
gradient (rapid change in amplitude) marks the wave onset:

```
gradient(t) = |dx/dt|   (numpy.gradient central-difference)
running_mean = convolve(gradient, ones(15ms_window))
pick = first sample where running_mean > 85th percentile
```

An additional Gaussian pass (1.5× sigma) suppresses any residual spikes
before gradient computation.

**Why gradient for far offsets?**  Low-frequency, smooth arrivals
respond poorly to energy-ratio methods.  The gradient amplifies the
transition from flat pre-arrival noise to the ramp-up of the wave,
making it the most robust detector in the high-attenuation regime.

---

### 5.5 Outlier Removal

After batch picking, a **sliding-median filter** identifies and replaces
spatial outliers:

```
for each trace i:
    window = picks[i-half : i+half+1]
    median = median(window)
    std    = std(window)
    if |picks[i] - median| > threshold × std:
        picks[i] = median          # replace with local median
```

- Default window: **21 traces** (≈ 10 traces either side)
- Default threshold: **2.5 σ**
- This corrects isolated bad picks without distorting the overall
  moveout trend.

---

### 5.6 SNR Estimation

Signal-to-Noise Ratio is estimated in the time domain:

```
noise_power  = mean(x[pick - pre_window : pick]²)
signal_power = mean(x[pick : pick + post_window]²)
SNR_dB       = 10 × log10(signal_power / noise_power)
```

This gives a per-trace quality indicator.  Traces with SNR < 6 dB are
flagged as poor quality in the SNR distribution plot.

---

## 6. Visualisations

### Existing plots

| File | Description |
|---|---|
| `seismic_sections/seismic_section.png` | Colour-image section with picks overlaid; optionally shows raw vs. Gaussian-smoothed side-by-side |
| `trace_examples/example_traces.png` | 6 individual trace panels showing raw waveform, true pick (green), and predicted pick (red); optionally overlays filtered trace |
| `error_analysis/results_summary.png` | 2×2 dashboard: true-vs-predicted scatter, error histogram, error-vs-trace-index, performance bar chart |
| `qc_diagnostics/error_vs_offset.png` | Error scatter coloured by magnitude, mean error line, and linear trend |
| `qc_diagnostics/travel_time_curve.png` | t-x moveout: true (green) and predicted (red) picks vs. offset with Gaussian-smoothed trend lines |
| `qc_diagnostics/residual_analysis.png` | 4-panel: residual histogram + Gaussian fit, residuals vs. offset with 95 % CI band, Q-Q normality plot, mean error per offset quartile |

### New plots added in this refactor

| File | What it shows | Why it's useful |
|---|---|---|
| `qc_diagnostics/snr_distribution.png` | Histogram of per-trace SNR (dB) with colour-coded quality tiers (Poor / Fair / Good / Excellent) | Immediately shows what fraction of the gather is reliable; informs whether more aggressive filtering is needed |
| `qc_diagnostics/pick_confidence.png` | Scatter of \|error\| vs. offset, coloured by local pick consistency (inverse of sliding std of predicted picks) | Highlights spatial zones where the picker is uncertain – spots to inspect manually or refine regime boundaries |
| `qc_diagnostics/velocity_fit.png` | Linear velocity fit (t = x/V + t₀) to true and predicted picks; second panel shows non-linear residuals | The apparent velocity V is a direct geophysical QC: large discrepancy between V_true and V_pred signals a systematic timing bias. The residual panel exposes refraction structure missed by the linear model |
| `qc_diagnostics/filter_comparison.png` | Single-trace stacked panel: raw / bandpass / bandpass+Gaussian, all on the same amplitude scale | The most direct way to tune `BANDPASS_HZ` and `GAUSSIAN_SIGMA` before running the full batch |

---

## 7. Metrics

| Metric | Description |
|---|---|
| `mae` | Mean Absolute Error (ms) – average pick deviation |
| `median_absolute_error` | Median AE – more robust to large outliers than MAE |
| `std_error` | Standard deviation of signed errors – measures spread |
| `mean_error` | Mean signed error – detects systematic bias (+ = picks too late) |
| `within_25ms` | % of labelled traces where \|error\| ≤ 25 ms |
| `within_50ms` | % of labelled traces where \|error\| ≤ 50 ms |
| `within_100ms` | % of labelled traces where \|error\| ≤ 100 ms |
| `n_valid` | Number of traces with a reference label (SPARE1 > 0) |

Only traces with a reference label (`first_breaks > 0`) contribute to
any metric.

---

## 8. Critical Issues Fixed in Refactor

### `scipy.signal.gaussian` removed in SciPy 1.14

The original code imported `gaussian` from `scipy.signal`, which was
**deprecated and removed** in recent SciPy versions.  The refactored picker
builds the Gaussian kernel manually:

```python
x = np.arange(-radius, radius + 1, dtype=float)
kernel = np.exp(-(x**2) / (2 * sigma**2))
kernel /= kernel.sum()
```

### `compute_offsets` was inlined in `main.py` only

Offset computation was duplicated in `main.py` using
`shot_data['source_x'][0]` (index `[0]` gives source coordinates only for
sorted traces – fragile).  It is now a standalone function
`compute_offsets(shot_data)` in `data_loader.py` that uses per-trace
source coordinates, correctly handling multi-source scenarios.

### `np.savez` vs `np.savez_compressed`

The cache was saved with `np.savez` (uncompressed).  Changed to
`np.savez_compressed` – seismic trace arrays compress 3–5× with negligible
read-time penalty.

### `cached["samp_rate_ms"]` returned as 0-d array, not float

The original code assumed `cached["samp_rate_ms"]` was a Python float.
With `np.load` it returns a 0-dimensional array; downstream arithmetic
worked by accident but logging and comparisons could silently fail.
Now explicitly cast to `float(cached["samp_rate_ms"])`.

### Inconsistent `positions` / `offsets` parameter name

`pick()` and `pick_batch()` used `position` / `positions` interchangeably,
making call-sites confusing.  Renamed consistently to `offset` / `offsets`
throughout, matching the physical meaning.

---

## 9. Improvements Made

### Architecture

- **`compute_offsets()` extracted** to `data_loader.py` – geometry belongs
  with data loading, not the main script.
- **`BANDPASS_HZ`, `GAUSSIAN_SIGMA`, `OUTLIER_WINDOW`, `OUTLIER_THRESH`**
  promoted to named constants at the top of `main.py` – no more hunting
  through the code to change filter parameters.
- **`_ms2idx()` helper** in `FirstBreakPicker` replaces repeated
  `int(X / samp_rate_ms)` expressions, reducing arithmetic errors.
- **`_coerce_2d()` static method** handles 1-D, 2-D, and 3-D trace array
  inputs cleanly.

### Code quality

- All `f"{file_path}"` format strings in `logger.info()` calls replaced
  with `%s` lazy formatting – avoids string construction when the log
  level is not active.
- Removed dead commented-out code blocks (kept in version control history).
- `get_shot_data()` raises `ValueError` on unknown shot ID rather than
  silently returning empty arrays.
- Docstrings added to every public function and class following
  NumPy docstring conventions.

### Visualisations

- Colorbar added to `plot_error_vs_offset` (points are already coloured by
  error magnitude – the bar makes the scale legible).
- `plot_travel_time_curve` now sorts by offset before plotting (was
  plotting unsorted points connected by lines – visually misleading).
- All plots use `ax.set(...)` for compact multi-attribute assignment.

---

## 10. Running the Pipeline

```bash
# Install dependencies
pip install numpy scipy matplotlib h5py

# Place the HDF5 file
cp /path/to/Halfmile3D_add_geom_sorted.hdf5 data/raw/

# Run
python main.py
```

To re-pick after changing filter parameters, delete the cached picks:

```bash
rm outputs/results/predictions_shot_*.npz
python main.py
```

To tune filter parameters visually **without** running the full pipeline,
call `plot_filter_comparison` directly on any trace:

```python
from src.visualize import plot_filter_comparison
import numpy as np

# load any trace…
plot_filter_comparison(trace, time_axis, samp_rate_ms=2.0,
                       bandpass=(5, 50), gaussian_sigma=1.5)
```

---

## 11. Dependencies

| Package | Version tested | Purpose |
|---|---|---|
| `numpy` | ≥ 1.24 | Array operations |
| `scipy` | ≥ 1.11 | `butter`, `filtfilt`, `gaussian_filter1d`, `stats` |
| `matplotlib` | ≥ 3.7 | All plots |
| `h5py` | ≥ 3.9 | HDF5 file reading |

No machine-learning frameworks are required.  The picker is fully
deterministic and reproducible.
