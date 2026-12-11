"""Record an ~85 s walkthrough of the live Before You Buy cards (Playwright screen capture)."""
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://simsue-labs.github.io/beforeyoubuy/"
OUT = Path(__file__).resolve().parent / "raw"
OUT.mkdir(exist_ok=True)


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  record_video_dir=str(OUT),
                                  record_video_size={"width": 1440, "height": 900})
        page = ctx.new_page()

        page.goto(BASE, wait_until="load")
        page.wait_for_timeout(4500)                 # gallery headline + first cards
        page.mouse.wheel(0, 330)
        page.wait_for_timeout(2600)                 # lower half of the list
        page.mouse.wheel(0, 300)
        page.wait_for_timeout(2600)                 # ALON row + footer

        page.goto(BASE + "alon.html", wait_until="load")
        page.wait_for_timeout(4200)                 # verdict + four cards
        page.mouse.wheel(0, 640)
        page.wait_for_timeout(4200)                 # flags list, each with its cost

        page.goto(BASE + "jup.html", wait_until="load")
        page.wait_for_timeout(4200)
        page.mouse.wheel(0, 560)
        page.wait_for_timeout(3600)                 # flags
        page.mouse.wheel(0, 620)
        page.wait_for_timeout(4200)                 # every number + source

        page.goto(BASE + "jellyjelly.html", wait_until="load")
        page.wait_for_timeout(4200)                 # 82% top 10
        page.mouse.wheel(0, 600)
        page.wait_for_timeout(3400)

        ctx.close()
        browser.close()
    for f in OUT.glob("*.webm"):
        print(f, f.stat().st_size)


if __name__ == "__main__":
    main()
