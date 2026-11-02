"""
hCaptcha solver driven by Camoufox + a local Ollama vision model.

Flow:
  1. Open the hCaptcha demo page in Camoufox (stealth Firefox).
  2. Find the checkbox via its iframe geometry and click it with a real
     coordinate mouse click (page.mouse), not a selector/element click.
  3. The image challenge renders onto a single <canvas> (modern hCaptcha has no
     per-cell DOM elements). We screenshot the challenge, send it to the
     qwen3-vl model, and get back the grid box numbers to select.
  4. Map each box number -> a pixel location inside the canvas (calibrated grid
     geometry) and click it with a coordinate mouse click.
  5. Click Verify/Next and continue through multi-page challenges until solved.

Non-grid challenge types (drag-to-scale, "click the single object" scenes) are
refreshed past to reach a grid challenge the model can answer with box numbers.
Element geometry (bounding boxes) is only *read* to know where to aim the
cursor; the clicks themselves are coordinate-based.
"""
import io
import platform
import random
import time

import numpy as np
from PIL import Image
from camoufox.sync_api import Camoufox

import config
import vision


# --- hCaptcha iframe markers (cross-origin; geometry still readable) --------
CHECKBOX_FRAME_MARK = "frame=checkbox"
CHALLENGE_FRAME_MARK = "frame=challenge"

CHECKBOX_SEL = "#checkbox"
PROMPT_SEL = ".prompt-text"
CANVAS_SEL = "canvas"
SUBMIT_SEL = ".button-submit"     # the Skip / Next / Verify button
REFRESH_SEL = ".refresh"
TOKEN_SEL = "[name='h-captcha-response'], textarea[name='g-recaptcha-response']"

# --- Supported discrete-tile grid challenges -------------------------------
# Grid geometry is expressed as fractions of the canvas bounding box:
# (fx0, fx1) = horizontal centre of the first and last column,
# (fy0, fy1) = vertical centre of the first and last row.
# These were calibrated live against the demo (see calibrate.py).
GRIDS = {
    "break the pattern": dict(
        rows=5, cols=5,
        fx0=0.235, fx1=0.735, fy0=0.356, fy1=0.915,
        # Crop region (fractions of the canvas) of just the grid tiles, so the
        # model gets a clean grid instead of the distorted background margins.
        crop=(0.17, 0.28, 0.80, 0.99),
    ),
}


def log(msg: str) -> None:
    print(f"[solver] {msg}", flush=True)


# --- Run statistics ---------------------------------------------------------
# Populated per run() so a test harness (see test_runs.py) can estimate accuracy
# per challenge type. None when nobody is collecting.
STATS = None


def _stats_observed(prompt: str, mode) -> None:
    """Record that a challenge prompt was seen (whatever its type)."""
    if STATS is not None and prompt:
        STATS["observed"].append({"prompt": prompt, "mode": mode})


def _stats_attempt(prompt: str, mode, answered: bool) -> None:
    """Record that we tried to answer a supported challenge page."""
    if STATS is not None:
        STATS["attempts"].append(
            {"prompt": prompt, "mode": mode, "answered": answered})


def _rand_delay(a: float, b: float) -> None:
    time.sleep(random.uniform(a, b))


def _frame_by_mark(page, mark: str):
    for fr in page.frames:
        if mark in (fr.url or ""):
            return fr
    return None


def _wait_for_frame(page, mark: str, timeout: float = 20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        fr = _frame_by_mark(page, mark)
        if fr:
            return fr
        page.wait_for_timeout(250)
    return None


def _human_click_xy(page, x: float, y: float) -> None:
    """Move the cursor to (x, y) with slight jitter, then click."""
    jx = x + random.uniform(-2, 2)
    jy = y + random.uniform(-2, 2)
    page.mouse.move(jx, jy, steps=random.randint(8, 20))
    _rand_delay(0.05, 0.18)
    page.mouse.click(jx, jy)


def _human_drag_xy(page, x0: float, y0: float, x1: float, y1: float) -> None:
    """
    Press at (x0, y0) and drag to (x1, y1) along a human-looking path.

    Uses a smooth-step eased speed profile plus a slight perpendicular arc and
    per-step jitter, with small pauses on grab and release — so it reads as a
    hand-driven drag rather than a teleport, which matters for detection.
    """
    # Approach and grab the object.
    page.mouse.move(x0 + random.uniform(-2, 2), y0 + random.uniform(-2, 2),
                    steps=random.randint(8, 16))
    _rand_delay(0.08, 0.2)
    page.mouse.down()
    _rand_delay(0.06, 0.16)

    dx, dy = x1 - x0, y1 - y0
    dist = max(1.0, (dx * dx + dy * dy) ** 0.5)
    # Perpendicular unit vector, used to bow the path outward a little.
    px, py = -dy / dist, dx / dist
    arc = random.uniform(-0.08, 0.08) * dist  # peak lateral offset (px)

    steps = random.randint(22, 38)
    for i in range(1, steps + 1):
        t = i / steps
        ease = t * t * (3 - 2 * t)            # smoothstep: slow-fast-slow
        bow = arc * (4 * t * (1 - t))         # 0 at ends, max in the middle
        x = x0 + dx * ease + px * bow + random.uniform(-1.2, 1.2)
        y = y0 + dy * ease + py * bow + random.uniform(-1.2, 1.2)
        page.mouse.move(x, y)
        time.sleep(random.uniform(0.008, 0.028))

    # Settle exactly on the target, then release.
    page.mouse.move(x1 + random.uniform(-1, 1), y1 + random.uniform(-1, 1),
                    steps=random.randint(3, 7))
    _rand_delay(0.06, 0.16)
    page.mouse.up()


def _center_of(locator):
    box = locator.bounding_box()
    if not box:
        return None
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _click_locator_by_coords(page, locator) -> bool:
    c = _center_of(locator)
    if not c:
        return False
    _human_click_xy(page, *c)
    return True


def read_prompt(frame) -> str:
    try:
        loc = frame.locator(PROMPT_SEL).first
        if loc.count():
            return (loc.inner_text() or "").strip().replace("\n", " ")
    except Exception:
        pass
    return ""


# Prompts that are a drag-and-drop / "slide into position" puzzle: the model
# gives us a source and a destination, and we drag between them. This includes
# the "piece into the gap" family (matching-half, puzzle-piece-in-missing-spot).
DRAG_KEYWORDS = ("drag", "slide", "drop", "move the piece", "into place",
                 "into the correct", "puzzle piece", "missing spot",
                 "matching half")
# Prompts whose mechanic we genuinely can't drive (rotate dials, arrow-stepped
# controls, audio). These are refreshed past.
UNSUPPORTED_KEYWORDS = ("rotate", "use the arrows", "audio")


def classify(prompt: str):
    """
    Route a challenge by its prompt.
    Returns (mode, spec): mode in {"grid", "point", "drag", None}.

    Routing is defensive: known grids and the few genuinely-undrivable mechanics
    are matched explicitly, drag phrasings go to the drag handler, and EVERY
    other prompt defaults to a point/click scene — because the large majority of
    hCaptcha challenges are "click/select the matching things", and new wordings
    appear constantly. A wrong default just fails that page and we refresh.
    """
    p = prompt.lower()
    if not p:
        return None, None
    for key, spec in GRIDS.items():            # discrete-tile grids
        if key in p:
            return "grid", spec
    if any(k in p for k in UNSUPPORTED_KEYWORDS):
        return None, None
    if any(k in p for k in DRAG_KEYWORDS):      # drag-and-drop puzzles
        return "drag", None
    return "point", None                        # default: click/select scene


def grid_cell_centers(canvas_box, spec):
    """Dict: box number (1-indexed, row-major) -> (page_x, page_y)."""
    rows, cols = spec["rows"], spec["cols"]
    xs = np.linspace(spec["fx0"], spec["fx1"], cols)
    ys = np.linspace(spec["fy0"], spec["fy1"], rows)
    centers = {}
    k = 1
    for r in range(rows):
        for c in range(cols):
            centers[k] = (
                canvas_box["x"] + xs[c] * canvas_box["width"],
                canvas_box["y"] + ys[r] * canvas_box["height"],
            )
            k += 1
    return centers


def click_checkbox(page) -> bool:
    frame = _wait_for_frame(page, CHECKBOX_FRAME_MARK, timeout=25)
    if not frame:
        log("Could not find the hCaptcha checkbox frame.")
        return False
    checkbox = frame.locator(CHECKBOX_SEL)
    try:
        checkbox.wait_for(state="visible", timeout=10000)
    except Exception:
        pass
    # Scroll the widget into view: on real pages (e.g. hcaptcha.com/publisher)
    # the checkbox can sit below the fold, so a coordinate click would miss.
    try:
        frame.frame_element().scroll_into_view_if_needed(timeout=5000)
        page.wait_for_timeout(300)
    except Exception:
        pass
    c = _center_of(checkbox)
    if not c:
        log("Checkbox has no geometry.")
        return False
    log(f"Clicking checkbox at ({c[0]:.0f}, {c[1]:.0f})")
    _human_click_xy(page, *c)
    return True


def is_solved(page) -> bool:
    try:
        el = page.locator(TOKEN_SEL).first
        val = el.get_attribute("value")
        if not val:
            try:
                val = el.input_value()
            except Exception:
                val = ""
        return bool(val and len(val) > 30)
    except Exception:
        return False


def refresh_challenge(page, frame) -> None:
    try:
        r = frame.locator(REFRESH_SEL).first
        if r.count():
            _click_locator_by_coords(page, r)
            page.wait_for_timeout(1200)
    except Exception as e:
        log(f"refresh failed: {e}")


def challenge_visible(frame) -> bool:
    """True if the challenge frame is actually showing a challenge canvas."""
    try:
        cv = frame.locator(CANVAS_SEL).first
        if not cv.count():
            return False
        box = cv.bounding_box()
        return bool(box and box["width"] > 50 and box["height"] > 50)
    except Exception:
        return False


def seek_challenge(page, frame, max_refresh: int):
    """
    Refresh until we land on a challenge we can handle.
    Returns (mode, spec, prompt); mode is None if none found.
    """
    last = ""
    # Test-only: bias sampling toward drag challenges to stress-test them.
    prefer_drag = getattr(config, "PREFER_DRAG", False)
    last_supported = (None, None, "")
    for i in range(max_refresh + 1):
        page.wait_for_timeout(1000)
        prompt = read_prompt(frame)
        last = prompt or last
        mode, spec = classify(prompt)
        _stats_observed(prompt, mode)
        if mode == "drag":
            log(f"Drag-and-drop challenge: '{prompt}'")
            return mode, spec, prompt
        if mode in ("grid", "point"):
            if prefer_drag and i < max_refresh:
                # Remember it (fallback) but keep refreshing to reach a drag.
                last_supported = (mode, spec, prompt)
                log(f"prefer-drag: skipping {mode} '{prompt}' to seek a drag "
                    f"({i + 1}/{max_refresh})")
                refresh_challenge(page, frame)
                continue
            if mode == "grid":
                log(f"Grid challenge: '{prompt}' ({spec['rows']}x{spec['cols']})")
            else:
                log(f"Point-click challenge: '{prompt}'")
            return mode, spec, prompt
        if prompt:
            log(f"Unsupported challenge: '{prompt}' -> refreshing "
                f"({i + 1}/{max_refresh})")
        if i < max_refresh:
            refresh_challenge(page, frame)
    # Exhausted refreshes: fall back to any supported non-drag we saw.
    if last_supported[0]:
        return last_supported
    return None, None, last


def _crop_grid(canvas_png: bytes, spec) -> bytes:
    """Crop the canvas screenshot to just the grid tiles (cleaner for the model)."""
    crop = spec.get("crop")
    if not crop:
        return canvas_png
    im = Image.open(io.BytesIO(canvas_png))
    w, h = im.size
    cx0, cy0, cx1, cy1 = crop
    im = im.crop((int(cx0 * w), int(cy0 * h), int(cx1 * w), int(cy1 * h)))
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def solve_grid_page(page, frame, spec, prompt, tag) -> bool:
    """Screenshot the grid, ask the model, click the chosen cells + submit.

    Returns True if an answer was submitted, False if the model gave no answer
    (so the caller can refresh to a cleaner challenge).
    """
    canvas = frame.locator(CANVAS_SEL).first
    canvas_box = canvas.bounding_box()
    if not canvas_box:
        log("No canvas geometry.")
        return False

    # Screenshot the canvas and crop to just the grid tiles for the model.
    try:
        canvas_png = canvas.screenshot()
    except Exception as e:
        log(f"canvas screenshot failed ({e}); using frame element.")
        canvas_png = frame.frame_element().screenshot()
    grid_png = _crop_grid(canvas_png, spec)
    if config.SAVE_DEBUG:
        (config.DEBUG_DIR / f"grid_{tag}.png").write_bytes(grid_png)

    num_boxes = spec["rows"] * spec["cols"]
    log(f"Asking model ({num_boxes} boxes); this can take ~1-4 min...")
    boxes, raw = vision.solve(grid_png, prompt, num_boxes)
    log(f"Model -> {boxes}")
    if config.SAVE_DEBUG:
        (config.DEBUG_DIR / f"answer_{tag}.txt").write_text(
            f"prompt: {prompt}\nboxes: {boxes}\n\n--- raw ---\n{raw}")

    if not boxes:
        log("Model returned no boxes (cut off / runaway).")
        return False

    centers = grid_cell_centers(canvas_box, spec)
    for b in boxes:
        if b not in centers:
            continue
        x, y = centers[b]
        log(f"Clicking box {b} at ({x:.0f}, {y:.0f})")
        _human_click_xy(page, x, y)
        _rand_delay(0.2, 0.5)

    _rand_delay(0.3, 0.7)
    submit = frame.locator(SUBMIT_SEL).first
    if submit.count():
        log("Clicking Verify/Next")
        _click_locator_by_coords(page, submit)
    return True


def solve_point_page(page, frame, prompt, tag) -> bool:
    """Screenshot the scene, ask the model WHERE to click, click there + submit.

    Returns True if an answer was submitted, False if the model gave no point.
    """
    canvas = frame.locator(CANVAS_SEL).first
    canvas_box = canvas.bounding_box()
    if not canvas_box:
        log("No canvas geometry.")
        return False
    try:
        scene_png = canvas.screenshot()
    except Exception as e:
        log(f"canvas screenshot failed ({e}); using frame element.")
        scene_png = frame.frame_element().screenshot()
    if config.SAVE_DEBUG:
        (config.DEBUG_DIR / f"point_{tag}.png").write_bytes(scene_png)

    log("Asking model WHERE to click; this can take ~1-3 min...")
    points, raw = vision.locate(scene_png, prompt)
    log(f"Model -> {[(round(x, 3), round(y, 3)) for x, y in points]}")
    if config.SAVE_DEBUG:
        (config.DEBUG_DIR / f"answer_{tag}.txt").write_text(
            f"prompt: {prompt}\npoints: {points}\n\n--- raw ---\n{raw}")

    if not points:
        log("Model returned no point (cut off / runaway).")
        return False

    for (nx, ny) in points:
        x = canvas_box["x"] + nx * canvas_box["width"]
        y = canvas_box["y"] + ny * canvas_box["height"]
        log(f"Clicking point ({nx:.3f},{ny:.3f}) -> page ({x:.0f},{y:.0f})")
        _human_click_xy(page, x, y)
        _rand_delay(0.2, 0.5)

    _rand_delay(0.3, 0.7)
    submit = frame.locator(SUBMIT_SEL).first
    if submit.count():
        log("Clicking Verify/Next")
        _click_locator_by_coords(page, submit)
    return True


def solve_drag_page(page, frame, prompt, tag) -> bool:
    """Screenshot the puzzle, ask the model WHAT to drag WHERE, drag + submit.

    Returns True if an answer was submitted, False if the model gave no drag
    (so the caller can refresh to a cleaner challenge).
    """
    canvas = frame.locator(CANVAS_SEL).first
    canvas_box = canvas.bounding_box()
    if not canvas_box:
        log("No canvas geometry.")
        return False
    try:
        scene_png = canvas.screenshot()
    except Exception as e:
        log(f"canvas screenshot failed ({e}); using frame element.")
        scene_png = frame.frame_element().screenshot()
    if config.SAVE_DEBUG:
        (config.DEBUG_DIR / f"drag_{tag}.png").write_bytes(scene_png)

    log("Asking model WHAT to drag WHERE; this can take a little while...")
    drags, raw = vision.locate_drag(scene_png, prompt)
    log(f"Model -> {[((round(s[0], 3), round(s[1], 3)), (round(d[0], 3), round(d[1], 3))) for s, d in drags]}")
    if config.SAVE_DEBUG:
        (config.DEBUG_DIR / f"answer_{tag}.txt").write_text(
            f"prompt: {prompt}\ndrags: {drags}\n\n--- raw ---\n{raw}")

    if not drags:
        log("Model returned no drag (cut off / runaway / unreadable).")
        return False

    for (sx, sy), (dx, dy) in drags:
        x0 = canvas_box["x"] + sx * canvas_box["width"]
        y0 = canvas_box["y"] + sy * canvas_box["height"]
        x1 = canvas_box["x"] + dx * canvas_box["width"]
        y1 = canvas_box["y"] + dy * canvas_box["height"]
        log(f"Dragging ({sx:.3f},{sy:.3f})->({dx:.3f},{dy:.3f}) "
            f"page ({x0:.0f},{y0:.0f})->({x1:.0f},{y1:.0f})")
        _human_drag_xy(page, x0, y0, x1, y1)
        _rand_delay(0.3, 0.7)

    _rand_delay(0.3, 0.7)
    submit = frame.locator(SUBMIT_SEL).first
    if submit.count():
        log("Clicking Verify/Next")
        _click_locator_by_coords(page, submit)
    return True


def solve(page) -> bool:
    if not click_checkbox(page):
        return False

    page.wait_for_timeout(2500)
    if is_solved(page):
        log("Passed directly from the checkbox (no challenge).")
        return True

    frame = _wait_for_frame(page, CHALLENGE_FRAME_MARK, timeout=12)
    if not frame:
        return is_solved(page)

    for i in range(config.MAX_CHALLENGE_PAGES):
        # Wait for a challenge to be visible (challenges re-render after a
        # refresh / page advance, so allow a generous settle window).
        deadline = time.time() + 15
        while time.time() < deadline and not challenge_visible(frame):
            page.wait_for_timeout(300)
            if is_solved(page):
                return True
        if is_solved(page):
            return True
        if not challenge_visible(frame):
            log("No visible challenge after waiting; assuming done.")
            break

        mode, spec, prompt = seek_challenge(page, frame, config.MAX_REFRESH)
        if not mode:
            log(f"Could not reach a supported challenge (last: '{prompt}').")
            return is_solved(page)

        if mode == "grid":
            answered = solve_grid_page(page, frame, spec, prompt, tag=f"p{i + 1}")
        elif mode == "drag":
            answered = solve_drag_page(page, frame, prompt, tag=f"p{i + 1}")
        else:  # point
            answered = solve_point_page(page, frame, prompt, tag=f"p{i + 1}")
        _stats_attempt(prompt, mode, answered)

        if not answered:
            # Model couldn't read this instance; refresh to a cleaner one.
            log("Refreshing to a new challenge instance.")
            refresh_challenge(page, frame)
            continue
        page.wait_for_timeout(2800)

        if is_solved(page):
            log(f"Solved after {i + 1} page(s). ✅")
            return True
        log("Not solved yet; checking for another page...")

    return is_solved(page)


def run(url: str | None = None) -> bool:
    global STATS
    STATS = {"observed": [], "attempts": [], "solved": False}
    log("Launching Camoufox...")
    cf_kwargs = dict(headless=config.HEADLESS, humanize=config.HUMANIZE)
    if getattr(config, "LOCALE", None):
        # Pin language so hCaptcha serves English prompts (keyword routing).
        cf_kwargs["locale"] = config.LOCALE
    # Pin the fingerprint OS to the real host so fonts resolve (no tofu glyphs).
    cf_os = getattr(config, "CAMOUFOX_OS", None) or {
        "Darwin": "macos", "Windows": "windows", "Linux": "linux",
    }.get(platform.system(), "macos")
    cf_kwargs["os"] = cf_os
    with Camoufox(**cf_kwargs) as browser:
        page = browser.new_page()
        page.set_viewport_size({"width": 1280, "height": 900})
        target = url or config.DEMO_URL
        if getattr(config, "HL", None):
            # Insert ?hl= before any #fragment so the URL stays valid.
            base, sep_hash, frag = target.partition("#")
            qsep = "&" if "?" in base else "?"
            base = f"{base}{qsep}hl={config.HL}"
            target = base + (sep_hash + frag if sep_hash else "")
        log(f"Opening {target}")
        page.goto(target, wait_until="load")
        page.wait_for_timeout(2000)

        success = False
        for attempt in range(1, config.MAX_ATTEMPTS + 1):
            log(f"=== Attempt {attempt}/{config.MAX_ATTEMPTS} ===")
            try:
                success = solve(page)
            except Exception as e:
                log(f"Attempt error: {e}")
                success = False
            if success:
                break
            page.wait_for_timeout(1500)

        if config.SAVE_DEBUG:
            page.screenshot(path=str(config.DEBUG_DIR / "final_state.png"))
        log(f"RESULT: {'SUCCESS ✅' if success else 'NOT SOLVED ❌'}")
        STATS["solved"] = success

        leave_open = getattr(config, "LEAVE_OPEN_SECONDS", 8)
        if not config.HEADLESS and leave_open > 0:
            log(f"Leaving the browser open {leave_open}s so you can see the result...")
            page.wait_for_timeout(int(leave_open * 1000))
        return success


if __name__ == "__main__":
    run()
