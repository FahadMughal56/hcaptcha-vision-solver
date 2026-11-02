<div align="center">

# 🧩 hCaptcha Vision Solver

**Solve hCaptcha image challenges with a vision model — local or cloud, your choice.**

Screenshots the challenge, asks a vision-language model *which cells to click, where to click, or what to drag*, then performs human-looking coordinate mouse actions through a stealth browser.

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Backend: Ollama | Claude](https://img.shields.io/badge/backend-Ollama%20%7C%20Claude-8A2BE2.svg)](#-choose-a-backend)
[![Browser: Camoufox](https://img.shields.io/badge/browser-Camoufox-orange.svg)](https://github.com/daijro/camoufox)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

</div>

> [!IMPORTANT]
> **Research & educational project.** It demonstrates how modern vision-language
> models read captcha challenges. Run it **only** against the official hCaptcha
> demo or a sitekey **you own** — see [Authorized use & scope](#-authorized-use--scope).

---

## ✨ Why this is interesting

- **Two interchangeable vision backends**, one line to switch: a **free local**
  model (`qwen3-vl:8b` via Ollama) or the **Anthropic API** (Claude) for stronger
  accuracy at pennies per solve.
- **No per-cell DOM.** Modern hCaptcha renders the whole challenge onto a single
  `<canvas>` — there are no clickable tile elements. This solver works purely from
  the **rendered pixels** and **calibrated coordinate clicks**, the same way a human
  eye + hand would.
- **Handles three challenge families** — grid, point-click, and drag-and-drop —
  behind defensive routing that *attempts* unknown prompts rather than giving up.
- **Low-detection by design.** Stealth browser (Camoufox), real eased cursor
  movement, humanized drag paths, and coordinate clicks instead of selector clicks.
- **Cost-instrumented.** A batch harness reports pass rate, per-type answer rate,
  **and per-challenge-type cost**, so you can pick the cheapest model that still works.

## 🖼️ Challenge gallery

Real challenges the solver reads and solves, grouped by mechanic. The demo rotates
its set, so your mix may differ — these were captured live and de-duplicated by
[`collect_examples.py`](collect_examples.py) into [`examples/gallery/`](examples/gallery).

### Grid — model returns box numbers → calibrated cells

<img src="examples/gallery/grid__select-the-3-items-that-break-the-pattern.png" width="300"/>

*"Select the 3 items that break the pattern"* (5×5 discrete tiles)

### Point-click — model returns normalized (x, y) centres to click

| Odd-one-out | Occluded digit | Letter group |
|:---:|:---:|:---:|
| <img src="examples/gallery/point__please-click-on-the-icon-that-is-different.png" width="230"/> | <img src="examples/gallery/point__click-on-the-number-that-is-part-of-this-group-789.png" width="230"/> | <img src="examples/gallery/point__click-the-two-letters-klmno.png" width="230"/> |
| *"…the icon that is different"* | *"…the number part of this group: 789"* (hidden behind stripes) | *"…the TWO letters … KLMNO"* |

Also handled by the same point pipeline: **"click all the closed loops"**,
**"elements that are identical"**, count-match, and novel "select the things
that…" wordings (every unrecognized prompt defaults to point-click).

### Drag-and-drop — model returns source → destination pairs

<img src="examples/gallery/drag__drag-the-animal-to-the-side-of-the-scale.png" width="300"/>

*"Drag the animal to the side of the scale that needs it"* (balance-scale physics)

Also handled: **"drag the matching shape into place"**, **"put the puzzle piece in
the missing spot"**, matching-half jigsaw — each with a sub-type-tuned prompt.

## 🚀 Quickstart

```bash
# 1. Clone + create the Python 3.12 venv (3.14 wheels for Playwright/greenlet are flaky)
python3.12 -m venv venv
./venv/bin/python -m pip install -r requirements.txt

# 2. Download the Camoufox stealth-browser binary (one time, ~1.3 GB)
#    Note: Camoufox auto-cleans/replaces an older cached build when the pinned
#    version changes, so a later run may re-fetch — that's expected.
./venv/bin/python -m camoufox fetch

# 3. Pick a backend (see below), then run it
./venv/bin/python main.py
```

A browser opens and drives the whole flow end to end. Every run saves the exact
image sent to the model, the model's raw answer, and before/after screenshots to
`debug/` for inspection.

## 🔌 Choose a backend

Switch with **one line** in `config.py` — both backends share the same prompts,
answer parsing, and click/drag pipeline:

```python
VISION_BACKEND = "claude"   # or "ollama"
```

### Option A — Local & free (`ollama`)

```bash
ollama pull qwen3-vl:8b
ollama serve   # if not already running
```

Runs entirely on your machine, no API key, no per-solve cost. It solves *clean*
images well, but hCaptcha overlays a wavy distortion on live challenges that an 8B
model often struggles with — accuracy is moderate. Great for offline experimentation.

### Option B — Cloud & accurate (`claude`)

```bash
cp .env.example .env     # then edit .env and paste your key
# .env:  ANTHROPIC_API_KEY=sk-ant-...
```

Get a pay-as-you-go key at <https://console.anthropic.com> (a Claude Pro/Max
subscription does **not** include API access — it's billed separately). Testing
costs **cents**. The key is read from `.env` (gitignored) or the environment — no
code change needed.

```bash
# Sanity-check the Claude backend against a saved sample:
./venv/bin/python vision_claude.py examples/gallery/grid__select-the-3-items-that-break-the-pattern.png "describe this image"
```

## 💰 Accuracy vs. cost — two presets

The default favors **accuracy**. Flip one or two lines in `config.py` for a cheap
run. Measured live against the demo (`one "call" = one attempt at one page`):

<!-- COST_TABLE_START -->
| Preset | `CLAUDE_MODEL` | `CLAUDE_EFFORT` | Browser | Pass rate | ≈ Cost / trial |
|--------|----------------|-----------------|---------|----------:|---------------:|
| **🎯 Accuracy (default)** | `claude-sonnet-5-5` | `high` | headful | **~83%** | ~$0.027 |
| **💸 Budget** | `claude-haiku-5-5` | `medium` | either | ~42% | ~$0.006 |

**Per challenge type** (cost of one model call, by the model that handles it):

| Challenge type | Haiku (budget) | Sonnet (accuracy) |
|----------------|---------------:|------------------:|
| Point-click | ~$0.0003 | ~$0.008 |
| Grid | ~$0.0003 | ~$0.008 |
| Drag-and-drop | — (routed to Sonnet) | ~$0.006–0.008 |

> Full per-type cost + pass-rate reports are generated by `test_runs.py` (written
> to `debug/test_report.txt`); the complete accuracy ladder is in
> [`BENCHMARKS.md`](BENCHMARKS.md).
<!-- COST_TABLE_END -->

**Per-call price ladder:** Haiku ~\$0.0003 (~3,000/\$1) · Sonnet ~\$0.006–0.008
(~130/\$1) · Opus ~\$0.012 (~80/\$1).

**Cost controls built in:**

- **Model tiering** — `CLAUDE_MODEL_DRAG` lets grid/point run on a cheaper model
  than the drag puzzle (set equal to disable). The budget preset leans on this.
- **Budget ceiling** — `CLAUDE_BUDGET_USD` hard-stops spend within a process, so a
  retry loop can never drain your balance.
- **Bounded output** — `CLAUDE_MAX_TOKENS` caps the worst-case cost of a single call.
- Unreadable instances are **refreshed, not re-queried**, avoiding repeat spend on
  a bad image.

## 🧠 How it works

1. **Camoufox** (a stealth Firefox fork driven via Playwright) opens the page.
2. The hCaptcha **checkbox** is found by its iframe geometry and clicked with a real
   **coordinate mouse click** (`page.mouse`) — not a selector click — so it reads as
   a human cursor landing on it.
3. The challenge renders onto a single `<canvas>` (no per-cell DOM). The canvas is
   **screenshotted** and sent to the vision model with a type-specific prompt.
4. The reply is parsed into **box numbers**, **(x, y) points**, or **drag pairs**,
   mapped to live pixel coordinates on the canvas, and performed as humanized mouse
   actions. Then **Verify / Next**.
5. **Defensive routing:** known grids and drag phrasings are matched explicitly, a
   few genuinely-undrivable mechanics (rotate dials, arrow steppers, audio) are
   refreshed past, and **every other prompt defaults to a click/select scene** — so
   new wordings are attempted rather than skipped. Multi-page challenges loop;
   unreadable instances refresh to a cleaner one.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the module-by-module breakdown and the
calibrated click geometry.

## 🛡️ Authorized use & scope

This is a **research tool**. Only run it against challenges you are authorized to test:

1. **Your own local test page** (`test_page/`) — the recommended way to get varied,
   real challenges under your control:
   - Create a free sitekey at `dashboard.hcaptcha.com`, set its difficulty to
     **Always Challenge**, and add `localhost` to its hostnames.
   - Put the sitekey in `test_page/index.html`, then serve + point the solver at it:
     ```bash
     python -m http.server 8000 --directory test_page
     ./venv/bin/python main.py http://localhost:8000
     ```
2. **Official demo** — `https://accounts.hcaptcha.com/demo` (append `?hl=en`).
3. **Dedicated captcha sandboxes** built for this, e.g. `https://demo.omocaptcha.com/#hcap1`.

> [!CAUTION]
> **Do not** point the solver at production websites you don't own or lack written
> permission to test. hCaptcha is an access-control measure; circumventing it on
> systems you don't control is unauthorized access, not research. PRs or issues that
> target such sites will be closed.

## 🧪 Batch testing & benchmarks

```bash
./venv/bin/python test_runs.py 12                       # 12 trials vs the demo
./venv/bin/python test_runs.py 10 http://localhost:8000 # vs your local page
./venv/bin/python test_runs.py 15 --drag                # bias toward drag puzzles
```

It prints (and writes to `debug/test_report.txt`) the pass rate, per-type answer
rate, distinct prompts seen, **per-type cost**, and total spend. Latest results
live in [`BENCHMARKS.md`](BENCHMARKS.md).

## 📁 Project layout

| File / dir            | Purpose                                                        |
|-----------------------|----------------------------------------------------------------|
| `config.py`           | Backend choice, model names, budget, timeouts, headless, debug. |
| `vision.py`           | Backend dispatch, prompt builders, answer parsers, cost accounting. |
| `vision_claude.py`    | Claude (Anthropic API) vision backend + spend/budget guard.    |
| `hcaptcha_solver.py`  | Camoufox automation: checkbox, challenge routing, click/drag.   |
| `main.py`             | Entry point (`python main.py [url]`).                          |
| `test_runs.py`        | Batch accuracy + cost harness (`N`, optional URL, `--drag`).    |
| `test_page/`          | A local hCaptcha page you control, for authorized testing.      |
| `collect_examples.py` | Harvests a de-duplicated screenshot per challenge type from `debug/`. |
| `examples/gallery/`   | Captured challenge screenshots, one per type (README gallery).  |
| `discover*.py`        | One-off DOM/challenge probes used to reverse-engineer hCaptcha. |
| `calibrate*.py`       | Click-geometry calibration tools (grid + point).               |

## ⚙️ Configuration reference

All in `config.py`:

| Setting | What it does |
|---------|--------------|
| `VISION_BACKEND` | `"ollama"` (local) or `"claude"` (Anthropic API). |
| `CLAUDE_MODEL` | Model for grid + point-click: `claude-haiku-5-5` (cheapest) · `sonnet` · `opus`. |
| `CLAUDE_MODEL_DRAG` | Stronger model for the drag puzzle (default `sonnet`). Equal to `CLAUDE_MODEL` disables tiering. |
| `CLAUDE_EFFORT` | Thinking depth `low\|medium\|high\|xhigh\|max` (more = more accurate, more tokens). |
| `CLAUDE_MAX_TOKENS` | Per-call output cap (worst-case cost fuse). |
| `CLAUDE_BUDGET_USD` | Hard spend ceiling per process run. |
| `LOCALE` / `HL` | Pin language so hCaptcha serves English prompts (keyword routing). |
| `CAMOUFOX_OS` | Fingerprint OS (`None` = auto-detect the host; mismatch garbles fonts). |
| `HEADLESS` | Run without a visible window. |
| `VISION_MODEL` / `VISION_TIMEOUT` / `VISION_NUM_*` | Ollama model + generation bounds. |
| `MAX_CHALLENGE_PAGES` / `MAX_ATTEMPTS` / `MAX_REFRESH` | Retry / loop caps. |

## 🤝 Contributing

PRs welcome — especially support for new challenge varieties. See
[CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).
Please include before/after numbers from `test_runs.py` for solving changes.

## 📄 License

[MIT](LICENSE) © 2026 Fahad Mughal. Provided for research and educational use.
