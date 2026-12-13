"""Command-line interface for SawtCheck.

Exit codes: 0 = gate passed, 1 = gate failed, 2 = usage or tool error.
The non-zero failure code makes SawtCheck usable as a CI / pre-publish
gate in a dubbing pipeline.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import audit_numbers, compare_media, format_timestamp


def _emit(payload: dict, json_out: str | None) -> None:
    if json_out:
        Path(json_out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def cmd_compare(args: argparse.Namespace) -> int:
    report = compare_media(
        args.original,
        args.dubbed,
        max_gap=args.max_gap,
        min_fill=args.min_fill,
        window=args.window,
        noise_db=args.noise_db,
    )
    _emit(report.to_dict(), args.json_out)
    verdict = "PASS" if report.passed else "FAIL"
    print(f"[{verdict}] duration {format_timestamp(report.duration)}")
    print(
        f"  median speech-window fill: {report.median_fill:.1%} "
        f"(gate >= {report.min_fill:.0%}, {report.windows_checked} windows)"
    )
    if report.bad_gaps:
        print(
            f"  {len(report.bad_gaps)} silence hole(s) over "
            f"{report.max_gap:g}s inside original speech; longest "
            f"{report.longest_bad_gap:.1f}s:"
        )
        for start, end in report.bad_gaps:
            print(
                f"    {format_timestamp(start)} -> {format_timestamp(end)}"
                f"  ({end - start:.1f}s)"
            )
    else:
        print(f"  no silence hole over {report.max_gap:g}s inside original speech")
    return 0 if report.passed else 1


def cmd_numbers(args: argparse.Namespace) -> int:
    source = Path(args.source).read_text(encoding="utf-8")
    dubbed = Path(args.dubbed).read_text(encoding="utf-8")
    report = audit_numbers(source, dubbed)
    _emit(report.to_dict(), args.json_out)
    verdict = "PASS" if report.passed else "FAIL"
    print(
        f"[{verdict}] numbers: source {report.source_total}, "
        f"dubbed {report.dubbed_total}"
    )
    if report.missing:
        print(f"  missing or altered: {report.missing}")
    if report.extra:
        print(f"  extra, not in source: {report.extra}")
    return 0 if report.passed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sawtcheck",
        description=(
            "Quality gates for dubbed video: silence holes inside original "
            "speech, speech-window fill, and a number audit between the "
            "source and dubbed transcripts."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    compare = sub.add_parser(
        "compare", help="compare original and dubbed media (needs ffmpeg)"
    )
    compare.add_argument("original", help="original video/audio file")
    compare.add_argument("dubbed", help="dubbed video/audio file")
    compare.add_argument(
        "--max-gap", type=float, default=3.0,
        help="longest allowed dubbed silence inside original speech (s)",
    )
    compare.add_argument(
        "--min-fill", type=float, default=0.85,
        help="minimum median speech-window fill, 0-1 (default 0.85)",
    )
    compare.add_argument(
        "--window", type=float, default=30.0,
        help="speech-window length in seconds (default 30)",
    )
    compare.add_argument(
        "--noise-db", type=float, default=-35.0,
        help="silence threshold in dB (default -35)",
    )
    compare.add_argument("--json-out", help="also write the report as JSON")
    compare.set_defaults(func=cmd_compare)

    numbers = sub.add_parser(
        "numbers", help="audit digit-form numbers between two transcripts"
    )
    numbers.add_argument("source", help="source transcript (UTF-8 text)")
    numbers.add_argument("dubbed", help="dubbed transcript (UTF-8 text)")
    numbers.add_argument("--json-out", help="also write the report as JSON")
    numbers.set_defaults(func=cmd_numbers)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"sawtcheck: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
