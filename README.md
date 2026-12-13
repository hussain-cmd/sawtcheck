# SawtCheck

**Quality gates for dubbed video.** SawtCheck compares a dubbed video
against its original and fails the build when the dub leaves long silence
while the original speaker is still talking, when dubbed speech fills too
little of the original speech windows, or when numbers change between the
source and dubbed transcripts.

It was built for a real production workflow: dubbing long educational
courses into Arabic, where a translation that is shorter than the original
speech window silently turns into 10–40 second holes of dead air. Spot
listening does not catch those in a two-hour lesson. Measuring does.

## The gates

| Gate | Rule | Default |
| --- | --- | --- |
| Silence holes | No dubbed silence inside original speech longer than the limit. Silence matching a genuine pause in the original is exempt. | `--max-gap 3` s |
| Speech-window fill | Median share of original-speech windows covered by dubbed speech. | `--min-fill 0.85` |
| Number audit | Every digit-form number in the source transcript appears the same number of times in the dubbed transcript. Arabic-Indic digits (`٣٧٥٠`) compare equal to Western digits (`3750`), including Arabic decimal and percent signs. | exact match |

Exit code is `0` on pass and `1` on gate failure, so SawtCheck drops
straight into a pre-publish pipeline or CI job.

## Install

Requires Python 3.10+ and `ffmpeg`/`ffprobe` on the PATH for media
comparison (the number audit needs neither).

```bash
pip install .
```

## Usage

```bash
# Compare a dubbed lesson against the original
sawtcheck compare original.mp4 dubbed-ar.mp4 --json-out report.json

# Audit numbers between transcripts (prices, percentages, times...)
sawtcheck numbers source.txt dubbed.txt
```

Example failure output:

```text
[FAIL] duration 58:12.0
  median speech-window fill: 74.0% (gate >= 85%, 116 windows)
  62 silence hole(s) over 3s inside original speech; longest 38.0s:
    14:42.0 -> 14:47.0  (5.0s)
    ...
```

That output is not hypothetical: it is the shape of the first defect this
tool was written to catch, in a dubbed lesson whose Arabic lines were
shorter than the lecturer's speech windows.

## Library use

```python
from sawtcheck import analyze_silence, audit_numbers, compare_media

report = compare_media("original.mp4", "dubbed-ar.mp4")
if not report.passed:
    print(report.bad_gaps, report.median_fill)

numbers = audit_numbers(source_text, dubbed_text)
assert numbers.passed, numbers.missing
```

`analyze_silence` works on pre-detected silence intervals, so pipelines
that already run voice-activity detection can reuse the gates without
ffmpeg.

## Limitations

- Silence detection is level-based (`ffmpeg silencedetect`); loud music or
  sound effects under speech can mask holes. Tune `--noise-db` per source.
- The number audit covers digit-form numbers. Spelled-out numbers
  ("three thousand") still need a human or ASR-based check.
- Fill is measured against original speech windows, not lip movement;
  it proves coverage, not synchronisation quality.

## Development

```bash
python -m unittest discover -s tests -v
```

No runtime dependencies beyond the standard library.

## بالعربية

SawtCheck أداة فحص جودة للدبلجة: تقارن الفيديو المدبلج بالأصل وتمنع
النشر إذا وجدت صمتاً طويلاً أثناء كلام المحاضر الأصلي، أو ملءً ضعيفاً
لنوافذ الكلام، أو أرقاماً تغيّرت بين النص الأصلي والنص المدبلج.
وُلدت من عمل حقيقي في دبلجة كورسات تعليمية طويلة إلى العربية، حيث
تتحول الترجمة الأقصر من نافذة الكلام إلى صمت مفاجئ لا يُكتشف بالاستماع
العابر. تعمل بوابةً قبل النشر: نجاح أو فشل برقم واضح ومواضع دقيقة.

## License

MIT — see [LICENSE](LICENSE).
