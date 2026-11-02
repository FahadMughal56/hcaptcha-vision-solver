"""
Vision layer: turn an hCaptcha challenge screenshot into an answer.

Two interchangeable backends (selected by ``config.VISION_BACKEND``):
  * "ollama" — the local qwen3-vl model (free, runs on your machine).
  * "claude" — the Anthropic API (stronger vision; see vision_claude.py).

Both backends expose the same three entry points:
  * solve()       -> grid box numbers to click.
  * locate()      -> normalized (x, y) points to click.
  * locate_drag() -> normalized (source, destination) pairs to drag.

The parsing helpers (``_parse_boxes`` / ``_parse_points`` / ``_parse_drag``)
live here and are shared by both backends so the answer format is identical
regardless of which model produced it.
"""
import re
from collections import defaultdict

import ollama
import httpx

import config


# --------------------------------------------------------------------------
# Per-challenge-type cost/call accounting
# --------------------------------------------------------------------------
# Each public entry point maps to exactly one challenge type (solve->grid,
# locate->point, locate_drag->drag), so we attribute every model call's spend to
# its type by snapshotting the backend's running total before/after the call.
# The Ollama backend is local (free), so its costs are recorded as $0.
COST_BY_MODE: "defaultdict[str, float]" = defaultdict(float)
CALLS_BY_MODE: "defaultdict[str, int]" = defaultdict(int)


def current_spend() -> float:
    """Total USD spent so far this process (0.0 for the local Ollama backend)."""
    if config.VISION_BACKEND == "claude":
        import vision_claude  # lazy: Ollama users need no SDK
        return vision_claude._spend_usd
    return 0.0


def _record_cost(mode: str, spend_before: float) -> None:
    """Attribute the spend delta of the just-finished call to a challenge type."""
    COST_BY_MODE[mode] += max(0.0, current_spend() - spend_before)
    CALLS_BY_MODE[mode] += 1


def cost_report() -> dict:
    """Per-type accounting: {mode: {calls, total_usd, avg_usd}} plus a total."""
    report = {}
    for mode in sorted(set(COST_BY_MODE) | set(CALLS_BY_MODE)):
        calls = CALLS_BY_MODE[mode]
        total = COST_BY_MODE[mode]
        report[mode] = {
            "calls": calls,
            "total_usd": total,
            "avg_usd": (total / calls) if calls else 0.0,
        }
    return report


def reset_cost() -> None:
    """Clear the per-type counters (call between independent measurement runs)."""
    COST_BY_MODE.clear()
    CALLS_BY_MODE.clear()


# --------------------------------------------------------------------------
# Prompt builders (shared wording so both backends behave the same way)
# --------------------------------------------------------------------------
def build_grid_prompt(task_text: str, num_boxes: int) -> str:
    """Instruction for a discrete-tile grid challenge."""
    task_line = (
        f'The challenge instruction is: "{task_text}".' if task_text
        else "Read the instruction written at the top of the image and follow it."
    )
    return (
        "You are solving an hCaptcha image challenge.\n"
        f"{task_line}\n"
        f"The image contains a grid of {num_boxes} selectable boxes, numbered "
        f"1 to {num_boxes} left-to-right, top-to-bottom (row by row).\n"
        "Think it through carefully, then decide which boxes satisfy the "
        "instruction.\n"
        "IMPORTANT: end your reply with a single final line in exactly this "
        "format and nothing after it:\n"
        "ANSWER: <comma-separated box numbers>\n"
        "For example: 'ANSWER: 3,9'. If no box matches, reply 'ANSWER: none'."
    )


def build_point_prompt(task_text: str) -> str:
    """Instruction for a click-on-object(s) scene.

    Routes to a sub-type-specific hint for the point challenges the hCaptcha demo
    actually serves (odd-one-out icon, closed loops, occluded glyph-in-a-group,
    identical pair), then appends the shared POINT output contract. A tailored
    hint measurably raises accuracy on these distorted images without changing the
    answer format, so the rest of the pipeline is untouched.
    """
    low = (task_text or "").lower()

    # --- Sub-type hint --------------------------------------------------------
    if any(k in low for k in ("different", "odd one out", "does not belong",
                              "doesn't belong", "stands out", "not match")):
        hint = (
            "This is an ODD-ONE-OUT puzzle. Several small icons/shapes are hidden "
            "in a blurred, low-contrast scene. All but ONE share a common form; "
            "exactly one icon differs (in shape, symmetry, or number of parts — "
            "NOT merely colour). First enumerate EVERY icon you can find and "
            "describe its shape; then pick the single one whose form is unlike the "
            "others. Click only that one icon's centre."
        )
    elif "closed loop" in low or "closed loops" in low or (
            "loop" in low and "closed" in low):
        hint = (
            "You must click every CLOSED loop. A closed loop is a curve whose ends "
            "join so it fully encircles an area with NO gap (rings, ovals, "
            "complete outlines). An OPEN shape has a visible break/gap in its "
            "outline (C-shapes, S-curves, spirals, arcs) — do NOT click those. "
            "Examine each squiggle, decide closed vs open, and output one POINT "
            "for the centre of EACH closed loop (there may be several)."
        )
    elif "part of this group" in low or "belongs to this group" in low or (
            "group" in low and (":" in task_text)):
        hint = (
            "A target character (a digit or letter) is hidden in a heavily "
            "distorted/occluded image (often behind stripes or hatching). The "
            "instruction lists the group it belongs to (e.g. '789' means click the "
            "digit that is a 7, 8 or 9). Look past the distortion for a shape that "
            "matches ONE of the listed characters and click its centre. If two "
            "candidates match, click each. Make your best-supported guess rather "
            "than giving up."
        )
    elif "identical" in low or "the same" in low or "matching" in low:
        hint = (
            "Find the objects that are IDENTICAL to each other (same shape/form). "
            "Click the centre of EACH object in the matching set. Ignore objects "
            "that have no identical twin."
        )
    else:
        hint = (
            "Decide exactly which object(s) in the image must be clicked to "
            "satisfy the instruction."
        )

    return (
        "You are solving a click-based hCaptcha challenge on this image.\n"
        f'Instruction: "{task_text}".\n'
        f"{hint}\n"
        "Think it through, then for EACH object to click output one line of the "
        "form:\n"
        "POINT: x,y\n"
        "where x and y are the object's CENTRE as fractions of the image width "
        "and height (x=0 left, x=1 right, y=0 top, y=1 bottom). Output one POINT "
        "line per object and nothing after the last one. If nothing matches, "
        "output 'POINT: none'."
    )


def build_drag_prompt(task_text: str) -> str:
    """Instruction for a drag-and-drop ("slide objects into position") puzzle."""
    base = (
        "You are solving a drag-and-drop hCaptcha puzzle on this image.\n"
        f'Instruction: "{task_text}".\n'
    )
    low = (task_text or "").lower()
    if "missing" in low or "puzzle piece" in low:
        # "Put the correct puzzle piece in the missing spot": one gap, several
        # candidate pieces, exactly one of which fits.
        return base + (
            "A main image has ONE missing spot (a gap/hole). Several candidate "
            "puzzle pieces are shown separately; exactly ONE of them correctly "
            "completes the image. Find the correct piece and drag it into the "
            "gap.\n"
            "Reason step by step: (1) locate the gap in the main image; (2) among "
            "the candidate pieces, choose the ONE whose pattern and edges "
            "continue the surrounding image; (3) its centre is the source and the "
            "gap's centre is the destination.\n"
            "Then output exactly ONE final line and nothing after it:\n"
            "DRAG: sx,sy -> dx,dy\n"
            "as fractions of image width/height (0 = left/top, 1 = right/bottom). "
            "Output only one DRAG line. If nothing fits, output 'DRAG: none'."
        )
    if "scale" in low:
        # Balance-scale puzzle: the dominant drag type on the hCaptcha demo.
        return base + (
            "This is a BALANCE SCALE. Two pans hang from a beam: the pan that "
            "hangs LOWER is heavier, the pan that sits HIGHER is lighter. The "
            "movable animals are in the vertical tray on the RIGHT edge (each "
            "marked 'Move'). To balance the scale you drag ONE tray animal onto "
            "the HIGHER (lighter) pan — the side that 'needs' more weight.\n"
            "Reason step by step, out loud:\n"
            "1. Find the two pans and state which one is physically HIGHER.\n"
            "2. Pick ONE animal from the right-side 'Move' tray.\n"
            "3. The drop target is the CENTRE of that HIGHER pan's platform.\n"
            "Then output exactly one final line and nothing after it:\n"
            "DRAG: sx,sy -> dx,dy\n"
            "where (sx,sy) is the tray animal's centre and (dx,dy) is the centre "
            "of the HIGHER pan, each as fractions of image width/height "
            "(0 = left/top, 1 = right/bottom). If nothing needs dragging, output "
            "'DRAG: none'."
        )
    if ("matching shape" in low or "where it fits" in low or "into place" in low
            or "the place where" in low or "fits" in low):
        # "Drag the matching shape into place" / "drag the element where it fits":
        # one movable object + one outline/slot that matches its silhouette.
        return base + (
            "There is ONE movable object (often highlighted or on the side) and a "
            "target OUTLINE / empty slot elsewhere in the image whose silhouette "
            "matches that object. Drag the movable object into the outline it "
            "fits.\n"
            "Reason step by step: (1) identify the movable object and its shape; "
            "(2) find the outline/hole whose shape matches it; (3) the object's "
            "centre is the source, the outline's centre is the destination.\n"
            "Then output exactly ONE final line and nothing after it:\n"
            "DRAG: sx,sy -> dx,dy\n"
            "as fractions of image width/height (0 = left/top, 1 = right/bottom). "
            "If nothing fits, output 'DRAG: none'."
        )
    return base + (
        "You must work out, for each movable object, where it has to be dragged "
        "so the puzzle is correct (e.g. a puzzle piece into its matching gap, an "
        "icon onto its target slot). Think it through carefully, then for EACH "
        "drag output one line in exactly this format:\n"
        "DRAG: sx,sy -> dx,dy\n"
        "where (sx,sy) is the CENTRE of the object to pick up and (dx,dy) is the "
        "CENTRE of the exact spot to drop it, each as fractions of the image "
        "width and height (0 = left/top, 1 = right/bottom). Be as precise as you "
        "can with the drop location. Output one DRAG line per object and nothing "
        "after the last one. If nothing needs dragging, output 'DRAG: none'."
    )


# --------------------------------------------------------------------------
# Answer parsers (shared)
# --------------------------------------------------------------------------
def _parse_boxes(text: str, num_boxes: int) -> list[int]:
    """
    Pull the box numbers out of the model's reply.

    Prefers an explicit 'ANSWER: ...' line; otherwise falls back to the last
    line that looks like a list of numbers.
    """
    if not text:
        return []

    m = re.search(r"ANSWER\s*:\s*([^\n]*)", text, re.IGNORECASE)
    candidate = m.group(1) if m else None

    if candidate is None:
        for line in reversed(text.strip().splitlines()):
            if re.search(r"\d", line):
                candidate = line
                break

    if candidate is None:
        return []
    if "none" in candidate.lower():
        return []

    nums = [int(n) for n in re.findall(r"\d+", candidate)]
    seen = set()
    boxes = []
    for n in nums:
        if 1 <= n <= num_boxes and n not in seen:
            seen.add(n)
            boxes.append(n)
    return boxes


def _parse_points(text: str) -> list[tuple[float, float]]:
    """Pull normalized (x, y) click points out of the model reply."""
    if not text:
        return []
    pts = []
    for m in re.finditer(r"POINT\s*:\s*\(?\s*([0-9]*\.?[0-9]+)\s*,\s*"
                         r"([0-9]*\.?[0-9]+)", text, re.IGNORECASE):
        x, y = float(m.group(1)), float(m.group(2))
        if 0 <= x <= 1 and 0 <= y <= 1:
            pts.append((x, y))
    return pts


def _parse_drag(text: str) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Pull normalized (source, destination) drag pairs out of the model reply."""
    if not text:
        return []
    pairs = []
    pattern = re.compile(
        r"DRAG\s*:\s*\(?\s*([0-9]*\.?[0-9]+)\s*,\s*([0-9]*\.?[0-9]+)\s*\)?\s*"
        r"(?:->|=>|to)\s*"
        r"\(?\s*([0-9]*\.?[0-9]+)\s*,\s*([0-9]*\.?[0-9]+)",
        re.IGNORECASE,
    )
    for m in pattern.finditer(text):
        sx, sy, dx, dy = (float(v) for v in m.groups())
        if all(0 <= v <= 1 for v in (sx, sy, dx, dy)):
            pairs.append(((sx, sy), (dx, dy)))
    return pairs


# --------------------------------------------------------------------------
# Ollama backend (local qwen3-vl)
# --------------------------------------------------------------------------
def _ollama_chat(image_bytes: bytes, prompt: str) -> str:
    """Send one image+prompt to the local model and return its text reply."""
    client = ollama.Client(host=config.OLLAMA_HOST, timeout=config.VISION_TIMEOUT)
    try:
        response = client.chat(
            model=config.VISION_MODEL,
            messages=[{"role": "user", "content": prompt, "images": [image_bytes]}],
            think=True,  # the model is most accurate in its natural thinking mode
            options={
                "temperature": 0,
                # The model "thinks" at length and the image eats context; give it
                # room so it isn't cut off at the default 4096 window (which yields
                # an empty answer), but bound generation so a runaway instance
                # fails fast and we retry.
                "num_ctx": config.VISION_NUM_CTX,
                "num_predict": config.VISION_NUM_PREDICT,
            },
        )
    except (httpx.ReadTimeout, httpx.TimeoutException):
        # Runaway reasoning on a hard/distorted instance — treat as "no answer"
        # so the caller can refresh to a cleaner challenge.
        return "<timeout>"

    msg = response["message"]
    reply = msg.get("content") or ""
    # Some thinking models leave the final line in `content`; if that's empty,
    # fall back to parsing the reasoning trace.
    if not reply.strip():
        reply = msg.get("thinking") or ""
    return reply


# --------------------------------------------------------------------------
# Public entry points (dispatch to the configured backend)
# --------------------------------------------------------------------------
def _backend_chat(image_bytes: bytes, prompt: str, model: str | None = None) -> str:
    """Route one image+prompt to the configured vision backend.

    `model` optionally overrides the Claude model for this call (used to route
    hard challenge types to a stronger model); ignored by the Ollama backend.
    """
    if config.VISION_BACKEND == "claude":
        import vision_claude  # imported lazily so Ollama users need no SDK
        return vision_claude.chat(image_bytes, prompt, model=model)
    return _ollama_chat(image_bytes, prompt)


def solve(image_bytes: bytes, task_text: str, num_boxes: int) -> tuple[list[int], str]:
    """
    Ask the vision model which grid boxes to click.

    Returns (box_numbers, raw_reply). Box numbers are 1-indexed.
    """
    _before = current_spend()
    reply = _backend_chat(image_bytes, build_grid_prompt(task_text, num_boxes))
    _record_cost("grid", _before)
    return _parse_boxes(reply, num_boxes), reply


def locate(image_bytes: bytes, task_text: str) -> tuple[list[tuple[float, float]], str]:
    """
    Ask the model WHERE to click for a point-and-click challenge.

    Returns a list of normalized (x, y) points (0-1, relative to the given
    image) and the raw reply.
    """
    _before = current_spend()
    reply = _backend_chat(image_bytes, build_point_prompt(task_text))
    _record_cost("point", _before)
    return _parse_points(reply), reply


def locate_drag(
    image_bytes: bytes, task_text: str
) -> tuple[list[tuple[tuple[float, float], tuple[float, float]]], str]:
    """
    Ask the model WHAT to drag WHERE for a drag-and-drop puzzle.

    Returns a list of ((src_x, src_y), (dst_x, dst_y)) normalized pairs (0-1,
    relative to the given image) and the raw reply.
    """
    # Drags are the hardest type; route to the stronger drag model if set.
    model = getattr(config, "CLAUDE_MODEL_DRAG", None)
    _before = current_spend()
    reply = _backend_chat(image_bytes, build_drag_prompt(task_text), model=model)
    _record_cost("drag", _before)
    return _parse_drag(reply), reply


if __name__ == "__main__":
    # Quick manual test against a saved image:
    #   python vision.py <image_path> "<task text>" <num_boxes>
    import sys

    path = sys.argv[1]
    task = sys.argv[2] if len(sys.argv) > 2 else ""
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 9
    with open(path, "rb") as f:
        data = f.read()
    result, raw = solve(data, task, n)
    print(f"----- backend: {config.VISION_BACKEND} -----")
    print("----- raw reply -----")
    print(raw)
    print("----- parsed boxes -----")
    print(result)
