"""Calibrate the point-click path: reach a 'find the X' challenge, screenshot
the canvas, ask the model WHERE to click, click it, and screenshot the result
so we can confirm the click lands on the right object."""
from camoufox.sync_api import Camoufox
import config, vision
from hcaptcha_solver import classify, read_prompt, refresh_challenge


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
        for fr in page.frames:
            if "frame=checkbox" in (fr.url or ""):
                b = fr.locator("#checkbox").bounding_box()
                page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
                break
        page.wait_for_timeout(4000)
        cf = challenge_frame(page)

        prompt = ""
        for _ in range(12):
            page.wait_for_timeout(1200)
            prompt = read_prompt(cf)
            mode, _ = classify(prompt)
            if mode == "point":
                break
            refresh_challenge(page, cf)
        else:
            print("no point challenge")
            return
        print("point challenge:", prompt)

        canvas = cf.locator("canvas").first
        cbox = canvas.bounding_box()
        print("canvas page bbox:", cbox)
        png = canvas.screenshot()
        (config.DEBUG_DIR / "pcal_before.png").write_bytes(png)

        points, raw = vision.locate(png, prompt)
        print("points:", points)
        for nx, ny in points:
            x = cbox["x"] + nx * cbox["width"]
            y = cbox["y"] + ny * cbox["height"]
            print(f"click ({nx:.3f},{ny:.3f}) -> page ({x:.0f},{y:.0f})")
            page.mouse.click(x, y)
            page.wait_for_timeout(400)
        page.wait_for_timeout(600)
        cf.frame_element().screenshot(path=str(config.DEBUG_DIR / "pcal_after.png"))
        print("saved pcal_before.png / pcal_after.png")


if __name__ == "__main__":
    main()
