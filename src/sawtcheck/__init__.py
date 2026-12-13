"""SawtCheck — quality gates for dubbed video."""

from .core import (
    NumberReport,
    SilenceReport,
    analyze_silence,
    audit_numbers,
    compare_media,
)

__version__ = "0.1.0"

__all__ = [
    "NumberReport",
    "SilenceReport",
    "analyze_silence",
    "audit_numbers",
    "compare_media",
    "__version__",
]
