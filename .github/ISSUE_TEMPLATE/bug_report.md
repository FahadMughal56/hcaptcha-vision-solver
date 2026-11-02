---
name: Bug report
about: Something didn't work as expected
title: "[bug] "
labels: bug
---

**What happened**
A clear description of the bug.

**Challenge details (if solver-related)**
- Prompt text: (e.g. "Select the 3 items that break the pattern")
- Target tested: (own sitekey / official demo / sandbox — must be authorized)
- Backend + model: (e.g. `claude` / `claude-haiku-5-5`, or `ollama` / `qwen3-vl:8b`)

**Evidence**
If a challenge mis-solved, attach the matching `debug/*.png` (the exact image sent
to the model) and `debug/answer_*.txt`.

**Environment**
- OS:
- Python version:
- `camoufox` / `playwright` / `anthropic` versions (from `pip freeze`):

**Logs**
Paste relevant `[solver]` / `[claude]` output.
