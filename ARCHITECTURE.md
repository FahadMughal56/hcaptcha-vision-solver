# Architecture

A module-by-module look at how the solver turns a rendered hCaptcha challenge into
coordinate mouse actions.

## Data flow

```
main.py / test_runs.py
        │
        ▼
hcaptcha_solver.run(url)
        │  Camoufox (stealth Firefox over Playwright)
        ▼
  click_checkbox ──► challenge <canvas> renders
        │
        ▼
  seek_challenge ──► read .prompt-text ──► classify(prompt) ──► mode
        │                                                        │
        │                       ┌────────────────┬──────────────┤
        ▼                       ▼                ▼              ▼
  solve_grid_page        solve_point_page  solve_drag_page   (unsupported → refresh)
        │                       │                │
        │  canvas screenshot    │                │
        ▼                       ▼                ▼
  vision.solve           vision.locate     vision.locate_drag
        │                       │                │
        └───────────────┬───────┴────────────────┘
                        ▼
              _backend_chat ──► Ollama (local)  OR  Claude (API)
                        │
                        ▼
          parse ANSWER:/POINT:/DRAG:  ──►  normalized answer
                        │
                        ▼
     map to live canvas pixels ──► humanized page.mouse click / drag ──► Verify
```

## Modules

| Module | Responsibility |
|--------|----------------|
| `main.py` | CLI entry: `python main.py [url]`. |
| `config.py` | All tunables. Loads `.env` (dependency-free) so `ANTHROPIC_API_KEY` needn't be exported. |
| `hcaptcha_solver.py` | The browser automation + control loop: checkbox, frame discovery, challenge detection, routing, clicking/dragging, multi-page looping, retries, run statistics. |
| `vision.py` | Backend-agnostic vision layer: prompt builders, answer parsers (`ANSWER:`/`POINT:`/`DRAG:`), dispatch to the configured backend, and **per-challenge-type cost accounting**. |
| `vision_claude.py` | The Claude (Anthropic API) backend: image→answer, token-based cost estimation, and a per-process spend ceiling. |
| `test_runs.py` | Batch harness: runs N trials, aggregates pass rate, per-type answer rate, distinct prompts, and per-type cost. |
| `discover*.py`, `calibrate*.py` | One-off tools used to reverse-engineer the (cross-origin) hCaptcha DOM and calibrate click geometry. Kept for re-verification when hCaptcha changes. |

## Why coordinate clicks, not element clicks

Modern hCaptcha (2025+) renders the **entire challenge onto a single `<canvas>`**
inside a cross-origin `frame=challenge` iframe. There are **no per-tile DOM
elements** to click. So the solver:

1. Reads the canvas **bounding box** via Playwright (cross-origin geometry is still
   readable — we only *read* it to know where to aim).
2. Screenshots the canvas pixels and asks the model for an answer in **normalized
   coordinates** (or grid box numbers).
3. Converts those to **live viewport pixels** and clicks with `page.mouse` along a
   jittered, eased path.

This is both *necessary* (no elements exist) and *low-detection* (real cursor
motion, no synthetic element events).

## Calibrated geometry

- **Checkbox** lives in the `frame=checkbox` iframe as `#checkbox`; its centre is
  read from its bounding box and clicked. The widget is scrolled into view first so
  below-the-fold embeds still work.
- **5×5 grid** ("break the pattern"): cell centres are expressed as fractions of the
  canvas box — `fx0=0.235, fx1=0.735, fy0=0.356, fy1=0.915`, linspaced across
  columns/rows — calibrated live by clicking the diagonal and confirming hCaptcha's
  ×-markers landed in the right cells. A tight crop of just the tiles is sent to the
  model so it isn't distracted by the distorted margins.
- **Point-click / drag**: the model returns normalized `(x, y)` in `[0,1]`; the
  solver maps each to `canvas_x + x·w, canvas_y + y·h`.

## Routing (`classify`)

Defensive by design — most hCaptcha challenges are "click/select the matching
things", and new wordings appear constantly:

- Known **grids** (`GRIDS` table) → `grid`.
- A few genuinely-undrivable mechanics (`rotate`, `use the arrows`, `audio`) → skip
  and refresh.
- Drag phrasings (`drag`, `slide`, `puzzle piece`, `missing spot`, `matching half`,
  …) → `drag`, with a sub-type-specific prompt (balance-scale vs. puzzle-piece).
- **Everything else defaults to `point`** — a wrong guess just fails that page and
  the loop refreshes, which is cheaper than refusing a solvable challenge.

## Backend abstraction

Both backends expose the same three functions and answer format, so the control
loop never branches on backend:

```python
vision.solve(img, task, num_boxes)   # -> ([box numbers], raw_reply)
vision.locate(img, task)             # -> ([(x, y), ...], raw_reply)
vision.locate_drag(img, task)        # -> ([((sx,sy),(dx,dy)), ...], raw_reply)
```

`config.VISION_BACKEND` selects Ollama (local) or Claude (API). Prompts and parsers
are shared in `vision.py`; only the transport differs.

## Cost accounting

`vision.py` snapshots the backend's running spend before/after each call and
attributes the delta to the call's type (`grid`/`point`/`drag`). `vision.cost_report()`
returns `{mode: {calls, total_usd, avg_usd}}`, which `test_runs.py` prints. The
Ollama backend is local, so its costs are recorded as `$0`.
