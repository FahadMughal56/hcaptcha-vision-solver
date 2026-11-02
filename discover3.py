"""Refresh until a grid-type challenge appears, then dump the challenge frame's
DOM tree (tags, classes, sizes) so we can find the real clickable cells."""
from camoufox.sync_api import Camoufox
import config

GRID_PROMPTS = ("break the pattern", "egg-laying", "fully hidden",
                "click each image", "containing")

JS_DUMP = r"""
() => {
  function rect(el){const r=el.getBoundingClientRect();
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};}
  function walk(el, depth){
    if(depth>6) return [];
    let out=[];
    const r=rect(el);
    if(r.w<2||r.h<2) {}
    const cls=(el.className&&el.className.baseVal!==undefined)?el.className.baseVal:(el.className||"");
    out.push({d:depth, tag:el.tagName.toLowerCase(), cls:String(cls).slice(0,60), r:r,
              nchild:el.children.length});
    for(const c of el.children) out=out.concat(walk(c, depth+1));
    return out;
  }
  const root=document.querySelector('.challenge')||document.body;
  return walk(root,0);
}
"""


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

        found = False
        for i in range(12):
            page.wait_for_timeout(1500)
            loc = cf.locator(".prompt-text").first
            prompt = (loc.inner_text() if loc.count() else "") or ""
            prompt = prompt.strip().replace("\n", " ")
            if any(k in prompt.lower() for k in GRID_PROMPTS):
                print(f"GRID challenge found: {prompt!r}")
                found = True
                break
            print(f"skip {prompt!r}")
            r = cf.locator(".refresh").first
            rb = r.bounding_box() if r.count() else None
            if rb:
                page.mouse.click(rb["x"] + rb["width"] / 2, rb["y"] + rb["height"] / 2)

        if not found:
            print("no grid challenge found in 12 tries")
            return

        page.wait_for_timeout(1500)
        cf.frame_element().screenshot(path=str(config.DEBUG_DIR / "grid_challenge.png"))
        nodes = cf.evaluate(JS_DUMP)
        print(f"\n--- DOM tree ({len(nodes)} nodes) ---")
        for n in nodes:
            indent = "  " * n["d"]
            r = n["r"]
            print(f"{indent}{n['tag']}.{n['cls']}  [{r['x']},{r['y']} {r['w']}x{r['h']}] "
                  f"ch={n['nchild']}")


if __name__ == "__main__":
    main()
