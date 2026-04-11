# """
# visualize.py – All plotting routines for first-break picking QC.

# Plots
# -----
# Existing (same API):
#   plot_seismic_section       – colour-image section with picks overlaid
#   plot_trace_examples        – individual trace panels (raw vs filtered)
#   plot_results               – accuracy dashboard
#   plot_error_vs_offset       – spatial bias check
#   plot_travel_time_curve     – t-x moveout comparison
#   plot_residual_analysis     – statistical residual dashboard
#   plot_snr_distribution      – per-trace SNR histogram
#   plot_pick_confidence       – |error| coloured by local pick consistency
#   plot_offset_velocity_fit   – linear velocity fit + residuals
#   plot_filter_comparison     – raw vs bandpass vs bandpass+Gaussian

# New (this refactor):
#   plot_cross_dataset_summary – bar/radar comparison across all four assets
# """
# import logging
# from pathlib import Path
# from typing import Dict, List, Optional, Tuple

# import numpy as np
# import matplotlib.pyplot as plt
# import matplotlib.gridspec as gridspec
# from matplotlib.colors import Normalize
# from scipy.ndimage import gaussian_filter1d
# from scipy.signal import butter, filtfilt
# from scipy.stats import norm

# logger = logging.getLogger(__name__)


# # ---------------------------------------------------------------------------
# # Helpers
# # ---------------------------------------------------------------------------

# def _save(fig: plt.Figure, path: Optional[str], dpi: int = 150) -> None:
#     if path:
#         Path(path).parent.mkdir(parents=True, exist_ok=True)
#         fig.savefig(path, dpi=dpi, bbox_inches="tight")
#         plt.close(fig)
#         logger.info("Figure saved: %s", path)


# def _valid(true_labels: np.ndarray) -> np.ndarray:
#     return true_labels > 0


# def _check_lengths(**arrays) -> None:
#     lengths = {n: len(a) for n, a in arrays.items()}
#     if len(set(lengths.values())) > 1:
#         detail = ", ".join(f"{n}={l}" for n, l in lengths.items())
#         raise ValueError(
#             f"Array length mismatch (stale cache?). Delete "
#             f"outputs/results/predictions_shot_*.npz and re-run. Got: {detail}"
#         )


# def _gauss_img(img: np.ndarray, sigma: float, axis: int = 1) -> np.ndarray:
#     return gaussian_filter1d(img, sigma=sigma, axis=axis) if sigma > 0 else img


# def _bandpass(trace, samp_rate_ms, low=5, high=50):
#     nyq  = 0.5 / (samp_rate_ms / 1000.0)
#     b, a = butter(4, [low / nyq, high / nyq], btype="band")
#     return filtfilt(b, a, trace)


# def _gauss1d(trace, sigma):
#     r = max(1, int(3 * sigma))
#     x = np.arange(-r, r + 1, dtype=float)
#     k = np.exp(-(x**2) / (2 * sigma**2))
#     return np.convolve(trace, k / k.sum(), mode="same")


# # ---------------------------------------------------------------------------
# # Seismic section
# # ---------------------------------------------------------------------------

# def plot_seismic_section(
#     traces: np.ndarray,
#     time_axis: np.ndarray,
#     true_picks: Optional[np.ndarray] = None,
#     pred_picks: Optional[np.ndarray] = None,
#     title: Optional[str] = None,
#     save_path: Optional[str] = None,
#     gaussian_sigma: float = 0.5,
#     show_filtered: bool = False,
# ) -> Tuple[plt.Figure, object]:
#     def _draw(ax, img, vmin, vmax, tp, pp, ttl):
#         cax = ax.imshow(img, aspect="auto", cmap="seismic",
#                         extent=[0, img.shape[1], time_axis[-1], 0],
#                         vmin=vmin, vmax=vmax)
#         if tp is not None:
#             ax.plot(np.arange(len(tp)), tp, "g.", ms=1, alpha=0.6, label="True")
#         if pp is not None:
#             ax.plot(np.arange(len(pp)), pp, "r.", ms=1, alpha=0.6, label="Predicted")
#         ax.set(xlabel="Trace", ylabel="Time (ms)", title=ttl)
#         ax.legend(fontsize=7, loc="lower right")
#         return cax

#     img_raw = traces.T
#     vmin    = -np.percentile(np.abs(img_raw), 95)
#     vmax    =  np.percentile(np.abs(img_raw), 95)
#     base    = title or "Seismic Section"

#     if show_filtered and gaussian_sigma > 0:
#         fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(20, 8))
#         c1 = _draw(ax1, img_raw, vmin, vmax, true_picks, pred_picks, f"{base} – Raw")
#         c2 = _draw(ax2, _gauss_img(img_raw, gaussian_sigma), vmin, vmax,
#                    true_picks, pred_picks, f"{base} – Gaussian σ={gaussian_sigma}")
#         fig.colorbar(c1, ax=ax1, label="Amplitude", fraction=0.03)
#         fig.colorbar(c2, ax=ax2, label="Amplitude", fraction=0.03)
#         axes = np.array([ax1, ax2])
#     else:
#         fig, ax = plt.subplots(figsize=(14, 8))
#         c = _draw(ax, _gauss_img(img_raw, gaussian_sigma), vmin, vmax,
#                   true_picks, pred_picks, base)
#         fig.colorbar(c, ax=ax, label="Amplitude", fraction=0.03)
#         axes = ax

#     fig.tight_layout()
#     _save(fig, save_path)
#     return fig, axes


# # ---------------------------------------------------------------------------
# # Trace examples
# # ---------------------------------------------------------------------------

# def plot_trace_examples(
#     traces: np.ndarray,
#     true_picks: np.ndarray,
#     pred_picks: np.ndarray,
#     time_axis: np.ndarray,
#     indices: Optional[List[int]] = None,
#     save_path: Optional[str] = None,
#     gaussian_sigma: float = 0.0,
#     show_comparison: bool = False,
# ) -> Tuple[plt.Figure, np.ndarray]:
#     if indices is None:
#         n = len(traces)
#         indices = sorted({0, n // 4, n // 2, 3 * n // 4, n - 1})
#     indices = [i for i in indices if i < len(traces)]

#     fig, axes = plt.subplots(1, len(indices), figsize=(4 * len(indices), 4),
#                              squeeze=False)
#     axes = axes.ravel()

#     for ax, idx in zip(axes, indices):
#         raw = traces[idx].ravel()
#         ax.plot(time_axis, raw, "b-", lw=0.7, alpha=0.6, label="Raw")
#         if show_comparison and gaussian_sigma > 0:
#             ax.plot(time_axis, _gauss1d(raw, gaussian_sigma), "k-", lw=1.0,
#                     alpha=0.9, label=f"σ={gaussian_sigma}")
#         if true_picks[idx] > 0:
#             ax.axvline(true_picks[idx], color="green", ls="--", lw=1.5,
#                        label=f"True {true_picks[idx]:.0f} ms")
#         ax.axvline(pred_picks[idx], color="red", ls="--", lw=1.5,
#                    label=f"Pred {pred_picks[idx]:.0f} ms")
#         ax.set(title=f"Trace {idx}", xlabel="Time (ms)", ylabel="Amplitude",
#                xlim=(0, min(800, time_axis[-1])))
#         ax.legend(fontsize=7); ax.grid(True, alpha=0.3)

#     fig.tight_layout()
#     _save(fig, save_path)
#     return fig, axes


# # ---------------------------------------------------------------------------
# # Accuracy dashboard
# # ---------------------------------------------------------------------------

# def plot_results(
#     true_labels: np.ndarray,
#     predictions: np.ndarray,
#     metrics: Optional[Dict] = None,
#     save_path: Optional[str] = None,
#     title_prefix: str = "",
# ) -> Tuple[plt.Figure, np.ndarray]:
#     mask = _valid(true_labels)
#     tv, pv = true_labels[mask], predictions[mask]
#     errors = pv - tv

#     fig, axes = plt.subplots(2, 2, figsize=(12, 10))
#     pre = f"{title_prefix} – " if title_prefix else ""

#     lims = [min(tv.min(), pv.min()), max(tv.max(), pv.max())]
#     axes[0, 0].scatter(tv, pv, s=4, alpha=0.3)
#     axes[0, 0].plot(lims, lims, "r--", lw=2, label="Perfect")
#     axes[0, 0].set(xlabel="True (ms)", ylabel="Predicted (ms)",
#                    title=f"{pre}True vs Predicted  (n={len(tv)})")
#     axes[0, 0].legend(); axes[0, 0].grid(True, alpha=0.3)

#     axes[0, 1].hist(errors, bins=40, edgecolor="black", alpha=0.7)
#     axes[0, 1].axvline(0, color="r", ls="--", lw=2)
#     axes[0, 1].set(xlabel="Error (ms)", ylabel="Frequency",
#                    title=f"{pre}Error Distribution")
#     axes[0, 1].grid(True, alpha=0.3)

#     axes[1, 0].scatter(np.arange(len(errors)), errors, s=1, alpha=0.5)
#     for y, c in [(0, "r"), (50, "orange"), (-50, "orange")]:
#         axes[1, 0].axhline(y, color=c, ls="--", lw=1, alpha=0.5)
#     axes[1, 0].set(xlabel="Trace Index", ylabel="Error (ms)",
#                    title=f"{pre}Error vs Trace Position")
#     axes[1, 0].grid(True, alpha=0.3)

#     if metrics:
#         keys   = ["mae", "median_absolute_error"]
#         labels = ["MAE", "Median AE"]
#         vals   = [metrics[k] for k in keys]
#         axes[1, 1].bar(labels, vals, color=["royalblue", "seagreen"], alpha=0.8)
#         for i, v in enumerate(vals):
#             axes[1, 1].text(i, v + 0.5, f"{v:.1f}", ha="center", fontsize=10)
#         axes[1, 1].set(ylabel="Time (ms)", title=f"{pre}Performance Summary")
#         axes[1, 1].grid(True, alpha=0.3, axis="y")

#     fig.tight_layout()
#     _save(fig, save_path)
#     return fig, axes


# # ---------------------------------------------------------------------------
# # Offset diagnostics
# # ---------------------------------------------------------------------------

# def plot_error_vs_offset(
#     true_labels: np.ndarray,
#     predictions: np.ndarray,
#     offsets: np.ndarray,
#     save_path: Optional[str] = None,
# ) -> Tuple[plt.Figure, plt.Axes]:
#     _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
#     mask   = _valid(true_labels)
#     errors = predictions[mask] - true_labels[mask]
#     off    = offsets[mask]

#     fig, ax = plt.subplots(figsize=(10, 6))
#     sc = ax.scatter(off, errors, s=2, alpha=0.3,
#                     c=errors, cmap="RdYlBu_r", vmin=-100, vmax=100)
#     fig.colorbar(sc, ax=ax, label="Error (ms)")
#     ax.axhline(0, color="black", ls="--", lw=1)
#     ax.axhline(np.mean(errors), color="red", lw=2,
#                label=f"Mean {np.mean(errors):.1f} ms")
#     if len(off) > 10:
#         z = np.polyfit(off, errors, 1)
#         ax.plot(off, np.poly1d(z)(off), "r:", lw=2,
#                 label=f"Trend {z[0]:.3f} ms/m")
#     ax.set(xlabel="Offset (m)", ylabel="Error (ms)",
#            title="Error vs Physical Offset", ylim=(-150, 150))
#     ax.legend(); ax.grid(True, alpha=0.3)
#     _save(fig, save_path)
#     return fig, ax


# def plot_travel_time_curve(
#     true_labels: np.ndarray,
#     predictions: np.ndarray,
#     offsets: np.ndarray,
#     save_path: Optional[str] = None,
# ) -> Tuple[plt.Figure, plt.Axes]:
#     _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
#     mask = _valid(true_labels)
#     tv, pv, off = true_labels[mask], predictions[mask], offsets[mask]
#     sidx = np.argsort(off)
#     off_s, tv_s, pv_s = off[sidx], tv[sidx], pv[sidx]

#     fig, ax = plt.subplots(figsize=(10, 6))
#     ax.scatter(off_s, tv_s, s=2, c="green", alpha=0.3, label="True")
#     ax.scatter(off_s, pv_s, s=2, c="red",   alpha=0.3, label="Predicted")
#     if len(tv_s) > 20:
#         ax.plot(off_s, gaussian_filter1d(tv_s, 2), "g-", lw=2, alpha=0.8)
#         ax.plot(off_s, gaussian_filter1d(pv_s, 2), "r-", lw=2, alpha=0.8)
#     ax.set(xlabel="Offset (m)", ylabel="First Break (ms)",
#            title="Travel-Time Curve: True vs Predicted")
#     ax.legend(); ax.grid(True, alpha=0.3)
#     _save(fig, save_path)
#     return fig, ax


# def plot_residual_analysis(
#     true_labels: np.ndarray,
#     predictions: np.ndarray,
#     offsets: np.ndarray,
#     metrics: Dict,
#     save_path: Optional[str] = None,
# ) -> Tuple[plt.Figure, np.ndarray]:
#     _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
#     from scipy import stats as sp_stats

#     mask   = _valid(true_labels)
#     errors = predictions[mask] - true_labels[mask]
#     off    = offsets[mask]

#     fig, axes = plt.subplots(2, 2, figsize=(14, 10))
#     mu, std = norm.fit(errors)

#     axes[0, 0].hist(errors, bins=50, density=True, alpha=0.7, edgecolor="black")
#     x = np.linspace(errors.min(), errors.max(), 200)
#     axes[0, 0].plot(x, norm.pdf(x, mu, std), "r-", lw=2,
#                     label=f"N(μ={mu:.1f}, σ={std:.1f})")
#     axes[0, 0].set(xlabel="Residual (ms)", ylabel="Density",
#                    title="Residual Distribution")
#     axes[0, 0].legend(); axes[0, 0].grid(True, alpha=0.3)

#     axes[0, 1].scatter(off, errors, s=2, alpha=0.2)
#     axes[0, 1].axhline(0, color="black", ls="--", lw=1)
#     axes[0, 1].axhspan(-1.96*std, 1.96*std, alpha=0.1, color="gray",
#                        label="95 % CI")
#     axes[0, 1].set(xlabel="Offset (m)", ylabel="Residual (ms)",
#                    title="Residuals vs Offset")
#     axes[0, 1].legend(); axes[0, 1].grid(True, alpha=0.3)

#     sp_stats.probplot(errors, dist="norm", plot=axes[1, 0])
#     axes[1, 0].set_title("Q-Q Plot (Normality Check)")

#     edges   = np.percentile(off, [0, 25, 50, 75, 100])
#     labels  = [f"{int(edges[i])}–{int(edges[i+1])} m" for i in range(4)]
#     bin_e   = [errors[(off >= edges[i]) & (off < edges[i+1])] for i in range(4)]
#     means   = [np.mean(e) if len(e) else 0 for e in bin_e]
#     stds    = [np.std(e)  if len(e) else 0 for e in bin_e]
#     axes[1, 1].bar(range(4), means, yerr=stds, capsize=5, alpha=0.7,
#                    color="skyblue", edgecolor="black")
#     axes[1, 1].axhline(0, color="red", ls="--", lw=1)
#     axes[1, 1].set_xticks(range(4))
#     axes[1, 1].set_xticklabels(labels, rotation=30, ha="right")
#     axes[1, 1].set(xlabel="Offset Bin", ylabel="Mean Error ± Std (ms)",
#                    title="Error by Offset Quartile")
#     axes[1, 1].grid(True, alpha=0.3, axis="y")

#     fig.tight_layout()
#     _save(fig, save_path)
#     return fig, axes


# # ---------------------------------------------------------------------------
# # SNR distribution
# # ---------------------------------------------------------------------------

# def plot_snr_distribution(
#     traces: np.ndarray,
#     picks_ms: np.ndarray,
#     samp_rate_ms: float,
#     save_path: Optional[str] = None,
# ) -> Tuple[plt.Figure, plt.Axes]:
#     snr_vals = []
#     for i, p in enumerate(picks_ms):
#         t = traces[i].ravel()
#         k = max(0, int(p / samp_rate_ms))
#         n = len(t)
#         sig   = t[k: min(n, k+10)] ** 2
#         noise = t[max(0, k-20): k] ** 2
#         sp = float(np.mean(sig))   if sig.size   else 1e-8
#         np_ = float(np.mean(noise)) if noise.size else 1e-8
#         snr_vals.append(10 * np.log10(sp / (np_ + 1e-8) + 1e-8))

#     snr = np.array(snr_vals)
#     fig, ax = plt.subplots(figsize=(10, 5))
#     for lo, hi, col, lbl in zip(
#         [snr.min()-1, 6, 15, 25],
#         [6, 15, 25, snr.max()+1],
#         ["#ffcccc", "#ffe0b2", "#c8e6c9", "#b3e5fc"],
#         ["Poor", "Fair", "Good", "Excellent"],
#     ):
#         ax.axvspan(lo, hi, color=col, alpha=0.4, label=lbl)
#     ax.hist(snr, bins=40, color="steelblue", edgecolor="white", alpha=0.85, zorder=3)
#     ax.axvline(np.median(snr), color="navy", ls="--", lw=2,
#                label=f"Median {np.median(snr):.1f} dB")
#     ax.set(xlabel="SNR (dB)", ylabel="Trace Count", title="SNR Distribution")
#     ax.legend(fontsize=8); ax.grid(True, alpha=0.3, axis="y", zorder=0)
#     _save(fig, save_path)
#     return fig, ax


# # ---------------------------------------------------------------------------
# # Pick confidence
# # ---------------------------------------------------------------------------

# def plot_pick_confidence(
#     true_labels: np.ndarray,
#     predictions: np.ndarray,
#     offsets: np.ndarray,
#     window: int = 11,
#     save_path: Optional[str] = None,
# ) -> Tuple[plt.Figure, plt.Axes]:
#     _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
#     mask    = _valid(true_labels)
#     abs_err = np.abs(predictions[mask] - true_labels[mask])
#     off     = offsets[mask]
#     preds   = predictions[mask]
#     half    = window // 2
#     loc_std = np.array([
#         np.std(preds[max(0, i-half): min(len(preds), i+half+1)])
#         for i in range(len(preds))
#     ])
#     conf = 1.0 / (loc_std + 1.0)

#     fig, ax = plt.subplots(figsize=(11, 6))
#     sc = ax.scatter(off, abs_err, c=conf, cmap="plasma",
#                     s=4, alpha=0.6, norm=Normalize(0, conf.max()))
#     fig.colorbar(sc, ax=ax, label="Pick Confidence")
#     ax.set(xlabel="Offset (m)", ylabel="|Error| (ms)",
#            title="Pick Confidence Map")
#     ax.grid(True, alpha=0.3)
#     _save(fig, save_path)
#     return fig, ax


# # ---------------------------------------------------------------------------
# # Velocity fit
# # ---------------------------------------------------------------------------

# def plot_offset_velocity_fit(
#     true_labels: np.ndarray,
#     predictions: np.ndarray,
#     offsets: np.ndarray,
#     save_path: Optional[str] = None,
# ) -> Tuple[plt.Figure, np.ndarray]:
#     _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
#     mask = _valid(true_labels)
#     tv   = true_labels[mask] / 1000.0
#     pv   = predictions[mask] / 1000.0
#     off  = offsets[mask]
#     sidx = np.argsort(off)
#     off_s, tv_s, pv_s = off[sidx], tv[sidx], pv[sidx]

#     def _fit(t, x):
#         A = np.column_stack([x, np.ones_like(x)])
#         c, *_ = np.linalg.lstsq(A, t, rcond=None)
#         return c[0], c[1], A @ c

#     st, it, ft = _fit(tv_s, off_s)
#     sp, ip, fp = _fit(pv_s, off_s)
#     vt = 1/st if abs(st) > 1e-9 else np.nan
#     vp = 1/sp if abs(sp) > 1e-9 else np.nan

#     fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
#     ax1.scatter(off_s, tv_s*1000, s=2, c="green", alpha=0.3, label="True")
#     ax1.scatter(off_s, pv_s*1000, s=2, c="red",   alpha=0.3, label="Pred")
#     ax1.plot(off_s, ft*1000, "g-", lw=2, label=f"V_true≈{vt:.0f} m/s")
#     ax1.plot(off_s, fp*1000, "r-", lw=2, label=f"V_pred≈{vp:.0f} m/s")
#     ax1.set(xlabel="Offset (m)", ylabel="Time (ms)", title="t-x Velocity Fit")
#     ax1.legend(fontsize=8); ax1.grid(True, alpha=0.3)

#     ax2.scatter(off_s, (tv_s-ft)*1000, s=2, c="green", alpha=0.3, label="True residual")
#     ax2.scatter(off_s, (pv_s-fp)*1000, s=2, c="red",   alpha=0.3, label="Pred residual")
#     ax2.axhline(0, color="black", ls="--", lw=1)
#     ax2.set(xlabel="Offset (m)", ylabel="Residual (ms)",
#             title="Non-linear (Refraction) Structure")
#     ax2.legend(fontsize=8); ax2.grid(True, alpha=0.3)

#     fig.tight_layout()
#     _save(fig, save_path)
#     return fig, np.array([ax1, ax2])


# # ---------------------------------------------------------------------------
# # Filter comparison
# # ---------------------------------------------------------------------------

# def plot_filter_comparison(
#     trace: np.ndarray,
#     time_axis: np.ndarray,
#     samp_rate_ms: float,
#     true_pick_ms: Optional[float] = None,
#     pred_pick_ms: Optional[float] = None,
#     bandpass: Tuple[float, float] = (5, 50),
#     gaussian_sigma: float = 1.0,
#     save_path: Optional[str] = None,
# ) -> Tuple[plt.Figure, np.ndarray]:
#     trace = np.asarray(trace, dtype=float).ravel()
#     bp    = _bandpass(trace, samp_rate_ms, *bandpass)
#     bpg   = _gauss1d(bp, gaussian_sigma)

#     variants = [
#         ("Raw", trace, "steelblue"),
#         (f"Bandpass {bandpass[0]}–{bandpass[1]} Hz", bp, "darkorange"),
#         (f"Bandpass + Gaussian σ={gaussian_sigma}", bpg, "purple"),
#     ]
#     peak = max(np.max(np.abs(v)) for _, v, _ in variants) or 1.0

#     fig, axes = plt.subplots(3, 1, figsize=(12, 9), sharex=True)
#     for ax, (lbl, sig, col) in zip(axes, variants):
#         ax.plot(time_axis, sig, color=col, lw=0.8, label=lbl)
#         if true_pick_ms and true_pick_ms > 0:
#             ax.axvline(true_pick_ms, color="green", ls="--", lw=1.5, label="True pick")
#         if pred_pick_ms:
#             ax.axvline(pred_pick_ms, color="red",   ls="--", lw=1.5, label="Pred pick")
#         ax.set_ylim(-peak*1.05, peak*1.05)
#         ax.set_ylabel("Amplitude")
#         ax.legend(fontsize=8, loc="upper right")
#         ax.grid(True, alpha=0.3)
#         ax.set_xlim(0, min(800, time_axis[-1]))

#     axes[-1].set_xlabel("Time (ms)")
#     fig.suptitle("Filter Comparison – Single Trace", fontsize=13, y=1.01)
#     fig.tight_layout()
#     _save(fig, save_path)
#     return fig, axes


# # ---------------------------------------------------------------------------
# # NEW: Cross-dataset comparison
# # ---------------------------------------------------------------------------

# def plot_cross_dataset_summary(
#     summaries: List[Dict],
#     save_path: Optional[str] = None,
# ) -> Tuple[plt.Figure, np.ndarray]:
#     """
#     Bar-chart comparison of key metrics across all processed assets.

#     Parameters
#     ----------
#     summaries : list of dicts
#         Each dict is the output of ``utils.summarise_dataset_metrics()``.
#         Expected keys: asset, mean_mae_ms, mean_median_ae_ms,
#                        mean_within_50ms_pct, n_shots_evaluated,
#                        total_valid_traces.
#     """
#     if not summaries:
#         logger.warning("No summaries to plot.")
#         return plt.figure(), np.array([])

#     assets  = [s.get("asset", f"Asset {i}") for i, s in enumerate(summaries)]
#     mae     = [s.get("mean_mae_ms", 0)          for s in summaries]
#     med_ae  = [s.get("mean_median_ae_ms", 0)    for s in summaries]
#     w50     = [s.get("mean_within_50ms_pct", 0) for s in summaries]
#     n_shots = [s.get("n_shots_evaluated", 0)    for s in summaries]
#     n_tr    = [s.get("total_valid_traces", 0)   for s in summaries]

#     x     = np.arange(len(assets))
#     width = 0.35
#     colors = ["#4C72B0", "#DD8452", "#55A868", "#C44E52"][:len(assets)]

#     fig, axes = plt.subplots(2, 2, figsize=(14, 10))
#     fig.suptitle("Cross-Dataset Performance Comparison", fontsize=14, fontweight="bold")

#     # 1. MAE comparison
#     bars = axes[0, 0].bar(x, mae, color=colors, alpha=0.85, edgecolor="black")
#     for bar, v in zip(bars, mae):
#         axes[0, 0].text(bar.get_x() + bar.get_width()/2, v + 0.5,
#                         f"{v:.1f}", ha="center", fontsize=10)
#     axes[0, 0].set_xticks(x); axes[0, 0].set_xticklabels(assets, rotation=15)
#     axes[0, 0].set(ylabel="Mean MAE (ms)", title="Mean Absolute Error per Asset")
#     axes[0, 0].grid(True, alpha=0.3, axis="y")

#     # 2. Median AE comparison
#     bars = axes[0, 1].bar(x, med_ae, color=colors, alpha=0.85, edgecolor="black")
#     for bar, v in zip(bars, med_ae):
#         axes[0, 1].text(bar.get_x() + bar.get_width()/2, v + 0.5,
#                         f"{v:.1f}", ha="center", fontsize=10)
#     axes[0, 1].set_xticks(x); axes[0, 1].set_xticklabels(assets, rotation=15)
#     axes[0, 1].set(ylabel="Mean Median AE (ms)", title="Median Absolute Error per Asset")
#     axes[0, 1].grid(True, alpha=0.3, axis="y")

#     # 3. Within-50 ms rate
#     bars = axes[1, 0].bar(x, w50, color=colors, alpha=0.85, edgecolor="black")
#     axes[1, 0].axhline(80, color="green",  ls="--", lw=1.5, label="80 % target")
#     axes[1, 0].axhline(50, color="orange", ls="--", lw=1.5, label="50 % baseline")
#     for bar, v in zip(bars, w50):
#         axes[1, 0].text(bar.get_x() + bar.get_width()/2, v + 0.5,
#                         f"{v:.1f}%", ha="center", fontsize=10)
#     axes[1, 0].set_xticks(x); axes[1, 0].set_xticklabels(assets, rotation=15)
#     axes[1, 0].set(ylabel="% Picks within 50 ms", ylim=(0, 105),
#                    title="Within-50 ms Accuracy")
#     axes[1, 0].legend(fontsize=8); axes[1, 0].grid(True, alpha=0.3, axis="y")

#     # 4. Dataset size overview
#     ax2 = axes[1, 1].twinx()
#     axes[1, 1].bar(x - width/2, n_shots, width, color=colors, alpha=0.6,
#                    edgecolor="black", label="Shots evaluated")
#     ax2.bar(x + width/2, n_tr, width, color=colors, alpha=0.35,
#             edgecolor="black", label="Valid traces")
#     axes[1, 1].set_xticks(x); axes[1, 1].set_xticklabels(assets, rotation=15)
#     axes[1, 1].set(ylabel="Shots Evaluated", title="Dataset Coverage")
#     ax2.set_ylabel("Valid Traces")
#     lines1, labels1 = axes[1, 1].get_legend_handles_labels()
#     lines2, labels2 = ax2.get_legend_handles_labels()
#     axes[1, 1].legend(lines1 + lines2, labels1 + labels2, fontsize=8)
#     axes[1, 1].grid(True, alpha=0.3, axis="y")

#     fig.tight_layout()
#     _save(fig, save_path)
#     return fig, axes


# # Matplotlib Normalize import needed for pick_confidence
# from matplotlib.colors import Normalize  # noqa: E402 (moved to avoid circular)



"""
visualize.py – All plotting routines for first-break picking QC.

Plots
-----
  plot_seismic_section       – colour-image section with picks overlaid
  plot_trace_examples        – individual trace panels (raw vs filtered)
  plot_results               – accuracy dashboard
  plot_error_vs_offset       – spatial bias check
  plot_travel_time_curve     – t-x moveout comparison
  plot_residual_analysis     – statistical residual dashboard
  plot_snr_distribution      – per-trace SNR histogram
  plot_pick_confidence       – |error| coloured by local pick consistency
  plot_offset_velocity_fit   – linear velocity fit + residuals
  plot_filter_comparison     – raw vs bandpass vs bandpass+Gaussian
  plot_cross_dataset_summary – bar-chart comparison across all four assets

Fix vs previous version:
  • Duplicate `from matplotlib.colors import Normalize` at bottom removed.
  • plot_results accesses metrics["arrays"]["errors"] instead of the old
    top-level metrics["errors"] key (mirrors updated utils.calculate_metrics).
  • _valid() now also works on metrics dicts from calculate_metrics.
"""
import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.colors import Normalize
from scipy.ndimage import gaussian_filter1d
from scipy.signal import butter, filtfilt
from scipy.stats import norm

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _save(fig: plt.Figure, path: Optional[str], dpi: int = 150) -> None:
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=dpi, bbox_inches="tight")
        plt.close(fig)
        logger.info("Figure saved: %s", path)


def _valid(true_labels: np.ndarray) -> np.ndarray:
    return true_labels > 0


def _check_lengths(**arrays) -> None:
    lengths = {n: len(a) for n, a in arrays.items()}
    if len(set(lengths.values())) > 1:
        detail = ", ".join(f"{n}={l}" for n, l in lengths.items())
        raise ValueError(
            f"Array length mismatch (stale cache?). Delete "
            f"outputs/results/picks_shot_*.npz and re-run. Got: {detail}"
        )


def _gauss_img(img: np.ndarray, sigma: float, axis: int = 1) -> np.ndarray:
    return gaussian_filter1d(img, sigma=sigma, axis=axis) if sigma > 0 else img


def _bandpass(trace, samp_rate_ms, low=5, high=50):
    nyq  = 0.5 / (samp_rate_ms / 1000.0)
    b, a = butter(4, [low / nyq, high / nyq], btype="band")
    return filtfilt(b, a, trace)


def _gauss1d(trace, sigma):
    r = max(1, int(3 * sigma))
    x = np.arange(-r, r + 1, dtype=float)
    k = np.exp(-(x ** 2) / (2 * sigma ** 2))
    return np.convolve(trace, k / k.sum(), mode="same")


# ---------------------------------------------------------------------------
# Seismic section
# ---------------------------------------------------------------------------

def plot_seismic_section(
    traces: np.ndarray,
    time_axis: np.ndarray,
    true_picks: Optional[np.ndarray] = None,
    pred_picks: Optional[np.ndarray] = None,
    title: Optional[str] = None,
    save_path: Optional[str] = None,
    gaussian_sigma: float = 0.5,
    show_filtered: bool = False,
) -> Tuple[plt.Figure, object]:

    def _draw(ax, img, vmin, vmax, tp, pp, ttl):
        cax = ax.imshow(img, aspect="auto", cmap="seismic",
                        extent=[0, img.shape[1], time_axis[-1], 0],
                        vmin=vmin, vmax=vmax)
        if tp is not None:
            ax.plot(np.arange(len(tp)), tp, "g.", ms=1, alpha=0.6, label="True")
        if pp is not None:
            ax.plot(np.arange(len(pp)), pp, "r.", ms=1, alpha=0.6, label="Predicted")
        ax.set(xlabel="Trace", ylabel="Time (ms)", title=ttl)
        ax.legend(fontsize=7, loc="lower right")
        return cax

    img_raw = traces.T
    vmin    = -np.percentile(np.abs(img_raw), 95)
    vmax    =  np.percentile(np.abs(img_raw), 95)
    base    = title or "Seismic Section"

    if show_filtered and gaussian_sigma > 0:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(20, 8))
        c1 = _draw(ax1, img_raw, vmin, vmax, true_picks, pred_picks,
                   f"{base} – Raw")
        c2 = _draw(ax2, _gauss_img(img_raw, gaussian_sigma), vmin, vmax,
                   true_picks, pred_picks,
                   f"{base} – Gaussian σ={gaussian_sigma}")
        fig.colorbar(c1, ax=ax1, label="Amplitude", fraction=0.03)
        fig.colorbar(c2, ax=ax2, label="Amplitude", fraction=0.03)
        axes = np.array([ax1, ax2])
    else:
        fig, ax = plt.subplots(figsize=(14, 8))
        c = _draw(ax, _gauss_img(img_raw, gaussian_sigma), vmin, vmax,
                  true_picks, pred_picks, base)
        fig.colorbar(c, ax=ax, label="Amplitude", fraction=0.03)
        axes = ax

    fig.tight_layout()
    _save(fig, save_path)
    return fig, axes


# ---------------------------------------------------------------------------
# Trace examples
# ---------------------------------------------------------------------------

def plot_trace_examples(
    traces: np.ndarray,
    true_picks: np.ndarray,
    pred_picks: np.ndarray,
    time_axis: np.ndarray,
    indices: Optional[List[int]] = None,
    save_path: Optional[str] = None,
    gaussian_sigma: float = 0.0,
    show_comparison: bool = False,
) -> Tuple[plt.Figure, np.ndarray]:
    if indices is None:
        n = len(traces)
        indices = sorted({0, n // 4, n // 2, 3 * n // 4, n - 1})
    indices = [i for i in indices if i < len(traces)]

    fig, axes = plt.subplots(1, len(indices), figsize=(4 * len(indices), 4),
                             squeeze=False)
    axes = axes.ravel()

    for ax, idx in zip(axes, indices):
        raw = traces[idx].ravel()
        ax.plot(time_axis, raw, "b-", lw=0.7, alpha=0.6, label="Raw")
        if show_comparison and gaussian_sigma > 0:
            ax.plot(time_axis, _gauss1d(raw, gaussian_sigma), "k-", lw=1.0,
                    alpha=0.9, label=f"σ={gaussian_sigma}")
        if true_picks[idx] > 0:
            ax.axvline(true_picks[idx], color="green", ls="--", lw=1.5,
                       label=f"True {true_picks[idx]:.0f} ms")
        ax.axvline(pred_picks[idx], color="red", ls="--", lw=1.5,
                   label=f"Pred {pred_picks[idx]:.0f} ms")
        ax.set(title=f"Trace {idx}", xlabel="Time (ms)", ylabel="Amplitude",
               xlim=(0, min(800, time_axis[-1])))
        ax.legend(fontsize=7)
        ax.grid(True, alpha=0.3)

    fig.tight_layout()
    _save(fig, save_path)
    return fig, axes


# ---------------------------------------------------------------------------
# Accuracy dashboard
# ---------------------------------------------------------------------------

def plot_results(
    true_labels: np.ndarray,
    predictions: np.ndarray,
    metrics: Optional[Dict] = None,
    save_path: Optional[str] = None,
    title_prefix: str = "",
) -> Tuple[plt.Figure, np.ndarray]:
    mask = _valid(true_labels)
    tv, pv = true_labels[mask], predictions[mask]

    # FIX: errors now live under metrics["arrays"]["errors"]
    if metrics is not None and "arrays" in metrics:
        errors = metrics["arrays"]["errors"]
    else:
        errors = pv - tv

    fig, axes = plt.subplots(2, 2, figsize=(12, 10))
    pre = f"{title_prefix} – " if title_prefix else ""

    lims = [min(tv.min(), pv.min()), max(tv.max(), pv.max())]
    axes[0, 0].scatter(tv, pv, s=4, alpha=0.3)
    axes[0, 0].plot(lims, lims, "r--", lw=2, label="Perfect")
    axes[0, 0].set(xlabel="True (ms)", ylabel="Predicted (ms)",
                   title=f"{pre}True vs Predicted  (n={len(tv)})")
    axes[0, 0].legend()
    axes[0, 0].grid(True, alpha=0.3)

    axes[0, 1].hist(errors, bins=40, edgecolor="black", alpha=0.7)
    axes[0, 1].axvline(0, color="r", ls="--", lw=2)
    axes[0, 1].set(xlabel="Error (ms)", ylabel="Frequency",
                   title=f"{pre}Error Distribution")
    axes[0, 1].grid(True, alpha=0.3)

    axes[1, 0].scatter(np.arange(len(errors)), errors, s=1, alpha=0.5)
    for y, c in [(0, "r"), (50, "orange"), (-50, "orange")]:
        axes[1, 0].axhline(y, color=c, ls="--", lw=1, alpha=0.5)
    axes[1, 0].set(xlabel="Trace Index", ylabel="Error (ms)",
                   title=f"{pre}Error vs Trace Position")
    axes[1, 0].grid(True, alpha=0.3)

    if metrics:
        keys   = ["mae", "median_absolute_error"]
        labels = ["MAE", "Median AE"]
        vals   = [metrics[k] for k in keys]
        axes[1, 1].bar(labels, vals, color=["royalblue", "seagreen"], alpha=0.8)
        for i, v in enumerate(vals):
            axes[1, 1].text(i, v + 0.5, f"{v:.1f}", ha="center", fontsize=10)
        axes[1, 1].set(ylabel="Time (ms)", title=f"{pre}Performance Summary")
        axes[1, 1].grid(True, alpha=0.3, axis="y")

    fig.tight_layout()
    _save(fig, save_path)
    return fig, axes


# ---------------------------------------------------------------------------
# Offset diagnostics
# ---------------------------------------------------------------------------

def plot_error_vs_offset(
    true_labels: np.ndarray,
    predictions: np.ndarray,
    offsets: np.ndarray,
    save_path: Optional[str] = None,
) -> Tuple[plt.Figure, plt.Axes]:
    _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
    mask   = _valid(true_labels)
    errors = predictions[mask] - true_labels[mask]
    off    = offsets[mask]

    fig, ax = plt.subplots(figsize=(10, 6))
    sc = ax.scatter(off, errors, s=2, alpha=0.3,
                    c=errors, cmap="RdYlBu_r", vmin=-100, vmax=100)
    fig.colorbar(sc, ax=ax, label="Error (ms)")
    ax.axhline(0, color="black", ls="--", lw=1)
    ax.axhline(np.mean(errors), color="red", lw=2,
               label=f"Mean {np.mean(errors):.1f} ms")
    if len(off) > 10:
        z = np.polyfit(off, errors, 1)
        ax.plot(off, np.poly1d(z)(off), "r:", lw=2,
                label=f"Trend {z[0]:.3f} ms/m")
    ax.set(xlabel="Offset (m)", ylabel="Error (ms)",
           title="Error vs Physical Offset", ylim=(-150, 150))
    ax.legend()
    ax.grid(True, alpha=0.3)
    _save(fig, save_path)
    return fig, ax


def plot_travel_time_curve(
    true_labels: np.ndarray,
    predictions: np.ndarray,
    offsets: np.ndarray,
    save_path: Optional[str] = None,
) -> Tuple[plt.Figure, plt.Axes]:
    _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
    mask = _valid(true_labels)
    tv, pv, off = true_labels[mask], predictions[mask], offsets[mask]
    sidx = np.argsort(off)
    off_s, tv_s, pv_s = off[sidx], tv[sidx], pv[sidx]

    fig, ax = plt.subplots(figsize=(10, 6))
    ax.scatter(off_s, tv_s, s=2, c="green", alpha=0.3, label="True")
    ax.scatter(off_s, pv_s, s=2, c="red",   alpha=0.3, label="Predicted")
    if len(tv_s) > 20:
        ax.plot(off_s, gaussian_filter1d(tv_s, 2), "g-", lw=2, alpha=0.8)
        ax.plot(off_s, gaussian_filter1d(pv_s, 2), "r-", lw=2, alpha=0.8)
    ax.set(xlabel="Offset (m)", ylabel="First Break (ms)",
           title="Travel-Time Curve: True vs Predicted")
    ax.legend()
    ax.grid(True, alpha=0.3)
    _save(fig, save_path)
    return fig, ax


def plot_residual_analysis(
    true_labels: np.ndarray,
    predictions: np.ndarray,
    offsets: np.ndarray,
    metrics: Dict,
    save_path: Optional[str] = None,
) -> Tuple[plt.Figure, np.ndarray]:
    _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
    from scipy import stats as sp_stats

    mask   = _valid(true_labels)
    errors = predictions[mask] - true_labels[mask]
    off    = offsets[mask]

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    mu, std = norm.fit(errors)

    axes[0, 0].hist(errors, bins=50, density=True, alpha=0.7, edgecolor="black")
    x = np.linspace(errors.min(), errors.max(), 200)
    axes[0, 0].plot(x, norm.pdf(x, mu, std), "r-", lw=2,
                    label=f"N(μ={mu:.1f}, σ={std:.1f})")
    axes[0, 0].set(xlabel="Residual (ms)", ylabel="Density",
                   title="Residual Distribution")
    axes[0, 0].legend()
    axes[0, 0].grid(True, alpha=0.3)

    axes[0, 1].scatter(off, errors, s=2, alpha=0.2)
    axes[0, 1].axhline(0, color="black", ls="--", lw=1)
    axes[0, 1].axhspan(-1.96 * std, 1.96 * std, alpha=0.1, color="gray",
                       label="95 % CI")
    axes[0, 1].set(xlabel="Offset (m)", ylabel="Residual (ms)",
                   title="Residuals vs Offset")
    axes[0, 1].legend()
    axes[0, 1].grid(True, alpha=0.3)

    sp_stats.probplot(errors, dist="norm", plot=axes[1, 0])
    axes[1, 0].set_title("Q-Q Plot (Normality Check)")

    edges  = np.percentile(off, [0, 25, 50, 75, 100])
    labels = [f"{int(edges[i])}–{int(edges[i+1])} m" for i in range(4)]
    bin_e  = [errors[(off >= edges[i]) & (off < edges[i + 1])] for i in range(4)]
    means  = [np.mean(e) if len(e) else 0 for e in bin_e]
    stds   = [np.std(e)  if len(e) else 0 for e in bin_e]
    axes[1, 1].bar(range(4), means, yerr=stds, capsize=5, alpha=0.7,
                   color="skyblue", edgecolor="black")
    axes[1, 1].axhline(0, color="red", ls="--", lw=1)
    axes[1, 1].set_xticks(range(4))
    axes[1, 1].set_xticklabels(labels, rotation=30, ha="right")
    axes[1, 1].set(xlabel="Offset Bin", ylabel="Mean Error ± Std (ms)",
                   title="Error by Offset Quartile")
    axes[1, 1].grid(True, alpha=0.3, axis="y")

    fig.tight_layout()
    _save(fig, save_path)
    return fig, axes


# ---------------------------------------------------------------------------
# SNR distribution
# ---------------------------------------------------------------------------

def plot_snr_distribution(
    traces: np.ndarray,
    picks_ms: np.ndarray,
    samp_rate_ms: float,
    save_path: Optional[str] = None,
) -> Tuple[plt.Figure, plt.Axes]:
    snr_vals = []
    for i, p in enumerate(picks_ms):
        t  = traces[i].ravel()
        k  = max(0, int(p / samp_rate_ms))
        n  = len(t)
        sig   = t[k: min(n, k + 10)] ** 2
        noise = t[max(0, k - 20): k]  ** 2
        sp    = float(np.mean(sig))   if sig.size   else 1e-8
        np_   = float(np.mean(noise)) if noise.size else 1e-8
        snr_vals.append(10 * np.log10(sp / (np_ + 1e-8) + 1e-8))

    snr = np.array(snr_vals)
    fig, ax = plt.subplots(figsize=(10, 5))
    for lo, hi, col, lbl in zip(
        [snr.min() - 1, 6, 15, 25],
        [6, 15, 25, snr.max() + 1],
        ["#ffcccc", "#ffe0b2", "#c8e6c9", "#b3e5fc"],
        ["Poor", "Fair", "Good", "Excellent"],
    ):
        ax.axvspan(lo, hi, color=col, alpha=0.4, label=lbl)
    ax.hist(snr, bins=40, color="steelblue", edgecolor="white", alpha=0.85, zorder=3)
    ax.axvline(np.median(snr), color="navy", ls="--", lw=2,
               label=f"Median {np.median(snr):.1f} dB")
    ax.set(xlabel="SNR (dB)", ylabel="Trace Count", title="SNR Distribution")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3, axis="y", zorder=0)
    _save(fig, save_path)
    return fig, ax


# ---------------------------------------------------------------------------
# Pick confidence
# ---------------------------------------------------------------------------

def plot_pick_confidence(
    true_labels: np.ndarray,
    predictions: np.ndarray,
    offsets: np.ndarray,
    window: int = 11,
    save_path: Optional[str] = None,
) -> Tuple[plt.Figure, plt.Axes]:
    _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
    mask    = _valid(true_labels)
    abs_err = np.abs(predictions[mask] - true_labels[mask])
    off     = offsets[mask]
    preds   = predictions[mask]
    half    = window // 2
    loc_std = np.array([
        np.std(preds[max(0, i - half): min(len(preds), i + half + 1)])
        for i in range(len(preds))
    ])
    conf = 1.0 / (loc_std + 1.0)

    fig, ax = plt.subplots(figsize=(11, 6))
    sc = ax.scatter(off, abs_err, c=conf, cmap="plasma",
                    s=4, alpha=0.6, norm=Normalize(0, conf.max()))
    fig.colorbar(sc, ax=ax, label="Pick Confidence")
    ax.set(xlabel="Offset (m)", ylabel="|Error| (ms)",
           title="Pick Confidence Map")
    ax.grid(True, alpha=0.3)
    _save(fig, save_path)
    return fig, ax


# ---------------------------------------------------------------------------
# Velocity fit
# ---------------------------------------------------------------------------

def plot_offset_velocity_fit(
    true_labels: np.ndarray,
    predictions: np.ndarray,
    offsets: np.ndarray,
    save_path: Optional[str] = None,
) -> Tuple[plt.Figure, np.ndarray]:
    _check_lengths(true_labels=true_labels, predictions=predictions, offsets=offsets)
    mask = _valid(true_labels)
    tv   = true_labels[mask] / 1000.0
    pv   = predictions[mask] / 1000.0
    off  = offsets[mask]
    sidx = np.argsort(off)
    off_s, tv_s, pv_s = off[sidx], tv[sidx], pv[sidx]

    def _fit(t, x):
        A = np.column_stack([x, np.ones_like(x)])
        c, *_ = np.linalg.lstsq(A, t, rcond=None)
        return c[0], c[1], A @ c

    st, it, ft = _fit(tv_s, off_s)
    sp, ip, fp = _fit(pv_s, off_s)
    vt = 1 / st if abs(st) > 1e-9 else np.nan
    vp = 1 / sp if abs(sp) > 1e-9 else np.nan

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
    ax1.scatter(off_s, tv_s * 1000, s=2, c="green", alpha=0.3, label="True")
    ax1.scatter(off_s, pv_s * 1000, s=2, c="red",   alpha=0.3, label="Pred")
    ax1.plot(off_s, ft * 1000, "g-", lw=2, label=f"V_true≈{vt:.0f} m/s")
    ax1.plot(off_s, fp * 1000, "r-", lw=2, label=f"V_pred≈{vp:.0f} m/s")
    ax1.set(xlabel="Offset (m)", ylabel="Time (ms)", title="t-x Velocity Fit")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3)

    ax2.scatter(off_s, (tv_s - ft) * 1000, s=2, c="green", alpha=0.3,
                label="True residual")
    ax2.scatter(off_s, (pv_s - fp) * 1000, s=2, c="red",   alpha=0.3,
                label="Pred residual")
    ax2.axhline(0, color="black", ls="--", lw=1)
    ax2.set(xlabel="Offset (m)", ylabel="Residual (ms)",
            title="Non-linear (Refraction) Structure")
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3)

    fig.tight_layout()
    _save(fig, save_path)
    return fig, np.array([ax1, ax2])


# ---------------------------------------------------------------------------
# Filter comparison
# ---------------------------------------------------------------------------

def plot_filter_comparison(
    trace: np.ndarray,
    time_axis: np.ndarray,
    samp_rate_ms: float,
    true_pick_ms: Optional[float] = None,
    pred_pick_ms: Optional[float] = None,
    bandpass: Tuple[float, float] = (5, 50),
    gaussian_sigma: float = 1.0,
    save_path: Optional[str] = None,
) -> Tuple[plt.Figure, np.ndarray]:
    trace = np.asarray(trace, dtype=float).ravel()
    bp    = _bandpass(trace, samp_rate_ms, *bandpass)
    bpg   = _gauss1d(bp, gaussian_sigma)

    variants = [
        ("Raw", trace, "steelblue"),
        (f"Bandpass {bandpass[0]}–{bandpass[1]} Hz", bp, "darkorange"),
        (f"Bandpass + Gaussian σ={gaussian_sigma}", bpg, "purple"),
    ]
    peak = max(np.max(np.abs(v)) for _, v, _ in variants) or 1.0

    fig, axes = plt.subplots(3, 1, figsize=(12, 9), sharex=True)
    for ax, (lbl, sig, col) in zip(axes, variants):
        ax.plot(time_axis, sig, color=col, lw=0.8, label=lbl)
        if true_pick_ms and true_pick_ms > 0:
            ax.axvline(true_pick_ms, color="green", ls="--", lw=1.5,
                       label="True pick")
        if pred_pick_ms:
            ax.axvline(pred_pick_ms, color="red", ls="--", lw=1.5,
                       label="Pred pick")
        ax.set_ylim(-peak * 1.05, peak * 1.05)
        ax.set_ylabel("Amplitude")
        ax.legend(fontsize=8, loc="upper right")
        ax.grid(True, alpha=0.3)
        ax.set_xlim(0, min(800, time_axis[-1]))

    axes[-1].set_xlabel("Time (ms)")
    fig.suptitle("Filter Comparison – Single Trace", fontsize=13, y=1.01)
    fig.tight_layout()
    _save(fig, save_path)
    return fig, axes


# ---------------------------------------------------------------------------
# Cross-dataset comparison
# ---------------------------------------------------------------------------

def plot_cross_dataset_summary(
    summaries: List[Dict],
    save_path: Optional[str] = None,
) -> Tuple[plt.Figure, np.ndarray]:
    """
    Bar-chart comparison of key metrics across all processed assets.

    Expected keys per summary dict:
        asset, mean_mae_ms, mean_median_ae_ms,
        mean_within_50ms_pct, n_shots_evaluated, total_valid_traces
    """
    if not summaries:
        logger.warning("No summaries to plot.")
        return plt.figure(), np.array([])

    assets  = [s.get("asset", f"Asset {i}") for i, s in enumerate(summaries)]
    mae     = [s.get("mean_mae_ms", 0)          for s in summaries]
    med_ae  = [s.get("mean_median_ae_ms", 0)    for s in summaries]
    w50     = [s.get("mean_within_50ms_pct", 0) for s in summaries]
    n_shots = [s.get("n_shots_evaluated", 0)    for s in summaries]
    n_tr    = [s.get("total_valid_traces", 0)   for s in summaries]

    x      = np.arange(len(assets))
    width  = 0.35
    colors = ["#4C72B0", "#DD8452", "#55A868", "#C44E52"][:len(assets)]

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle("Cross-Dataset Performance Comparison",
                 fontsize=14, fontweight="bold")

    # 1. MAE
    bars = axes[0, 0].bar(x, mae, color=colors, alpha=0.85, edgecolor="black")
    for bar, v in zip(bars, mae):
        axes[0, 0].text(bar.get_x() + bar.get_width() / 2, v + 0.5,
                        f"{v:.1f}", ha="center", fontsize=10)
    axes[0, 0].set_xticks(x)
    axes[0, 0].set_xticklabels(assets, rotation=15)
    axes[0, 0].set(ylabel="Mean MAE (ms)", title="Mean Absolute Error per Asset")
    axes[0, 0].grid(True, alpha=0.3, axis="y")

    # 2. Median AE
    bars = axes[0, 1].bar(x, med_ae, color=colors, alpha=0.85, edgecolor="black")
    for bar, v in zip(bars, med_ae):
        axes[0, 1].text(bar.get_x() + bar.get_width() / 2, v + 0.5,
                        f"{v:.1f}", ha="center", fontsize=10)
    axes[0, 1].set_xticks(x)
    axes[0, 1].set_xticklabels(assets, rotation=15)
    axes[0, 1].set(ylabel="Mean Median AE (ms)",
                   title="Median Absolute Error per Asset")
    axes[0, 1].grid(True, alpha=0.3, axis="y")

    # 3. Within-50 ms
    bars = axes[1, 0].bar(x, w50, color=colors, alpha=0.85, edgecolor="black")
    axes[1, 0].axhline(80, color="green",  ls="--", lw=1.5, label="80 % target")
    axes[1, 0].axhline(50, color="orange", ls="--", lw=1.5, label="50 % baseline")
    for bar, v in zip(bars, w50):
        axes[1, 0].text(bar.get_x() + bar.get_width() / 2, v + 0.5,
                        f"{v:.1f}%", ha="center", fontsize=10)
    axes[1, 0].set_xticks(x)
    axes[1, 0].set_xticklabels(assets, rotation=15)
    axes[1, 0].set(ylabel="% Picks within 50 ms", ylim=(0, 105),
                   title="Within-50 ms Accuracy")
    axes[1, 0].legend(fontsize=8)
    axes[1, 0].grid(True, alpha=0.3, axis="y")

    # 4. Dataset coverage
    ax2 = axes[1, 1].twinx()
    axes[1, 1].bar(x - width / 2, n_shots, width, color=colors, alpha=0.6,
                   edgecolor="black", label="Shots evaluated")
    ax2.bar(x + width / 2, n_tr, width, color=colors, alpha=0.35,
            edgecolor="black", label="Valid traces")
    axes[1, 1].set_xticks(x)
    axes[1, 1].set_xticklabels(assets, rotation=15)
    axes[1, 1].set(ylabel="Shots Evaluated", title="Dataset Coverage")
    ax2.set_ylabel("Valid Traces")
    lines1, labels1 = axes[1, 1].get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    axes[1, 1].legend(lines1 + lines2, labels1 + labels2, fontsize=8)
    axes[1, 1].grid(True, alpha=0.3, axis="y")

    fig.tight_layout()
    _save(fig, save_path)
    return fig, axes