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
| Config | Model (point / drag) | Trials | Pass rate | Avg $/trial | Per-page answer rate |
|--------|----------------------|-------:|----------:|------------:|----------------------|
| **Cheapest** | `haiku` / `sonnet` | 12 | 42% (5/12) | **$0.0062** | point 94%, drag 86% |
| **Best accuracy** | `sonnet` / `sonnet` | 6 | **67% (4/6)** | $0.0180 | point 100% (30/30) |
<!-- BENCH_TABLE_END -->

Sonnet didn't just pass more often — it passed **faster**: its solved trials
finished in 2–4 pages, versus Haiku needing many more. Both of Sonnet's failures
were trials dominated by the stripe-occluded "…part of this group: 789" digit,
which stays hard for any model. (Sonnet's run happened to draw only point-click
challenges; drag cost is measured in the per-type table above from the Haiku run.)

### Takeaways

- **Cost-efficient default = Haiku for point/grid, Sonnet only for drag.** This
  keeps the common case at ~$0.0003/call while spending on the hard type only.
- **For maximum solve rate, raise `CLAUDE_MODEL` to Sonnet** — it lifted the strict
  end-to-end pass rate from **42% → 67%** here (per-page answer rate 94% → 100%) for
  ~3× the per-trial cost. The legible point types (closed loops, odd-one-out)
  improve most; the occluded-digit challenge stays hard regardless.
- The limiting factor is **per-page vision accuracy on distorted images**, not the
  automation — the pipeline reliably screenshots, routes, clicks, and loops.

## Reproduce

```bash
./venv/bin/python test_runs.py 12                 # cheapest config vs the demo
# edit config.CLAUDE_MODEL = "claude-sonnet-5-5" for the best-accuracy config
./venv/bin/python test_runs.py 6 --drag           # stress the drag type
```

Each run writes the full per-type report to `debug/test_report.txt`.
