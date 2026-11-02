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

## 🖼️ The three challenge families

| Grid | Point-click | Drag-and-drop |
|:---:|:---:|:---:|
| <img src="examples/example_grid.png" width="260"/> | <img src="examples/example_point.png" width="260"/> | <img src="examples/example_drag.png" width="260"/> |
| *"Select the 3 items that break the pattern"* | *"Click the TWO letters that are part of this group"* | *"Drag the animal to the side of the scale that needs it"* |
| Model returns **box numbers** → mapped to calibrated grid cells | Model returns normalized **(x, y)** centres to click | Model returns **source → destination** pairs, dragged along a human path |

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
./venv/bin/python vision_claude.py examples/example_grid.png "describe this image"
```

## 💰 Cost per challenge type

Measured live against the hCaptcha demo with the default model tiering
(cheap models for grid/point, a stronger model for drag). Numbers are estimated
from token usage; **one "call" = one attempt at one challenge page.**

<!-- COST_TABLE_START -->
| Challenge type | Model used | Avg cost / attempt | Notes |
|----------------|------------|-------------------:|-------|
| Point-click    | `claude-haiku-5-5`  | **~$0.0003** | Cheapest; one call per page (~3,000 / \$1) |
| Grid           | `claude-haiku-5-5`  | **~$0.0003** | Same model/shape as point when it appears |
| Drag-and-drop  | `claude-sonnet-5-5` | **~$0.0061** | Routed to the stronger model; ~20× a point click |

> Measured live against the demo. A full end-to-end trial averaged **~$0.006** on
> the cheapest config. The per-type cost + pass-rate report is generated by
> `test_runs.py` (written to `debug/test_report.txt`); the model-accuracy
> comparison is in [`BENCHMARKS.md`](BENCHMARKS.md).
<!-- COST_TABLE_END -->

**Rules of thumb** (per single model call):

| Model (`CLAUDE_MODEL`) | ≈ cost / call | calls per \$1 |
|------------------------|--------------:|--------------:|
| `claude-haiku-5-5`     | ~\$0.0003     | ~3,000 |
| `claude-sonnet-5-5`    | ~\$0.006      | ~160 |
| `claude-opus-5-5`      | ~\$0.012      | ~80 |

**Keeping it cost-efficient** (defaults already applied):

- **Model tiering** — easy grid/point challenges run on cheap Haiku; only the
  drag puzzle escalates to Sonnet (`CLAUDE_MODEL_DRAG`). Set them equal to disable.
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
| `examples/`           | Sample challenge screenshots (the three families).             |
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
