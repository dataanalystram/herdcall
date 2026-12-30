"""Screenshots (desktop + mobile) of landing and dashboard, and the aha call through the simulator.

usage: BASE_URL=... python e2e/shots.py OUTDIR
"""
import os
import sys
import time

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
OUT = sys.argv[1] if len(sys.argv) > 1 else "shots"
os.makedirs(OUT, exist_ok=True)
CHROME = os.environ.get("CHROME", "/usr/bin/chromium")


def run():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME if os.path.exists(CHROME) else None,
                              args=["--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"])
        for name, vp, mobile in (("desktop", {"width": 1440, "height": 900}, False),
                                 ("mobile", {"width": 390, "height": 844}, True)):
            ctx = b.new_context(viewport=vp, is_mobile=mobile, device_scale_factor=1, timezone_id="Europe/Dublin")
            pg = ctx.new_page()
            pg.goto(BASE + "/", wait_until="load")
            pg.wait_for_timeout(1500)
            pg.screenshot(path=f"{OUT}/landing-{name}.png", full_page=True)
            pg.goto(BASE + "/app", wait_until="load")
            pg.wait_for_timeout(1200)
            pg.screenshot(path=f"{OUT}/dashboard-{name}.png", full_page=True)
            if name == "desktop":
                pg.get_by_role("button", name="Ring HerdCall").click()
                pg.wait_for_timeout(2500)
                for line in ("Fifty-two got twenty mils of Pen and Strep, no, thirty", "Yes"):
                    pg.get_by_label("Say something to HerdCall").fill(line)
                    pg.get_by_role("button", name="Send").click()
                    pg.wait_for_timeout(3500)
                pg.screenshot(path=f"{OUT}/dashboard-after-call-{name}.png", full_page=True)
            ctx.close()
        b.close()


if __name__ == "__main__":
    t = time.time()
    run()
    print("shots ok", round(time.time() - t, 1), "s ->", OUT)
