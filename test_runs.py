"""
Accuracy test harness: run the solver back-to-back and report statistics.

Usage:
    ./venv/bin/python test_runs.py [N]        # default N = 6 trials

Each trial launches a fresh browser, attempts the hCaptcha demo end-to-end, and
records which challenge types were seen, whether we produced an answer for them,
and whether the trial ultimately solved. A summary (pass rate, per-type answer
rate, distinct prompts, total Claude spend) is printed and written to
debug/test_report.txt.

Note: this tests against hCaptcha's PUBLIC DEMO, whose challenge mix is a subset
of every hCaptcha variant in the wild — see the "coverage" note in the report.
"""
import copy
import sys
import time
from collections import Counter, defaultdict

import config
import hcaptcha_solver
import vision

# Speed up unattended runs and give spend headroom (still well under the balance).
config.LEAVE_OPEN_SECONDS = 0
config.CLAUDE_BUDGET_USD = 2.50

# Only meaningful for the Claude backend; import lazily for spend stats.
_vc = None
if config.VISION_BACKEND == "claude":
    import vision_claude as _vc


def _norm(prompt: str) -> str:
    return " ".join((prompt or "").lower().split())


def main() -> int:
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--drag" in flags:
        config.PREFER_DRAG = True  # bias sampling toward drag challenges
    n = int(args[0]) if len(args) > 0 else 6
    target_url = args[1] if len(args) > 1 else None
    print(f"=== Running {n} trial(s) | backend={config.VISION_BACKEND} "
          f"model={getattr(config, 'CLAUDE_MODEL', '-')} "
          f"drag_model={getattr(config, 'CLAUDE_MODEL_DRAG', '-')} "
          f"effort={getattr(config, 'CLAUDE_EFFORT', '-')} "
          f"prefer_drag={getattr(config, 'PREFER_DRAG', False)} ===", flush=True)
    print(f"=== target: {target_url or config.DEMO_URL} ===\n", flush=True)

    trials = []
    t_start = time.time()
    for i in range(1, n + 1):
        print(f"\n----- Trial {i}/{n} -----", flush=True)
        try:
            success = hcaptcha_solver.run(target_url)
        except Exception as e:
            print(f"[test] trial {i} crashed: {e}", flush=True)
            success = False
        stats = copy.deepcopy(hcaptcha_solver.STATS) or {
            "observed": [], "attempts": [], "solved": success}
        trials.append(stats)

    elapsed = time.time() - t_start

    # --- Aggregate ---------------------------------------------------------
    successes = sum(1 for t in trials if t.get("solved"))

    mode_seen = Counter()
    mode_answered_ok = Counter()
    mode_answered_total = Counter()
    prompt_mode = {}
    prompt_seen = Counter()
    prompt_answered_ok = Counter()
    prompt_answered_total = Counter()
    unsupported_prompts = Counter()

    for t in trials:
        for obs in t["observed"]:
            m = obs["mode"] or "unsupported"
            mode_seen[m] += 1
            key = _norm(obs["prompt"])
            prompt_seen[key] += 1
            prompt_mode[key] = m
            if obs["mode"] is None:
                unsupported_prompts[key] += 1
        for att in t["attempts"]:
            m = att["mode"] or "unsupported"
            mode_answered_total[m] += 1
            key = _norm(att["prompt"])
            prompt_answered_total[key] += 1
            if att["answered"]:
                mode_answered_ok[m] += 1
                prompt_answered_ok[key] += 1

    # --- Report ------------------------------------------------------------
    lines = []
    def out(s=""):
        print(s, flush=True)
        lines.append(s)

    out("\n" + "=" * 60)
    out("hCaptcha solver — test report")
    out("=" * 60)
    out(f"Backend     : {config.VISION_BACKEND} / "
        f"{getattr(config, 'CLAUDE_MODEL', '-')} "
        f"(effort {getattr(config, 'CLAUDE_EFFORT', '-')})")
    out(f"Trials      : {len(trials)}")
    out(f"Solved      : {successes}/{len(trials)} "
        f"({100 * successes / max(1, len(trials)):.0f}% pass rate)")
    out(f"Wall time   : {elapsed/60:.1f} min")

    out("\nPer trial:")
    for i, t in enumerate(trials, 1):
        modes = Counter((a["mode"] or "unsupported") for a in t["attempts"])
        modes_str = ", ".join(f"{k}×{v}" for k, v in modes.items()) or "(no answer produced)"
        out(f"  #{i:<2} {'SOLVED ' if t.get('solved') else 'FAILED '}  "
            f"attempts: {modes_str}")

    out("\nBy challenge type (answer = we produced a usable answer to submit):")
    for m in sorted(mode_seen, key=lambda k: -mode_seen[k]):
        tot = mode_answered_total[m]
        ok = mode_answered_ok[m]
        rate = f"{100 * ok / tot:.0f}%" if tot else "n/a"
        out(f"  {m:<12} seen {mode_seen[m]:>3} | answered {ok}/{tot} ({rate})")

    out("\nDistinct prompts seen:")
    for key in sorted(prompt_seen, key=lambda k: -prompt_seen[k]):
        tot = prompt_answered_total[key]
        ok = prompt_answered_ok[key]
        ans = f"answered {ok}/{tot}" if tot else "never attempted"
        out(f"  [{prompt_mode.get(key, '?'):<11}] seen {prompt_seen[key]:>2}  "
            f"{ans}  :: \"{key[:70]}\"")

    if unsupported_prompts:
        out("\nUnsupported / skipped prompt types (refreshed past):")
        for key, c in unsupported_prompts.most_common():
            out(f"  seen {c:>2}  :: \"{key[:70]}\"")

    if _vc is not None:
        out(f"\nSpend       : {_vc._calls} Claude call(s), "
            f"est. ${_vc._spend_usd:.4f} total "
            f"(~${_vc._spend_usd / max(1, len(trials)):.4f}/trial)")

    # Per-challenge-type cost: how much each captcha type costs to attempt, which
    # is the headline number for choosing a cost-efficient model per type.
    cost = vision.cost_report()
    if cost:
        out("\nCost per challenge type (model call = one attempt at a page):")
        model_for = {
            "grid": getattr(config, "CLAUDE_MODEL", "-"),
            "point": getattr(config, "CLAUDE_MODEL", "-"),
            "drag": getattr(config, "CLAUDE_MODEL_DRAG", "-"),
        }
        for mode, s in cost.items():
            out(f"  {mode:<7} {s['calls']:>3} call(s) | "
                f"avg ${s['avg_usd']:.4f}/call | total ${s['total_usd']:.4f}"
                f"   [{model_for.get(mode, '-')}]")

    out("\nCoverage note: tested against the hCaptcha public demo. Types not")
    out("served by the demo during this run are 'untested', not 'unsolvable'.")
    out("=" * 60)

    (config.DEBUG_DIR / "test_report.txt").write_text("\n".join(lines))
    print(f"\n[test] report written to {config.DEBUG_DIR / 'test_report.txt'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
