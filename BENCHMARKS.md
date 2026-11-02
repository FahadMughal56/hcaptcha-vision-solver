# Benchmarks

Live measurements against the **official hCaptcha demo** (`accounts.hcaptcha.com/demo`),
`claude` backend, run via `test_runs.py`. These are a snapshot: hCaptcha rotates
its challenge set over time, so the *mix* you see may differ.

> **What "pass rate" means here:** a trial passes only if it solves **every** page
> hCaptcha serves in a sitting. The demo currently chains several point-click pages
> per sitting, so one wrong click fails the whole trial — pass rate compounds
> per-page accuracy and is therefore a *strict* end-to-end metric. "Answer rate"
> below is the per-page rate at which the solver produced a usable answer.

## Challenge mix observed (Nov 2026)

The demo is currently serving mostly **point-click** challenges plus some
**drag-and-drop**; the classic 5×5 "break the pattern" grid did **not** appear in
this run. Distinct prompts seen:

| Prompt | Type | Mechanic |
|--------|------|----------|
| "Please click on the icon that is different" | point | odd-one-out among blurred icons |
| "Click on the number that is part of this group: 789" | point | read a digit through heavy stripe occlusion |
| "Click on all the closed loops" | point | closed vs open curves |
| "Please click on the elements that are identical" | point | find the matching set |
| "Drag the matching shape into place" | drag | shape → matching outline |
| "Please drag the element to the place where it fits" | drag | element → slot |

> The hardest is the occluded-digit ("…part of this group: 789") challenge — the
> target digit is almost entirely hidden behind vertical stripes, so even careful
> human reading is unreliable. The legible types (closed loops, odd-one-out) are
> where a stronger vision model helps most.

## Cost per challenge type (measured)

One "call" = one model query = one attempt at one page.

| Type | Model | Avg $/call | Calls/$1 |
|------|-------|-----------:|---------:|
| point | `claude-haiku-5-5` | **$0.0003** | ~3,000 |
| drag  | `claude-sonnet-5-5` | **$0.0061** | ~160 |

The drag type is ~20× the cost of a point click because (a) it's routed to the
stronger Sonnet model by default and (b) it uses more reasoning tokens. Grid, when
it appears, costs about the same as point (same model, one call per page).

## Model comparison (same demo, improved type-specific prompts)

<!-- BENCH_TABLE_START -->
| Config | Model (point / drag) | Effort | Browser | Trials | Pass rate | Avg $/trial |
|--------|----------------------|--------|---------|-------:|----------:|------------:|
| **Cheapest** | `haiku` / `sonnet` | medium | headless | 12 | 42% (5/12) | **$0.0062** |
| Mid | `sonnet` / `sonnet` | medium | headless | 6 | 67% (4/6) | $0.0180 |
| **Best accuracy** | `sonnet` / `sonnet` | **high** | **headful** | 6 | **83% (5/6)** | $0.0265 |
<!-- BENCH_TABLE_END -->

> Pass rate is a strict all-pages-or-fail metric; the 6-trial rows are indicative,
> not precise (±~20%). The 12-trial Haiku row is the most reliable.

Clear accuracy ladder: **42% → 67% → 83%** as you move from Haiku to Sonnet, raise
`CLAUDE_EFFORT` to `high`, and run the browser **headful** (a visible stealth
browser is harder for hCaptcha to flag than a headless one, so it tends to be
served easier challenges). Sonnet also passes **faster** — its solved trials
finished in 1–4 pages vs. Haiku's many. The remaining failures are dominated by
the stripe-occluded "…part of this group: 789" digit, which stays hard for any
model. Per-page answer rates: Haiku point 94% / drag 86%; Sonnet point ~94–100%.

### Takeaways

- **Accuracy-first default** (`claude-sonnet-5-5`, effort `high`, headful) hit
  **~83%** end-to-end here. This is the shipped default because accuracy is the
  project's priority.
- **For a ~5× cheaper budget run, drop to Haiku** (`CLAUDE_MODEL = "claude-haiku-5-5"`,
  effort `medium`): ~42% at ~$0.006/trial. Good for offline experimentation or when
  solve rate matters less than cost.
- The limiting factor is **per-page vision accuracy on distorted images**, not the
  automation — the pipeline reliably screenshots, routes, clicks, and loops. The
  stripe-occluded "…part of this group: 789" digit stays hard for every model.

## Reproduce

```bash
./venv/bin/python test_runs.py 12                 # default (accuracy) config vs the demo
# for the budget config: set config.CLAUDE_MODEL = "claude-haiku-5-5", CLAUDE_EFFORT = "medium"
./venv/bin/python test_runs.py 6 --drag           # stress the drag type
```

Each run writes the full per-type report to `debug/test_report.txt`.
