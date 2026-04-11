# """src – First Break Picking package."""
# from src.data_loader import (
#     load_seismic_data, find_best_shot, get_shot_data,
#     compute_offsets, iterate_shots,
# )
# from src.picker import FirstBreakPicker, PickerConfig
# from src.utils import (
#     calculate_metrics, remove_outliers, save_metrics,
#     estimate_snr, bandpass_filter,
#     summarise_dataset_metrics, save_cross_dataset_summary,
# )
# from src.visualize import (
#     plot_seismic_section, plot_results, plot_trace_examples,
#     plot_error_vs_offset, plot_travel_time_curve, plot_residual_analysis,
#     plot_snr_distribution, plot_pick_confidence,
#     plot_offset_velocity_fit, plot_filter_comparison,
#     plot_cross_dataset_summary,
# )

# __all__ = [
#     "load_seismic_data", "find_best_shot", "get_shot_data",
#     "compute_offsets", "iterate_shots",
#     "FirstBreakPicker", "PickerConfig",
#     "calculate_metrics", "remove_outliers", "save_metrics",
#     "estimate_snr", "bandpass_filter",
#     "summarise_dataset_metrics", "save_cross_dataset_summary",
#     "plot_seismic_section", "plot_results", "plot_trace_examples",
#     "plot_error_vs_offset", "plot_travel_time_curve", "plot_residual_analysis",
#     "plot_snr_distribution", "plot_pick_confidence",
#     "plot_offset_velocity_fit", "plot_filter_comparison",
#     "plot_cross_dataset_summary",
# ]



"""src – First Break Picking package."""
from src.data_loader import (
    load_seismic_data,
    find_best_shot,
    get_shot_data,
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
    bandpass_filter,
    create_time_axis,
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

__all__ = [
    # data_loader
    "load_seismic_data", "find_best_shot", "get_shot_data",
    "collect_tuning_shots", "compute_offsets", "iterate_shots",
    # picker
    "FirstBreakPicker", "PickerConfig",
    # utils
    "calculate_metrics", "remove_outliers", "save_metrics",
    "estimate_snr", "bandpass_filter", "create_time_axis",
    "summarise_dataset_metrics", "save_cross_dataset_summary",
    # visualize
    "plot_seismic_section", "plot_results", "plot_trace_examples",
    "plot_error_vs_offset", "plot_travel_time_curve", "plot_residual_analysis",
    "plot_snr_distribution", "plot_pick_confidence",
    "plot_offset_velocity_fit", "plot_filter_comparison",
    "plot_cross_dataset_summary",
]