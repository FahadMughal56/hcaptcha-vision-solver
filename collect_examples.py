"""
Build a de-duplicated gallery of challenge screenshots from the solver's debug
output, for use in documentation.

Every solved/attempted page saves `debug/<mode>_<tag>.png` (the exact image sent
to the model) plus `debug/answer_<tag>.txt` (which records the prompt and whether
the answer was points/boxes/drags). This tool pairs them correctly by *mode*
(ignoring stale same-tag files from previous runs), slugifies the prompt, and
copies one representative image per distinct prompt into `examples/gallery/`.

Run it after a test batch to refresh the gallery:
    ./venv/bin/python collect_examples.py
"""
import re
import shutil
from pathlib import Path

import config

DEBUG = config.DEBUG_DIR
GALLERY = config.PROJECT_DIR / "examples" / "gallery"


def _mode_of(answer_text: str) -> str | None:
    """Infer the challenge mode from an answer file's second line."""
    head = answer_text.lower()
    if "boxes:" in head:
        return "grid"
    if "drags:" in head:
        return "drag"
    if "points:" in head:
        return "point"
    return None


def _slug(prompt: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (prompt or "").lower()).strip("-")
    return s[:60] or "unknown"


def main() -> int:
    GALLERY.mkdir(parents=True, exist_ok=True)
    # Preload already-collected types so a re-run only adds genuinely new ones
    # (keeps the first captured image per type stable across runs).
    seen: dict[str, str] = {p.stem: "" for p in GALLERY.glob("*.png")}
    added = 0

    for ans in sorted(DEBUG.glob("answer_*.txt")):
        text = ans.read_text(errors="replace")
        prompt = ""
        m = re.search(r"prompt:\s*(.+)", text)
        if m:
            prompt = m.group(1).strip()
        mode = _mode_of(text)
        if not mode or not prompt:
            continue
        tag = ans.stem.replace("answer_", "")
        img = DEBUG / f"{mode}_{tag}.png"
        if not img.exists():
            continue
        slug = _slug(prompt)
        key = f"{mode}__{slug}"
        if key in seen:
            continue
        dest = GALLERY / f"{mode}__{slug}.png"
        shutil.copy(img, dest)
        seen[key] = prompt
        added += 1
        print(f"  + {dest.name}  <-  {mode}: \"{prompt}\"")

    print(f"\n{added} new gallery image(s) in {GALLERY} "
          f"({len(list(GALLERY.glob('*.png')))} total).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
