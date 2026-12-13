import unittest

from sawtcheck.core import (
    analyze_silence,
    audit_numbers,
    complement,
    extract_numbers,
    intersect,
    merge,
    parse_silencedetect,
)


class IntervalTests(unittest.TestCase):
    def test_merge_overlaps(self):
        self.assertEqual(merge([(5, 8), (1, 3), (2, 6)]), [(1, 8)])

    def test_complement(self):
        self.assertEqual(complement([(2, 4)], 10), [(0, 2), (4, 10)])

    def test_intersect(self):
        self.assertEqual(intersect([(0, 10)], [(3, 5), (8, 12)]),
                         [(3, 5), (8, 10)])


class ParseTests(unittest.TestCase):
    def test_parse_silencedetect(self):
        stderr = (
            "[silencedetect @ 0x1] silence_start: 4.5\n"
            "[silencedetect @ 0x1] silence_end: 9.25 | silence_duration: 4.75\n"
            "[silencedetect @ 0x1] silence_start: 20.0\n"
        )
        self.assertEqual(
            parse_silencedetect(stderr, duration=30.0),
            [(4.5, 9.25), (20.0, 30.0)],
        )


class SilenceGateTests(unittest.TestCase):
    def test_hole_inside_speech_fails(self):
        # Original talks 0-60 with one real pause at 40-45.
        # Dub is silent 10-18 while the original is speaking.
        report = analyze_silence(
            original_silence=[(40, 45)],
            dubbed_silence=[(10, 18), (40, 45)],
            duration=60,
        )
        self.assertFalse(report.passed)
        self.assertEqual(report.bad_gaps, [(10, 18)])
        self.assertEqual(report.longest_bad_gap, 8)

    def test_genuine_pause_is_exempt(self):
        report = analyze_silence(
            original_silence=[(40, 50)],
            dubbed_silence=[(40, 50)],
            duration=60,
        )
        self.assertTrue(report.passed)
        self.assertEqual(report.bad_gaps, [])
        self.assertEqual(report.median_fill, 1.0)

    def test_short_translation_fails_fill_gate(self):
        # No single hole over 3s, but the dub covers only ~60% of speech.
        dubbed_silence = [(float(t), float(t + 2)) for t in range(3, 60, 5)]
        report = analyze_silence(
            original_silence=[],
            dubbed_silence=dubbed_silence,
            duration=60,
        )
        self.assertEqual(report.bad_gaps, [])
        self.assertLess(report.median_fill, 0.85)
        self.assertFalse(report.passed)

    def test_report_dict_is_json_friendly(self):
        report = analyze_silence([], [(5, 12)], duration=30)
        data = report.to_dict()
        self.assertEqual(data["bad_gaps"][0]["seconds"], 7.0)
        self.assertFalse(data["passed"])


class NumberAuditTests(unittest.TestCase):
    def test_arabic_indic_digits_match_western(self):
        report = audit_numbers(
            "Gold held 3750, up 1.5% on 2,400 contracts.",
            "ثبت الذهب عند ٣٧٥٠، مرتفعاً ١٫٥٪ على ٢٤٠٠ عقد.",
        )
        self.assertTrue(report.passed, report)

    def test_altered_number_is_caught(self):
        report = audit_numbers(
            "The wall sits at 3822 and the flip at 3735.",
            "الجدار عند 3822 والانقلاب عند 3753.",
        )
        self.assertFalse(report.passed)
        self.assertEqual(report.missing, {"3735": 1})
        self.assertEqual(report.extra, {"3753": 1})

    def test_repeated_numbers_counted(self):
        self.assertEqual(extract_numbers("10, 10 and 10.0")["10"], 3)


if __name__ == "__main__":
    unittest.main()
