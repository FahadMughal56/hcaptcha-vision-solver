"""
One-off DOM discovery helper.

Opens the demo page, clicks the checkbox, then dumps the live iframe structure
and the real selectors/counts for the challenge so we can confirm (and if needed
adjust) the selectors used in hcaptcha_solver.py. Saves screenshots to debug/.
"""
import time

from camoufox.sync_api import Camoufox

import config


def dump_frames(page, tag):
    print(f"\n===== FRAMES ({tag}) =====")
    for i, fr in enumerate(page.frames):
        print(f"[{i}] name={fr.name!r}")
        print(f"     url={fr.url}")


def probe(page, fr, label):
    print(f"\n--- probing {label} frame ---")
    for sel in ["#checkbox", ".prompt-text", ".challenge-prompt h2", ".task-image",
                ".task", ".challenge-answer", ".button-submit", ".refresh",
                ".challenge-view", ".examples", ".image"]:
        try:
            c = fr.locator(sel).count()
        except Exception as e:
            c = f"err({e})"
        if c:
            print(f"   {sel:>22} -> {c}")


def main():
    with Camoufox(headless=config.HEADLESS, humanize=config.HUMANIZE) as browser:
        page = browser.new_page()
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(config.DEMO_URL, wait_until="load")
        page.wait_for_timeout(2500)
        dump_frames(page, "after load")
        page.screenshot(path=str(config.DEBUG_DIR / "discover_01_loaded.png"))

        # Click checkbox via its frame geometry.
        checkbox_fr = None
        for fr in page.frames:
            if "frame=checkbox" in (fr.url or ""):
                checkbox_fr = fr
                break
        if checkbox_fr:
            probe(page, checkbox_fr, "checkbox")
            box = checkbox_fr.locator("#checkbox").bounding_box()
            print("checkbox bbox:", box)
            if box:
                page.mouse.click(box["x"] + box["width"] / 2,
                                 box["y"] + box["height"] / 2)
        else:
            print("!! no checkbox frame found")

        page.wait_for_timeout(4000)
        dump_frames(page, "after checkbox click")
        page.screenshot(path=str(config.DEBUG_DIR / "discover_02_afterclick.png"))

        challenge_fr = None
        for fr in page.frames:
            if "frame=challenge" in (fr.url or ""):
                challenge_fr = fr
                break
        if challenge_fr:
            probe(page, challenge_fr, "challenge")
            try:
                el = challenge_fr.frame_element()
                el.screenshot(path=str(config.DEBUG_DIR / "discover_03_challenge.png"))
                print("saved challenge screenshot")
            except Exception as e:
                print("challenge screenshot error:", e)
            # Print prompt text if present.
            for sel in [".prompt-text", ".challenge-prompt"]:
                loc = challenge_fr.locator(sel).first
                if loc.count():
                    print(f"prompt via {sel!r}: {loc.inner_text()!r}")
        else:
            print("!! no challenge frame (maybe passed directly)")

        page.wait_for_timeout(3000)


if __name__ == "__main__":
    main()
