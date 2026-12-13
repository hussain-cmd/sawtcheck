"""Core analysis for SawtCheck: dubbing quality gates.

The checks mirror a production rule learned the hard way while dubbing
long educational videos into Arabic: a translated line that is much
shorter than the original speech window leaves long, obvious silence
while the lecturer is still talking. SawtCheck measures that directly
instead of relying on spot-listening.

Two gates are implemented:

1. Silence gate -- no dubbed silence longer than ``max_gap`` seconds may
   fall inside a stretch where the original is speaking. Silence that
   matches a genuine pause in the original is exempt.
2. Fill gate -- across windows of original speech, the median share of
   the window actually covered by dubbed speech must reach ``min_fill``.

A third, text-level check audits numbers: every digit-form number in the
source transcript (prices, percentages, times, sizes) must appear the
same number of times in the dubbed transcript. Arabic-Indic digits are
normalised, so ``٣٧٥٠`` and ``3750`` compare equal.
"""

from __future__ import annotations

import re
import statistics
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass, field

Interval = tuple[float, float]


# ---------------------------------------------------------------------------
# Interval arithmetic
# ---------------------------------------------------------------------------

def merge(intervals: list[Interval]) -> list[Interval]:
    """Merge overlapping or touching intervals, sorted by start."""
    cleaned = sorted((s, e) for s, e in intervals if e > s)
    merged: list[Interval] = []
    for start, end in cleaned:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def complement(intervals: list[Interval], duration: float) -> list[Interval]:
    """The parts of ``[0, duration]`` not covered by ``intervals``."""
    result: list[Interval] = []
    cursor = 0.0
    for start, end in merge(intervals):
        start, end = max(start, 0.0), min(end, duration)
        if start > cursor:
            result.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < duration:
        result.append((cursor, duration))
    return result


def intersect(a: list[Interval], b: list[Interval]) -> list[Interval]:
    """Overlap of two interval sets."""
    result: list[Interval] = []
    i = j = 0
    left, right = merge(a), merge(b)
    while i < len(left) and j < len(right):
        start = max(left[i][0], right[j][0])
        end = min(left[i][1], right[j][1])
        if end > start:
            result.append((start, end))
        if left[i][1] < right[j][1]:
            i += 1
        else:
            j += 1
    return result


def total(intervals: list[Interval]) -> float:
    return sum(end - start for start, end in intervals)


def split_windows(intervals: list[Interval], window: float) -> list[Interval]:
    """Split long intervals into chunks of at most ``window`` seconds."""
    chunks: list[Interval] = []
    for start, end in intervals:
        cursor = start
        while end - cursor > window:
            chunks.append((cursor, cursor + window))
            cursor += window
        if end > cursor:
            chunks.append((cursor, end))
    return chunks


# ---------------------------------------------------------------------------
# Silence analysis
# ---------------------------------------------------------------------------

_SILENCE_START = re.compile(r"silence_start:\s*([0-9.]+)")
_SILENCE_END = re.compile(r"silence_end:\s*([0-9.]+)")


def parse_silencedetect(ffmpeg_stderr: str, duration: float) -> list[Interval]:
    """Parse ffmpeg ``silencedetect`` output into silence intervals."""
    events: list[tuple[float, str]] = []
    for match in _SILENCE_START.finditer(ffmpeg_stderr):
        events.append((float(match.group(1)), "start"))
    for match in _SILENCE_END.finditer(ffmpeg_stderr):
        events.append((float(match.group(1)), "end"))
    events.sort(key=lambda item: (item[0], item[1] == "start"))

    intervals: list[Interval] = []
    open_start: float | None = None
    for when, kind in events:
        if kind == "start" and open_start is None:
            open_start = when
        elif kind == "end" and open_start is not None:
            intervals.append((open_start, when))
            open_start = None
    if open_start is not None:
        intervals.append((open_start, duration))
    return merge(intervals)


@dataclass
class SilenceReport:
    duration: float
    max_gap: float
    min_fill: float
    bad_gaps: list[Interval] = field(default_factory=list)
    longest_bad_gap: float = 0.0
    median_fill: float = 1.0
    windows_checked: int = 0
    passed: bool = True

    def to_dict(self) -> dict:
        data = asdict(self)
        data["bad_gaps"] = [
            {"start": round(s, 3), "end": round(e, 3), "seconds": round(e - s, 3)}
            for s, e in self.bad_gaps
        ]
        data["longest_bad_gap"] = round(self.longest_bad_gap, 3)
        data["median_fill"] = round(self.median_fill, 4)
        data["duration"] = round(self.duration, 3)
        return data


def analyze_silence(
    original_silence: list[Interval],
    dubbed_silence: list[Interval],
    duration: float,
    max_gap: float = 3.0,
    min_fill: float = 0.85,
    window: float = 30.0,
) -> SilenceReport:
    """Run the silence and fill gates on pre-detected silence intervals."""
    original_speech = complement(original_silence, duration)
    dubbed_silence = merge(
        [(max(s, 0.0), min(e, duration)) for s, e in dubbed_silence]
    )

    # Dubbed silence that lands on original speech is a defect candidate;
    # contiguous pieces are re-merged so one long hole counts once.
    holes = merge(intersect(dubbed_silence, original_speech))
    bad_gaps = [(s, e) for s, e in holes if e - s > max_gap]

    fills: list[float] = []
    for chunk in split_windows(original_speech, window):
        length = chunk[1] - chunk[0]
        if length < 1.0:
            continue  # too short to judge fairly
        silent = total(intersect(dubbed_silence, [chunk]))
        fills.append(1.0 - silent / length)
    median_fill = statistics.median(fills) if fills else 1.0

    return SilenceReport(
        duration=duration,
        max_gap=max_gap,
        min_fill=min_fill,
        bad_gaps=bad_gaps,
        longest_bad_gap=max((e - s for s, e in bad_gaps), default=0.0),
        median_fill=median_fill,
        windows_checked=len(fills),
        passed=not bad_gaps and median_fill >= min_fill,
    )


# ---------------------------------------------------------------------------
# ffmpeg front-end
# ---------------------------------------------------------------------------

def probe_duration(path: str) -> float:
    """Media duration in seconds via ffprobe."""
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def detect_silence(
    path: str, noise_db: float = -35.0, min_duration: float = 0.3
) -> list[Interval]:
    """Silence intervals in a media file via ffmpeg ``silencedetect``."""
    duration = probe_duration(path)
    proc = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-i", path, "-map", "0:a:0",
            "-af", f"silencedetect=noise={noise_db}dB:d={min_duration}",
            "-f", "null", "-",
        ],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed on {path}:\n{proc.stderr[-2000:]}")
    return parse_silencedetect(proc.stderr, duration)


def compare_media(
    original: str,
    dubbed: str,
    max_gap: float = 3.0,
    min_fill: float = 0.85,
    window: float = 30.0,
    noise_db: float = -35.0,
) -> SilenceReport:
    """Full gate run on two media files (original vs dubbed)."""
    duration = min(probe_duration(original), probe_duration(dubbed))
    return analyze_silence(
        detect_silence(original, noise_db=noise_db),
        detect_silence(dubbed, noise_db=noise_db),
        duration,
        max_gap=max_gap,
        min_fill=min_fill,
        window=window,
    )


# ---------------------------------------------------------------------------
# Number audit
# ---------------------------------------------------------------------------

_DIGIT_MAP = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬٪",
    "01234567890123456789.,%",
)
_NUMBER = re.compile(r"[+-]?\d[\d,]*(?:\.\d+)?%?")


def extract_numbers(text: str) -> Counter:
    """Digit-form numbers in ``text``, normalised across digit systems."""
    normalised = text.translate(_DIGIT_MAP)
    numbers: Counter = Counter()
    for raw in _NUMBER.findall(normalised):
        token = raw.replace(",", "").rstrip(".")
        percent = token.endswith("%")
        token = token.rstrip("%")
        try:
            value = float(token)
        except ValueError:
            continue
        canonical = str(int(value)) if value == int(value) else repr(value)
        numbers[canonical + ("%" if percent else "")] += 1
    return numbers


@dataclass
class NumberReport:
    source_total: int
    dubbed_total: int
    missing: dict[str, int]  # in source, short in dubbed
    extra: dict[str, int]    # in dubbed, not accounted for by source
    passed: bool

    def to_dict(self) -> dict:
        return asdict(self)


def audit_numbers(source_text: str, dubbed_text: str) -> NumberReport:
    """Every number in the source must survive translation unchanged."""
    source = extract_numbers(source_text)
    dubbed = extract_numbers(dubbed_text)
    missing = dict(source - dubbed)
    extra = dict(dubbed - source)
    return NumberReport(
        source_total=sum(source.values()),
        dubbed_total=sum(dubbed.values()),
        missing=missing,
        extra=extra,
        passed=not missing and not extra,
    )


def format_timestamp(seconds: float) -> str:
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(int(minutes), 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{secs:04.1f}"
    return f"{minutes:d}:{secs:04.1f}"
