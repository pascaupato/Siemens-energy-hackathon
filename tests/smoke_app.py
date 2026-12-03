"""Browser smoke test: app loads, every view renders, assistant answers, a job raises alerts, ground receives them, eval page boots."""
import sys, json
from playwright.sync_api import sync_playwright
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
errs = []
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 400, "height": 860}, device_scale_factor=2)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errs.append("app: " + str(e))); pg.on("console", lambda m: m.type == "error" and "status of 401" not in m.text and errs.append("console: " + m.text))  # 401 = the wrong-key check below
    gr = ctx.new_page(); gr.on("pageerror", lambda e: errs.append("ground: " + str(e)))
    pg.goto(BASE + "/"); pg.wait_for_selector("#gate:not([hidden])")          # the key is asked first
    gate_first = pg.is_visible("#gKey")
    pg.fill("#gKey", "k-boss"); pg.press("#gKey", "Enter"); pg.wait_for_selector("#gate", state="hidden")
    gr.goto(BASE + "/ground.html"); pg.wait_for_selector(".verdict")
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
    pg.click("#net"); pg.click("#jobDone"); pg.wait_for_timeout(300)
    print("net:", pg.inner_text("#net")); pg.click("#net"); pg.wait_for_timeout(500)
    pg.click("nav button[data-v=plan]"); pg.click("#planSeg button[data-p=week]"); pg.wait_for_timeout(300); pg.screenshot(path="eval/shot_week.png", full_page=True)
    print("week cells:", pg.locator(".wk td").count())
    wb = pg.inner_text("#weekBrief"); print("week brief:", wb[:110])
    if not ("⚠" in wb or "No site-wide" in wb or "Sin avisos" in wb) or not ("Best day" in wb or "Mejor día" in wb or "No safe window" in wb or "Ninguna ventana" in wb):
        errs.append("week brief (early warnings / best day) missing")
    pg.click("nav button[data-v=set]"); pg.wait_for_timeout(200); pg.screenshot(path="eval/shot_set.png", full_page=True)
    gr.wait_for_timeout(2500); print("ground log:", gr.locator(".ev").count(), "events;", gr.inner_text("#techs")[:120].replace("\n", " "))
    gr.screenshot(path="eval/shot_ground.png", full_page=True)
    # access keys (server started by run_tests.sh with FSA_KEYS ana=k-ana, manager=k-boss)
    def ask(q):
        pg.click("nav button[data-v=ask]"); pg.fill("#q", q); pg.press("#q", "Enter"); pg.wait_for_timeout(300)
        return pg.locator(".msg.ai").all_inner_texts()[-1].replace("\n", " ")
    mgr_tabs = pg.locator("nav button[data-v=plan]").count()
    mgr_ans = ask("¿Quién puede hacer la grúa mañana?")
    gr.evaluate("k => localStorage.setItem('fsa:groundKey', JSON.stringify(k))", "k-boss")   # ground keeps its own key
    gr.reload(); gr.wait_for_timeout(2600); ground_boss = gr.inner_text("#session").lower()
    pg.click("nav button[data-v=set]"); pg.click("#sLogout"); pg.wait_for_selector("#gate:not([hidden])")
    pg.fill("#gKey", "wrong"); pg.click("#gGo"); pg.wait_for_timeout(400); bad = pg.inner_text("#gMsg")
    pg.fill("#gKey", "k-ana"); pg.click("#gGo"); pg.wait_for_timeout(1500)   # a technician on a manager scenario → app reloads on a technician one
    pg.wait_for_selector("#gate", state="hidden"); pg.wait_for_selector(".msg.ai", state="attached")
    scen_ana = pg.evaluate("localStorage.getItem('fsa:scen')")
    tech_tabs = pg.locator("nav button[data-v=plan]").count()
    hello = pg.locator(".msg.ai").all_inner_texts()[0].replace("\n", " ")
    tech_ans = ask("¿Puedo hacer la grúa a las 10?")
    gr.evaluate("k => localStorage.setItem('fsa:groundKey', JSON.stringify(k))", "k-ana")
    gr.reload(); gr.wait_for_timeout(2600); ground_ana = gr.inner_text("#session").lower()
    print(f"keys: gate first {gate_first} | wrong → {bad!r} | manager tab: boss {mgr_tabs}, ana {tech_tabs} | ground: boss {ground_boss!r}, ana {ground_ana!r}")
    print("  boss asks who:", mgr_ans[:120]); print("  ana hello:", hello[:60]); print("  ana asks crane:", tech_ans[:90])
    print("  ana's scenario:", scen_ana)
    if not (scen_ana and any(k in scen_ana for k in ("blade", "inspection"))): errs.append("technician not moved to a technician scenario")
    if not (gate_first and tech_tabs == 0 and mgr_tabs == 1 and "site manager" in ground_boss and any(w in ground_ana for w in ("technician", "técnico", "techniker")) and bad and "Ana" in hello
            and "Carla" in mgr_ans and "Ana" in tech_ans):
        errs.append("access keys / persona: not applied in the UI")
    # review 2: emergency → 112 button on the phone + red banner in ground control; bare "rachas" → asks with a button
    em = ask("me he caído")
    em_btn = pg.locator(".msg.ai").last.locator("button", has_text="112").count()
    gr.wait_for_timeout(2500); banner = gr.inner_text("#banner") if gr.is_visible("#banner") else ""
    ra = ask("rachas"); ra_btn = pg.locator(".msg.ai").last.locator("button").count()
    print(f"emergency: {em[:60]!r} 112-button {em_btn} | ground banner {banner[:50]!r} | 'rachas' → {ra[:50]!r} buttons {ra_btn}")
    if not (em_btn and "112" in em and "EMERGENCY" in banner and ra_btn >= 1):
        errs.append("review 2: emergency / clarify not shown in the UI")
    pg.click("nav button[data-v=set]"); pg.click("#sLogout")
    ev = ctx.new_page(); ev.on("pageerror", lambda e: errs.append("eval: " + str(e))); ev.goto(BASE + "/eval.html"); ev.wait_for_timeout(800)
    print("eval page:", ev.inner_text("#gpu"))
    b.close()
print("ERRORS:", errs or "none")
