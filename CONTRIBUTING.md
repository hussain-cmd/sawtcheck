# Contributing

Issues and pull requests are welcome, in English or Arabic.

- Run the tests before submitting: `python -m unittest discover -s tests -v`
- Keep the runtime dependency-free (standard library + ffmpeg).
- New gates should come with a failing-then-passing test built from
  synthetic intervals, not media files.
- If you dub into a language with its own digit system, a number-audit
  test for that system is especially welcome.
