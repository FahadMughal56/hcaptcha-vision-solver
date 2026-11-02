# Contributing

Thanks for your interest in improving this project! It's a research/educational
tool for studying how vision models read hCaptcha challenges. Contributions that
improve robustness, add support for new challenge varieties, or sharpen the docs
are very welcome.

## Ground rules

- **Authorized testing only.** Only run the solver against targets you own or are
  explicitly permitted to test (your own hCaptcha sitekey, the official demo, or a
  dedicated captcha sandbox). Do not add code, examples, or issues that target
  production sites you don't control. PRs that do will be closed. See the
  [README's scope section](README.md#-authorized-use--scope).
- Keep the project **dependency-light** and the two vision backends
  (`ollama` / `claude`) **interchangeable** — shared prompts and parsers live in
  `vision.py`.

## Development setup

```bash
python3.12 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python -m camoufox fetch        # one-time browser download
cp .env.example .env                        # add your ANTHROPIC_API_KEY (claude backend)
```

Run the solver once with a visible browser to watch it work:

```bash
./venv/bin/python main.py
```

## Making a change

1. Fork and create a branch: `git checkout -b feature/short-description`.
2. Keep changes focused; match the existing style (small functions, clear logging
   via the `log()` helper, comments that explain *why*).
3. If you add or change a **challenge type**, say how you verified it (which target,
   how many trials, the before/after answer rate). The `test_runs.py` harness prints
   a per-type report — include the relevant numbers.
4. Don't commit secrets, the `venv/`, or `debug/` output (all gitignored).
5. Open a PR describing the challenge type(s) affected and the measured impact.

## Reporting bugs

Use the issue templates. A good report includes the challenge prompt text, the
target you tested against, and — if the challenge mis-solved — the matching
`debug/*.png` (the exact image sent to the model) and `debug/answer_*.txt`.
