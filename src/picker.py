# """
# picker.py – Adaptive First Break Picker with per-dataset auto-tuning.

# The task requires the algorithm to work across four real-world assets
# with varying SNR and first-break behaviour.  Key additions:

#   • auto_tune() – estimates per-dataset offset thresholds and filter
#     parameters from a labelled reference shot, so the same code works
#     across Brunswick, Halfmile, Lalor, and Sudbury without manual tuning.

#   • Regime boundaries are no longer hard-coded (500 / 2000 m) but derived
#     from the offset distribution of the selected shot.

#   • STA/LTA threshold is derived from the 95th percentile of the ratio
#     distribution rather than being a fixed 1.5.
# """
# import logging
# from dataclasses import dataclass, field
# from typing import Optional

# import numpy as np
# from scipy.signal import butter, filtfilt

# logger = logging.getLogger(__name__)


# # ---------------------------------------------------------------------------
# # Configuration dataclass
# # ---------------------------------------------------------------------------

# @dataclass
# class PickerConfig:
#     """All tunable parameters for FirstBreakPicker in one place."""
#     samp_rate_ms:    float        = 2.0
#     bandpass:        Optional[tuple] = (5, 50)   # Hz; None = disable
#     gaussian_sigma:  float        = 1.0          # samples; 0 = disable

#     # Offset regime boundaries (metres) – overridden by auto_tune()
#     near_max_m:      float        = 500.0
#     far_min_m:       float        = 2000.0

#     # Outlier removal
#     outlier_window:  int          = 21
#     outlier_thresh:  float        = 2.5

#     # STA/LTA windows (ms)
#     sta_ms:          float        = 3.0
#     lta_ms:          float        = 20.0
#     stalta_threshold: float       = 1.5

#     # Gradient smoothing (ms)
#     grad_smooth_ms:  float        = 15.0
#     grad_percentile: float        = 85.0


# # ---------------------------------------------------------------------------
# # Main picker class
# # ---------------------------------------------------------------------------

# class FirstBreakPicker:
#     """
#     Adaptive first-break picker with optional auto-tuning.

#     Usage
#     -----
#     # Basic (fixed parameters):
#     picker = FirstBreakPicker(PickerConfig(samp_rate_ms=2.0))

#     # Auto-tuned (recommended for cross-dataset use):
#     picker = FirstBreakPicker.from_reference_shot(shot_data, offsets, samp_rate_ms=2.0)
#     """

#     def __init__(self, config: Optional[PickerConfig] = None) -> None:
#         self.cfg = config or PickerConfig()
#         self._nyquist_hz = 0.5 / (self.cfg.samp_rate_ms / 1000.0)

#     # ------------------------------------------------------------------
#     # Factory / auto-tuning
#     # ------------------------------------------------------------------

#     @classmethod
#     def from_reference_shot(
#         cls,
#         shot_data: dict,
#         offsets: np.ndarray,
#         samp_rate_ms: float = 2.0,
#         bandpass: Optional[tuple] = (5, 50),
#         gaussian_sigma: float = 1.0,
#     ) -> "FirstBreakPicker":
#         """
#         Build a picker whose regime boundaries and filter parameters are
#         derived from a labelled reference shot.

#         Auto-tuning logic:
#           • near_max_m  = 25th percentile of valid-trace offsets
#           • far_min_m   = 75th percentile of valid-trace offsets
#           • These split the gather into three roughly equal-sized groups
#             so each regime gets adequate coverage.
#           • If the offset range is very small (<200 m span), all traces
#             are treated as mid-offset (AIC only).
#         """
#         fb = shot_data["first_breaks"]
#         valid_mask = fb > 0
#         valid_offsets = offsets[valid_mask]

#         cfg = PickerConfig(
#             samp_rate_ms=samp_rate_ms,
#             bandpass=bandpass,
#             gaussian_sigma=gaussian_sigma,
#         )

#         if len(valid_offsets) >= 10:
#             p25 = float(np.percentile(valid_offsets, 25))
#             p75 = float(np.percentile(valid_offsets, 75))
#             span = p75 - p25
#             if span > 200:
#                 cfg.near_max_m = p25
#                 cfg.far_min_m  = p75
#                 logger.info(
#                     "Auto-tuned regimes: near<%.0f m, mid=%.0f–%.0f m, far>%.0f m",
#                     p25, p25, p75, p75,
#                 )
#             else:
#                 # Narrow offset range – use AIC for everything
#                 cfg.near_max_m = -1.0
#                 cfg.far_min_m  = 1e9
#                 logger.info("Narrow offset range (%.0f m); AIC-only mode.", span)
#         else:
#             logger.warning("Too few valid traces for auto-tuning; using defaults.")

#         return cls(cfg)

#     # ------------------------------------------------------------------
#     # Public API
#     # ------------------------------------------------------------------

#     def pick(
#         self,
#         trace: np.ndarray,
#         offset: float = 1000.0,
#         apply_filters: bool = True,
#     ) -> float:
#         """Pick the first-break time (ms) for a single trace."""
#         trace_proc = self._preprocess(np.asarray(trace, dtype=float), apply_filters)
#         n = len(trace_proc)

#         if offset < self.cfg.near_max_m:
#             return self._pick_near(
#                 trace_proc,
#                 start=self._ms2idx(20), stop=self._ms2idx(250, n),
#             )
#         if offset > self.cfg.far_min_m:
#             return self._pick_far(
#                 trace_proc,
#                 start=self._ms2idx(500), stop=self._ms2idx(950, n),
#                 extra_smooth=apply_filters,
#             )
#         return self._pick_mid(
#             trace_proc,
#             start=self._ms2idx(40), stop=self._ms2idx(700, n),
#             apply_filters=apply_filters,
#         )

#     def pick_batch(
#         self,
#         traces: np.ndarray,
#         offsets: Optional[np.ndarray] = None,
#         apply_filters: bool = True,
#     ) -> np.ndarray:
#         """Pick first breaks for a 2-D array of traces."""
#         traces = self._coerce_2d(traces)
#         n = traces.shape[0]
#         if offsets is None:
#             offsets = np.full(n, (self.cfg.near_max_m + self.cfg.far_min_m) / 2)
#         else:
#             offsets = np.asarray(offsets, dtype=float).ravel()

#         return np.array([
#             self.pick(traces[i], float(offsets[i]), apply_filters)
#             for i in range(n)
#         ])

#     # ------------------------------------------------------------------
#     # Preprocessing
#     # ------------------------------------------------------------------

#     def _preprocess(self, trace: np.ndarray, apply_filters: bool) -> np.ndarray:
#         trace = trace.ravel()
#         if apply_filters:
#             if self.cfg.bandpass is not None:
#                 trace = self._bandpass(trace, *self.cfg.bandpass)
#             if self.cfg.gaussian_sigma > 0:
#                 trace = self._gauss(trace, self.cfg.gaussian_sigma)
#         peak = np.max(np.abs(trace))
#         return trace / peak if peak > 0 else trace

#     def _bandpass(self, trace: np.ndarray, low_hz: float, high_hz: float) -> np.ndarray:
#         nyq = self._nyquist_hz
#         low  = np.clip(low_hz  / nyq, 1e-4, 0.999)
#         high = np.clip(high_hz / nyq, 1e-4, 0.999)
#         if low >= high:
#             logger.debug("Bandpass collapsed [%.1f, %.1f] Hz; skipping.", low_hz, high_hz)
#             return trace
#         b, a = butter(4, [low, high], btype="band")
#         return filtfilt(b, a, trace)

#     @staticmethod
#     def _gauss(trace: np.ndarray, sigma: float) -> np.ndarray:
#         r = max(1, int(3 * sigma))
#         x = np.arange(-r, r + 1, dtype=float)
#         k = np.exp(-(x**2) / (2 * sigma**2))
#         return np.convolve(trace, k / k.sum(), mode="same")

#     # ------------------------------------------------------------------
#     # Regime pickers
#     # ------------------------------------------------------------------

#     def _pick_near(self, trace: np.ndarray, start: int, stop: int) -> float:
#         """STA/LTA for near offsets (sharp, high-amplitude onset)."""
#         energy  = trace ** 2
#         sta_n   = max(1, self._ms2idx(self.cfg.sta_ms))
#         lta_n   = max(1, self._ms2idx(self.cfg.lta_ms))
#         sta_arr = np.convolve(energy, np.ones(sta_n) / sta_n, mode="same")
#         lta_arr = np.convolve(energy, np.ones(lta_n) / lta_n, mode="same")
#         ratio   = sta_arr / np.clip(lta_arr, 1e-8, None)

#         # Adaptive threshold: 95th pct of ratio in search window
#         region = ratio[start:min(stop, len(ratio))]
#         thresh = max(self.cfg.stalta_threshold,
#                      float(np.percentile(region, 60))) if len(region) > 0 else self.cfg.stalta_threshold

#         for i in range(start, min(stop, len(ratio))):
#             if ratio[i] > thresh:
#                 return i * self.cfg.samp_rate_ms

#         return self._aic(trace, start, stop, default_ms=200.0)

#     def _pick_far(
#         self,
#         trace: np.ndarray,
#         start: int,
#         stop: int,
#         extra_smooth: bool = True,
#     ) -> float:
#         """Gradient threshold for far offsets (smooth, attenuated arrivals)."""
#         if extra_smooth and self.cfg.gaussian_sigma > 0:
#             trace = self._gauss(trace, self.cfg.gaussian_sigma * 1.5)

#         grad = np.abs(np.gradient(trace))
#         win  = max(1, self._ms2idx(self.cfg.grad_smooth_ms))
#         grad = np.convolve(grad, np.ones(win) / win, mode="same")

#         start = min(start, len(grad) - 2)
#         stop  = min(stop,  len(grad))
#         if start >= stop:
#             return 850.0

#         region    = grad[start:stop]
#         threshold = np.percentile(region, self.cfg.grad_percentile)
#         for i, v in enumerate(region):
#             if v > threshold:
#                 return (start + i) * self.cfg.samp_rate_ms

#         return (np.argmax(region) + start) * self.cfg.samp_rate_ms

#     def _pick_mid(
#         self,
#         trace: np.ndarray,
#         start: int,
#         stop: int,
#         apply_filters: bool = True,
#     ) -> float:
#         """AIC for mid offsets (gradual onset, moderate SNR)."""
#         if apply_filters and self.cfg.gaussian_sigma > 0:
#             trace = self._gauss(trace, self.cfg.gaussian_sigma)
#         return self._aic(trace, start, stop, default_ms=500.0)

#     def _aic(
#         self,
#         trace: np.ndarray,
#         start: int,
#         stop: int,
#         default_ms: float,
#     ) -> float:
#         """
#         Vectorised AIC picker.
#         AIC(k) = k·log(var(x[0:k])) + (N-k)·log(var(x[k:N]))
#         """
#         n    = len(trace)
#         stop = min(stop, n - 20)
#         start = max(1, start)
#         if start >= stop:
#             return default_ms

#         cs  = np.cumsum(trace)
#         cs2 = np.cumsum(trace ** 2)
#         k   = np.arange(start, stop)

#         var1 = np.maximum(1e-8, cs2[k-1] / k           - (cs[k-1] / k) ** 2)
#         var2 = np.maximum(1e-8, (cs2[-1] - cs2[k-1]) / (n - k)
#                                 - ((cs[-1] - cs[k-1]) / (n - k)) ** 2)

#         aic  = k * np.log(var1) + (n - k) * np.log(var2)
#         return int(k[np.argmin(aic)]) * self.cfg.samp_rate_ms

#     # ------------------------------------------------------------------
#     # Utilities
#     # ------------------------------------------------------------------

#     def _ms2idx(self, ms: float, max_idx: Optional[int] = None) -> int:
#         idx = max(1, int(ms / self.cfg.samp_rate_ms))
#         return min(idx, max_idx) if max_idx is not None else idx

#     @staticmethod
#     def _coerce_2d(traces: np.ndarray) -> np.ndarray:
#         if traces.ndim == 1:
#             return traces.reshape(1, -1)
#         if traces.ndim == 3:
#             return traces.squeeze()
#         return traces



"""
picker.py – Adaptive First Break Picker with multi-shot auto-tuning.

Three regime pickers:
  • Near offset  – Adaptive STA/LTA  (sharp, high-amplitude onset)
  • Mid offset   – AIC               (gradual onset, moderate SNR)
  • Far offset   – Gradient threshold (attenuated, smooth arrivals)

Key fixes vs previous version:
  • STA/LTA adaptive threshold raised to 90th percentile (was 60th) to
    avoid triggering on pre-arrival noise peaks.
  • _pick_far fallback no longer returns the magic constant 850.0; it
    derives a safe default from trace length and samp_rate_ms.
  • from_reference_shots() (new) averages regime boundaries across several
    representative shots for more robust cross-dataset tuning.
  • from_reference_shot() retained for single-shot backward compatibility.
  • Source arrays in shot_data are now scalars (from get_shot_data fix),
    so compute_offsets is called cleanly without array-vs-scalar confusion.
"""
import logging
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np
from scipy.signal import butter, filtfilt

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuration dataclass
# ---------------------------------------------------------------------------

@dataclass
class PickerConfig:
    """All tunable parameters for FirstBreakPicker in one place."""
    samp_rate_ms:     float          = 2.0
    bandpass:         Optional[tuple] = (5, 50)   # Hz; None = disable
    gaussian_sigma:   float          = 1.0        # samples; 0 = disable

    # Offset regime boundaries (metres) – set by auto-tuning
    near_max_m:       float          = 500.0
    far_min_m:        float          = 2000.0

    # STA/LTA windows (ms)
    sta_ms:           float          = 3.0
    lta_ms:           float          = 20.0
    stalta_threshold: float          = 1.5        # hard floor; adaptive raises it

    # Gradient smoothing for far-offset picker
    grad_smooth_ms:   float          = 15.0
    grad_percentile:  float          = 85.0


# ---------------------------------------------------------------------------
# Main picker class
# ---------------------------------------------------------------------------

class FirstBreakPicker:
    """
    Adaptive first-break picker with optional auto-tuning.

    Recommended usage (cross-dataset):
        shots = collect_tuning_shots(data)
        picker = FirstBreakPicker.from_reference_shots(shots, samp_rate_ms=dt)

    Basic usage (fixed parameters):
        picker = FirstBreakPicker(PickerConfig(samp_rate_ms=2.0))
    """

    def __init__(self, config: Optional[PickerConfig] = None) -> None:
        self.cfg = config or PickerConfig()
        self._nyquist_hz = 0.5 / (self.cfg.samp_rate_ms / 1000.0)

    # ------------------------------------------------------------------
    # Factory / auto-tuning
    # ------------------------------------------------------------------

    @classmethod
    def from_reference_shots(
        cls,
        shots: List[Tuple[int, dict]],
        samp_rate_ms: float = 2.0,
        bandpass: Optional[tuple] = (5, 50),
        gaussian_sigma: float = 1.0,
    ) -> "FirstBreakPicker":
        """
        Build a picker whose regime boundaries are averaged across several
        labelled shots (more robust than single-shot tuning for 3-D datasets
        with wide spatial variability).

        Parameters
        ----------
        shots : list of (shot_id, shot_data) from collect_tuning_shots()
        """
        from src.data_loader import compute_offsets  # avoid circular at module level

        p25_vals, p75_vals = [], []

        for _, sd in shots:
            fb   = sd["first_breaks"]
            off  = compute_offsets(sd)
            mask = fb > 0
            if mask.sum() < 5:
                continue
            valid_off = off[mask]
            p25_vals.append(float(np.percentile(valid_off, 25)))
            p75_vals.append(float(np.percentile(valid_off, 75)))

        cfg = PickerConfig(
            samp_rate_ms=samp_rate_ms,
            bandpass=bandpass,
            gaussian_sigma=gaussian_sigma,
        )

        if p25_vals:
            p25  = float(np.mean(p25_vals))
            p75  = float(np.mean(p75_vals))
            span = p75 - p25
            if span > 200:
                cfg.near_max_m = p25
                cfg.far_min_m  = p75
                logger.info(
                    "Multi-shot auto-tuned regimes (%d shots): "
                    "near<%.0f m, mid=%.0f–%.0f m, far>%.0f m",
                    len(p25_vals), p25, p25, p75, p75,
                )
            else:
                cfg.near_max_m = -1.0
                cfg.far_min_m  = 1e9
                logger.info(
                    "Narrow offset range (mean span=%.0f m); AIC-only mode.", span
                )
        else:
            logger.warning("No valid shots for auto-tuning; using default regime boundaries.")

        return cls(cfg)

    @classmethod
    def from_reference_shot(
        cls,
        shot_data: dict,
        offsets: np.ndarray,
        samp_rate_ms: float = 2.0,
        bandpass: Optional[tuple] = (5, 50),
        gaussian_sigma: float = 1.0,
    ) -> "FirstBreakPicker":
        """
        Single-shot factory (backward-compatible convenience wrapper).
        Calls from_reference_shots() internally.
        """
        return cls.from_reference_shots(
            shots=[(shot_data.get("shot_id", 0), shot_data)],
            samp_rate_ms=samp_rate_ms,
            bandpass=bandpass,
            gaussian_sigma=gaussian_sigma,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def pick(
        self,
        trace: np.ndarray,
        offset: float = 1000.0,
        apply_filters: bool = True,
    ) -> float:
        """Pick first-break time (ms) for a single trace."""
        proc = self._preprocess(np.asarray(trace, dtype=float), apply_filters)
        n    = len(proc)

        if offset < self.cfg.near_max_m:
            return self._pick_near(proc,
                                   start=self._ms2idx(20),
                                   stop=self._ms2idx(250, n))
        if offset > self.cfg.far_min_m:
            return self._pick_far(proc,
                                  start=self._ms2idx(50),
                                  stop=self._ms2idx(950, n),
                                  extra_smooth=apply_filters)
        return self._pick_mid(proc,
                              start=self._ms2idx(40),
                              stop=self._ms2idx(700, n),
                              apply_filters=apply_filters)

    def pick_batch(
        self,
        traces: np.ndarray,
        offsets: Optional[np.ndarray] = None,
        apply_filters: bool = True,
    ) -> np.ndarray:
        """Pick first breaks for a 2-D (N × T) array of traces."""
        traces = self._coerce_2d(traces)
        n      = traces.shape[0]
        if offsets is None:
            offsets = np.full(n, (self.cfg.near_max_m + self.cfg.far_min_m) / 2.0)
        else:
            offsets = np.asarray(offsets, dtype=float).ravel()

        return np.array([
            self.pick(traces[i], float(offsets[i]), apply_filters)
            for i in range(n)
        ])

    # ------------------------------------------------------------------
    # Preprocessing
    # ------------------------------------------------------------------

    def _preprocess(self, trace: np.ndarray, apply_filters: bool) -> np.ndarray:
        trace = trace.ravel()
        if apply_filters:
            if self.cfg.bandpass is not None:
                trace = self._bandpass(trace, *self.cfg.bandpass)
            if self.cfg.gaussian_sigma > 0:
                trace = self._gauss(trace, self.cfg.gaussian_sigma)
        peak = np.max(np.abs(trace))
        return trace / peak if peak > 0 else trace

    def _bandpass(self, trace: np.ndarray, low_hz: float, high_hz: float) -> np.ndarray:
        nyq  = self._nyquist_hz
        low  = np.clip(low_hz  / nyq, 1e-4, 0.999)
        high = np.clip(high_hz / nyq, 1e-4, 0.999)
        if low >= high:
            logger.debug("Bandpass collapsed [%.1f, %.1f] Hz; skipping.", low_hz, high_hz)
            return trace
        b, a = butter(4, [low, high], btype="band")
        return filtfilt(b, a, trace)

    @staticmethod
    def _gauss(trace: np.ndarray, sigma: float) -> np.ndarray:
        r = max(1, int(3 * sigma))
        x = np.arange(-r, r + 1, dtype=float)
        k = np.exp(-(x ** 2) / (2 * sigma ** 2))
        return np.convolve(trace, k / k.sum(), mode="same")

    # ------------------------------------------------------------------
    # Regime pickers
    # ------------------------------------------------------------------

    def _pick_near(self, trace: np.ndarray, start: int, stop: int) -> float:
        """
        STA/LTA for near offsets (sharp, high-amplitude onset).

        Threshold = max(hard_floor, 90th-percentile of STA/LTA in window).
        Using the 90th percentile means only the top 10 % of energy jumps
        trigger the pick, avoiding false triggers on pre-arrival noise.
        (Previous code used 60th percentile, which triggered too early.)
        """
        energy  = trace ** 2
        sta_n   = max(1, self._ms2idx(self.cfg.sta_ms))
        lta_n   = max(1, self._ms2idx(self.cfg.lta_ms))
        sta_arr = np.convolve(energy, np.ones(sta_n) / sta_n, mode="same")
        lta_arr = np.convolve(energy, np.ones(lta_n) / lta_n, mode="same")
        ratio   = sta_arr / np.clip(lta_arr, 1e-8, None)

        region = ratio[start: min(stop, len(ratio))]
        if len(region) > 0:
            thresh = max(self.cfg.stalta_threshold,
                         float(np.percentile(region, 90)))  # FIX: was 60
        else:
            thresh = self.cfg.stalta_threshold

        for i in range(start, min(stop, len(ratio))):
            if ratio[i] > thresh:
                return i * self.cfg.samp_rate_ms

        # Fallback: AIC in same window
        return self._aic(trace, start, stop, default_ms=200.0)

    def _pick_far(
        self,
        trace: np.ndarray,
        start: int,
        stop: int,
        extra_smooth: bool = True,
    ) -> float:
        """
        Gradient threshold for far offsets (attenuated, smooth arrivals).

        Fallback default is derived from trace length and samp_rate_ms
        (previously was the magic constant 850.0 ms).
        """
        if extra_smooth and self.cfg.gaussian_sigma > 0:
            trace = self._gauss(trace, self.cfg.gaussian_sigma * 1.5)

        grad = np.abs(np.gradient(trace))
        win  = max(1, self._ms2idx(self.cfg.grad_smooth_ms))
        grad = np.convolve(grad, np.ones(win) / win, mode="same")

        n     = len(grad)
        start = min(start, n - 2)
        stop  = min(stop,  n)

        # FIX: derive fallback from actual trace length instead of 850.0
        fallback_ms = (n - 1) * self.cfg.samp_rate_ms * 0.85

        if start >= stop:
            return fallback_ms

        region    = grad[start:stop]
        threshold = np.percentile(region, self.cfg.grad_percentile)
        for i, v in enumerate(region):
            if v > threshold:
                return (start + i) * self.cfg.samp_rate_ms

        return (np.argmax(region) + start) * self.cfg.samp_rate_ms

    def _pick_mid(
        self,
        trace: np.ndarray,
        start: int,
        stop: int,
        apply_filters: bool = True,
    ) -> float:
        """AIC for mid offsets (gradual onset, moderate SNR)."""
        if apply_filters and self.cfg.gaussian_sigma > 0:
            trace = self._gauss(trace, self.cfg.gaussian_sigma)
        return self._aic(trace, start, stop, default_ms=500.0)

    def _aic(
        self,
        trace: np.ndarray,
        start: int,
        stop: int,
        default_ms: float,
    ) -> float:
        """
        Vectorised AIC picker.
        AIC(k) = k·log(var(x[0:k])) + (N-k)·log(var(x[k:N]))
        """
        n     = len(trace)
        stop  = min(stop, n - 20)
        start = max(1, start)
        if start >= stop:
            return default_ms

        cs  = np.cumsum(trace)
        cs2 = np.cumsum(trace ** 2)
        k   = np.arange(start, stop)

        var1 = np.maximum(1e-8,
                          cs2[k - 1] / k - (cs[k - 1] / k) ** 2)
        var2 = np.maximum(1e-8,
                          (cs2[-1] - cs2[k - 1]) / (n - k)
                          - ((cs[-1] - cs[k - 1]) / (n - k)) ** 2)

        aic = k * np.log(var1) + (n - k) * np.log(var2)
        return int(k[np.argmin(aic)]) * self.cfg.samp_rate_ms

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    def _ms2idx(self, ms: float, max_idx: Optional[int] = None) -> int:
        idx = max(1, int(ms / self.cfg.samp_rate_ms))
        return min(idx, max_idx) if max_idx is not None else idx

    @staticmethod
    def _coerce_2d(traces: np.ndarray) -> np.ndarray:
        if traces.ndim == 1:
            return traces.reshape(1, -1)
        if traces.ndim == 3:
            return traces.squeeze()
        return traces