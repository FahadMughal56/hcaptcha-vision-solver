"""
Empirical calibration for canvas-rendered hCaptcha grids.

Gets a 5x5 'break the pattern' challenge, fetches the canvas page-geometry,
then clicks the main diagonal cells using a grid hypothesis expressed as
fractions of the canvas. Screenshots before/after so we can SEE whether the
clicked cells line up with hCaptcha's selection highlight, and adjust the
fractions in GRID_FRAC below.
"""
import sys
from camoufox.sync_api import Camoufox
import config

# Grid region as fractions of the canvas box (x0,y0 = top-left of first-cell
# centers; x1,y1 = center of last cell), tune these from the screenshots.
GRID_FRAC = dict(fx0=0.235, fx1=0.735, fy0=0.356, fy1=0.915)

GRID_PROMPTS = ("break the pattern",)


def challenge_frame(page):
    for fr in page.frames:
        if "frame=challenge" in (fr.url or ""):
            return fr
    return None


def cell_centers(cbox, n, frac):
    """Return dict box_number -> (page_x, page_y) for an n x n grid."""
    import numpy as np
    xs = np.linspace(frac["fx0"], frac["fx1"], n)
    ys = np.linspace(frac["fy0"], frac["fy1"], n)
    out = {}
    k = 1
    for r in range(n):
        for c in range(n):
            px = cbox["x"] + xs[c] * cbox["width"]
            py = cbox["y"] + ys[r] * cbox["height"]
            out[k] = (px, py)
            k += 1
    return out


def main():
    diag = [int(x) for x in (sys.argv[1].split(",") if len(sys.argv) > 1
                             else ["1", "7", "13", "19", "25"])]
    with Camoufox(headless=config.HEADLESS, humanize=config.HUMANIZE) as browser:
        page = browser.new_page()
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(config.DEMO_URL, wait_until="load")
        page.wait_for_timeout(2500)
        for fr in page.frames:
            if "frame=checkbox" in (fr.url or ""):
                b = fr.locator("#checkbox").bounding_box()
                page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
                break
        page.wait_for_timeout(4000)
        cf = challenge_frame(page)

        for i in range(12):
            page.wait_for_timeout(1200)
            loc = cf.locator(".prompt-text").first
            prompt = ((loc.inner_text() if loc.count() else "") or "").strip()
            if any(k in prompt.lower() for k in GRID_PROMPTS):
                print("got:", prompt)
                break
            r = cf.locator(".refresh").first
            rb = r.bounding_box() if r.count() else None
            if rb:
                page.mouse.click(rb["x"] + rb["width"] / 2, rb["y"] + rb["height"] / 2)
        else:
            print("no 5x5 challenge")
            return

        page.wait_for_timeout(1000)
        cbox = cf.locator("canvas").bounding_box()
        print("canvas page bbox:", cbox)
        cf.frame_element().screenshot(path=str(config.DEBUG_DIR / "cal_before.png"))

        centers = cell_centers(cbox, 5, GRID_FRAC)
        for b in diag:
            x, y = centers[b]
            print(f"click cell {b} at page ({x:.1f},{y:.1f})")
            page.mouse.click(x, y)
            page.wait_for_timeout(400)

        page.wait_for_timeout(600)
        cf.frame_element().screenshot(path=str(config.DEBUG_DIR / "cal_after.png"))
        print("saved cal_before.png / cal_after.png")


if __name__ == "__main__":
    main()
