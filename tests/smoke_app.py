"""Browser smoke test: app loads, every view renders, assistant answers, a job raises alerts, ground receives them, eval page boots."""
import sys, json
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
errs = []
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 400, "height": 860}, device_scale_factor=2)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append("app: " + str(e))); pg.on("console", lambda m: m.type == "error" and errs.append("console: " + m.text))
    gr = ctx.new_page(); gr.on("pageerror", lambda e: errs.append("ground: " + str(e)))
    gr.goto(BASE + "/ground.html"); pg.goto(BASE + "/"); pg.wait_for_selector(".verdict")
    pg.screenshot(path="eval/shot_check.png", full_page=True)
    print("verdict:", pg.inner_text(".verdict .status"), "|", pg.inner_text(".vtext")[:140])
    pg.click("[data-id=blade_delamination]"); pg.wait_for_timeout(200); print("delam:", pg.inner_text(".verdict .status"))
    pg.click("nav button[data-v=ask]")
    for q in ["¿Puedo hacer la inspección a las 10?", "When can we swap the blade?", "Wie ist das Wetter jetzt?", "esty abjo"]:
        pg.fill("#q", q); pg.press("#q", "Enter"); pg.wait_for_timeout(300)
    msgs = pg.locator(".msg.ai").all_inner_texts(); print("assistant:", *[m[:150].replace("\n", " ") for m in msgs[-4:]], sep="\n  ")
    pg.screenshot(path="eval/shot_ask.png", full_page=True)
    # start a GO job and fast-forward the clock
    pg.click("nav button[data-v=check]"); pg.click("[data-id=inspection]"); pg.wait_for_timeout(200)
    pg.click("#startJob"); pg.click("#speed button[data-s='600']"); pg.wait_for_timeout(9000)
    print("jobbar:", pg.inner_text("#jobbar")[:200].replace("\n", " "))
    pg.click("#net"); pg.click("#jbDown"); pg.wait_for_timeout(300)
    print("net:", pg.inner_text("#net")); pg.click("#net"); pg.wait_for_timeout(500)
    pg.click("nav button[data-v=plan]"); pg.click("#planSeg button[data-p=week]"); pg.wait_for_timeout(300); pg.screenshot(path="eval/shot_week.png", full_page=True)
    print("week cells:", pg.locator(".wk td").count())
    pg.click("nav button[data-v=set]"); pg.wait_for_timeout(200); pg.screenshot(path="eval/shot_set.png", full_page=True)
    gr.wait_for_timeout(2500); print("ground log:", gr.locator(".ev").count(), "events;", gr.inner_text("#techs")[:120].replace("\n", " "))
    gr.screenshot(path="eval/shot_ground.png", full_page=True)
    ev = ctx.new_page(); ev.on("pageerror", lambda e: errs.append("eval: " + str(e))); ev.goto(BASE + "/eval.html"); ev.wait_for_timeout(800)
    print("eval page:", ev.inner_text("#gpu"))
    b.close()
print("ERRORS:", errs or "none")
