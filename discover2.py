"""Probe challenge-type distribution: click checkbox, then refresh N times and
record each challenge's prompt + grid-cell count + a screenshot."""
from camoufox.sync_api import Camoufox
import config


def challenge_frame(page):
    for fr in page.frames:
        if "frame=challenge" in (fr.url or ""):
            return fr
    return None


def main():
    with Camoufox(headless=config.HEADLESS, humanize=config.HUMANIZE) as browser:
        page = browser.new_page()
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(config.DEMO_URL, wait_until="load")
        page.wait_for_timeout(2500)

        # click checkbox
        for fr in page.frames:
            if "frame=checkbox" in (fr.url or ""):
                b = fr.locator("#checkbox").bounding_box()
                page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
                break
        page.wait_for_timeout(4000)

        cf = challenge_frame(page)
        if not cf:
            print("no challenge frame")
            return

        for i in range(8):
            page.wait_for_timeout(1500)
            prompt = ""
            loc = cf.locator(".prompt-text").first
            if loc.count():
                prompt = (loc.inner_text() or "").strip().replace("\n", " ")
            counts = {}
            for sel in [".task-image", ".task", ".challenge-answer", ".image",
                        ".draggable", ".slot"]:
                try:
                    c = cf.locator(sel).count()
                except Exception:
                    c = 0
                if c:
                    counts[sel] = c
            grid = counts.get(".task-image") or counts.get(".task") or 0
            kind = "GRID" if grid in (9, 16, 25) else "other"
            print(f"[{i}] {kind:5} prompt={prompt!r} counts={counts}")
            try:
                cf.frame_element().screenshot(
                    path=str(config.DEBUG_DIR / f"probe_{i}_{kind}.png"))
            except Exception as e:
                print("   shot err:", e)
            # refresh to get a new challenge
            r = cf.locator(".refresh").first
            rb = r.bounding_box() if r.count() else None
            if rb:
                page.mouse.click(rb["x"] + rb["width"] / 2, rb["y"] + rb["height"] / 2)
            else:
                print("   no refresh button")
                break


if __name__ == "__main__":
    main()
