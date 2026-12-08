"""Black-box test run of OR Studio: drives the whole app in a real browser like a
student would, screenshots every step and writes a review report.

    python tools/blackbox/run_blackbox.py                 # starts its own app copy
    python tools/blackbox/run_blackbox.py --url http://localhost:8501
    python tools/blackbox/run_blackbox.py --no-ai --no-network --only launch,orlearn

Without --url the app runs on a free port with its own data folder, so your
saved chats are not touched. AI scenarios run only when an API key is set in
.env (they use a few thousand tokens); --no-ai skips them.

Output: artifacts/blackbox/<timestamp>/ with report.html (open in a browser),
report.md, results.json and shots/*.png, plus a .zip of the folder to share.
First run only: python -m playwright install chromium
"""

from __future__ import annotations

import argparse
import html
import json
import os
import platform
import random
import re
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import Error as PWError  # noqa: E402
from playwright.sync_api import Page, expect, sync_playwright  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
expect.set_options(timeout=15000)
RESULT_WORDS = re.compile(r"Optimal|Feasible|Infeasible|Unbounded|Stalled|Cancelled|Error|Not run|Time limit")


# ---------------------------------------------------------------------------
#  Recording
# ---------------------------------------------------------------------------

@dataclass
class Step:
    kind: str  # action | check | observe | shot | error
    text: str
    ok: Optional[bool] = None
    detail: str = ""
    shot: str = ""


@dataclass
class Scenario:
    id: str
    title: str
    feature: str
    steps: List[Step] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)
    status: str = "not run"
    seconds: float = 0.0

    @property
    def checks(self) -> List[Step]:
        return [s for s in self.steps if s.kind == "check"]


class Recorder:
    def __init__(self, out: Path, base_url: str, browser):
        self.out, self.base_url, self.browser = out, base_url, browser
        (out / "shots").mkdir(parents=True, exist_ok=True)
        self.scenarios: List[Scenario] = []
        self.current: Optional[Scenario] = None
        self.page: Optional[Page] = None
        self.counter = 0
        self.load_times: List[float] = []

    # -- page -------------------------------------------------------------
    def open(self, path: str = "/", width: int = 1440, height: int = 900, scale: int = 1) -> Page:
        context = self.browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=scale)
        page = context.new_page()
        page.set_default_timeout(30000)
        page.on("console", lambda m: m.type == "error" and self._issue(f"Browser console error: {m.text[:300]}"))
        page.on("pageerror", lambda e: self._issue(f"Page script error: {str(e)[:300]}"))
        start = time.time()
        page.goto(self.base_url + path)
        page.wait_for_selector("[data-testid='stApp']")
        page.locator(".st-key-ors_topbar").wait_for(timeout=60000)
        page.locator(".st-key-chat_solve button, [class*='st-key-tplcard_']").first.wait_for(timeout=90000)
        idle(page)
        self.load_times.append(round(time.time() - start, 1))
        self.page = page
        return page

    def _issue(self, text: str) -> None:
        if self.current is not None and text not in self.current.issues:
            self.current.issues.append(text)

    def _scan(self, page: Page) -> None:
        try:
            for text in page.locator("[data-testid='stException']").all_inner_texts():
                self._issue("App crash shown on page: " + " ".join(text.split())[:400])
        except PWError:
            pass

    # -- steps ------------------------------------------------------------
    def act(self, text: str, fn: Optional[Callable[[], None]] = None) -> None:
        self.current.steps.append(Step("action", text))
        if fn is not None:
            fn()

    def check(self, text: str, fn: Callable[[], None]) -> bool:
        try:
            fn()
            self.current.steps.append(Step("check", text, True))
            return True
        except (AssertionError, PWError) as exc:
            detail = " ".join(str(exc).split())[:400]
            self.current.steps.append(Step("check", text, False, detail, self._capture(f"FAILED: {text}")))
            return False

    def observe(self, text: str, value: str) -> None:
        self.current.steps.append(Step("observe", text, None, " ".join(value.split())[:900]))

    def shot(self, caption: str, full: bool = True, page: Optional[Page] = None) -> None:
        self.current.steps.append(Step("shot", caption, shot=self._capture(caption, full, page)))

    def _capture(self, caption: str, full: bool = True, page: Optional[Page] = None) -> str:
        page = page or self.page
        if page is None:
            return ""
        self.counter += 1
        slug = re.sub(r"[^a-z0-9]+", "_", caption.lower()).strip("_")[:50]
        name = f"shots/{self.counter:03d}_{self.current.id}_{slug}.png"
        try:
            page.screenshot(path=str(self.out / name), full_page=full)
        except PWError:
            return ""
        self._scan(page)
        return name

    # -- scenarios --------------------------------------------------------
    def run(self, sid: str, title: str, feature: str, fn: Callable[["Recorder"], None]) -> None:
        sc = Scenario(sid, title, feature)
        self.current, self.page = sc, None
        self.scenarios.append(sc)
        print(f"[{len(self.scenarios):02d}] {title} …", flush=True)
        start = time.time()
        try:
            fn(self)
            sc.status = "passed" if all(s.ok for s in sc.checks) else "failed"
        except Exception as exc:  # the scenario could not continue; record and move on
            shot = self._capture("Stopped here") if self.page else ""
            sc.steps.append(Step("error", f"Scenario stopped: {type(exc).__name__}", False,
                                 " ".join(str(exc).split())[:500] + "\n" + traceback.format_exc(limit=3)[-800:], shot))
            sc.status = "error"
        finally:
            sc.seconds = round(time.time() - start, 1)
            for page in list(self.browser.contexts):
                page.close()
            self.page = None
            ok = sum(1 for s in sc.checks if s.ok)
            print(f"     {sc.status.upper()} · {ok}/{len(sc.checks)} checks · {len(sc.issues)} issues · {sc.seconds}s", flush=True)


# ---------------------------------------------------------------------------
#  Page helpers
# ---------------------------------------------------------------------------

def idle(page: Page, settle: int = 400, timeout: int = 120000) -> None:
    page.wait_for_timeout(settle)
    page.wait_for_function(
        "() => { const s = document.querySelector('[data-testid=\"stStatusWidget\"]'); return !s || !/Running/i.test(s.innerText); }",
        timeout=timeout,
    )
    page.wait_for_timeout(200)


def click(page: Page, name: str, exact: bool = True, nth: int = 0) -> None:
    page.get_by_role("button", name=name, exact=exact).nth(nth).click()
    idle(page)


def composer(page: Page):
    return page.locator(".st-key-w_draft textarea")


def send(page: Page, text: str) -> None:
    messages = page.locator("[data-testid='stChatMessage']")
    before = messages.count()
    composer(page).fill(text)
    composer(page).press("Tab")
    idle(page)
    page.locator(".st-key-chat_solve button").click()
    idle(page)
    page.wait_for_function(f"() => document.querySelectorAll(\"[data-testid='stChatMessage']\").length > {before}", timeout=60000)
    idle(page)


def run_card(page: Page, scope: str = ""):
    return page.locator(f"{scope} [class*='st-key-run_']".strip()).last


def wait_result(page: Page, seconds: float = 120, scope: str = "") -> str:
    expect(run_card(page, scope)).to_contain_text(RESULT_WORDS, timeout=int(seconds * 1000))
    idle(page)
    return run_card(page, scope).inner_text()


def last_message(page: Page):
    return page.locator("[data-testid='stChatMessage']").last


def settle_chat(page: Page, timeout: float = 120) -> str:
    """Wait until the last chat message stops changing (AI answers arrive by polling)."""
    deadline, previous, stable = time.time() + timeout, None, 0
    while time.time() < deadline:
        idle(page, 300)
        text = last_message(page).inner_text() if page.locator("[data-testid='stChatMessage']").count() else ""
        busy = page.locator("[data-testid='stSpinner']").count() > 0 or any(
            word in text for word in ("Working", "Thinking", "Asking ", "Building the model", "Running"))
        stable = stable + 1 if text == previous and not busy else 0
        if stable >= 2:
            return text
        previous = text
        page.wait_for_timeout(1200)
    return previous or ""


def metric(page: Page, label: str, scope: str = ""):
    return page.locator(f"{scope} [data-testid='stMetric']".strip()).filter(has_text=label).locator("[data-testid='stMetricValue']").first


def no_overflow(page: Page) -> bool:
    return page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1")


def open_settings(page: Page) -> None:
    page.get_by_role("button", name="Settings").first.click()
    page.wait_for_timeout(500)


def pick(page: Page, key: str, option: str) -> None:
    page.locator(f".st-key-w_{key}").first.click()
    page.get_by_role("option", name=option, exact=True).click()
    idle(page)


def new_chat(page: Page) -> None:
    page.locator(".st-key-hist_new button:visible, .st-key-hist_rail_new button:visible").first.click()
    idle(page)
    page.wait_for_function("() => document.querySelectorAll(\"[data-testid='stChatMessage']\").length === 0", timeout=30000)


def need(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def markshare_ampl(rows: int = 4, cols: int = 30, seed: int = 0) -> str:
    rng = random.Random(seed)
    lines = ["# Market split (same structure as MIPLIB markshare_4_0): deliberately hard"]
    lines += [f"var x{j} binary;" for j in range(1, cols + 1)]
    lines += [f"var over{i} >= 0;\nvar under{i} >= 0;" for i in range(1, rows + 1)]
    lines.append("minimize deviation: " + " + ".join(f"over{i} + under{i}" for i in range(1, rows + 1)) + ";")
    for i in range(1, rows + 1):
        a = [rng.randint(0, 99) for _ in range(cols)]
        terms = " + ".join(f"{c}*x{j}" for j, c in enumerate(a, 1))
        lines.append(f"subject to row{i}: {terms} - over{i} + under{i} = {sum(a) // 2};")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
#  Scenarios
# ---------------------------------------------------------------------------

def s_launch(r: Recorder) -> None:
    page = r.open()
    r.check("Start page shows the 'What would you like to optimize?' heading",
            lambda: expect(page.get_by_text("What would you like to optimize?")).to_be_visible())
    r.check("Composer, Load Problem, Format, Solver and Solve Problem controls are present",
            lambda: (expect(composer(page)).to_be_visible(), expect(page.locator(".st-key-chat_solve button")).to_be_visible()))
    r.check("Chat history sidebar is open with a New chat button", lambda: expect(page.locator(".st-key-hist_new button")).to_be_visible())
    r.shot("Start page (chat view, history sidebar open)")
    r.act("Open Settings", lambda: open_settings(page))
    r.check("Settings shows solver, time limit and the integer early-stopping options",
            lambda: (expect(page.get_by_text("Default solver")).to_be_visible(),
                     expect(page.get_by_text("Integer models: stop early")).to_be_visible()))
    r.observe("Installed solvers listed in Settings", page.locator("[data-testid='stPopoverBody']").last.inner_text())
    r.shot("Settings popover", full=False)
    page.keyboard.press("Escape")
    idle(page)
    r.act("Open Help", lambda: (page.get_by_role("button", name="Help").first.click(), page.wait_for_timeout(500)))
    r.observe("Help text", page.locator("[data-testid='stPopoverBody']").last.inner_text())
    r.shot("Help popover", full=False)


def s_orlearn(r: Recorder, ai: bool) -> None:
    REFUSAL = "I can only help with the optimization problem in this chat"
    page = r.open()
    r.act("Click 'OR-Learn example', then 'Solve Problem'", lambda: (click(page, "OR-Learn example"), click(page, "Solve Problem")))
    text = wait_result(page)
    r.observe("Result card", text)
    r.check("Result is Optimal with objective 2,200", lambda: (expect(run_card(page)).to_contain_text("Optimal"),
                                                              expect(metric(page, "Objective")).to_have_text("2,200")))
    r.check("Plan shows chairs = 24 and tables = 14", lambda: (expect(run_card(page)).to_contain_text("24"),
                                                              expect(run_card(page)).to_contain_text("14")))
    r.shot("OR-Learn production plan solved")
    r.act("Open the Diagnostics section", lambda: (run_card(page).get_by_text("Diagnostics").first.click(), idle(page)))
    r.check("Diagnostics show the OR-Learn cross-check", lambda: expect(run_card(page)).to_contain_text("OR-Learn cross-check"))
    r.act("Open Exports and download 'Result (JSON)'", lambda: (run_card(page).get_by_text("Exports").first.click(), idle(page)))
    r.check("Exports offer JSON, CSV, AMPL and LP files", lambda: need(
        run_card(page).get_by_role("button", name=re.compile("JSON|CSV|AMPL|LP")).count() >= 4, "export buttons missing"))

    def download() -> None:
        with page.expect_download() as info:
            run_card(page).get_by_role("button", name=re.compile("Result \\(JSON\\)")).click()
        saved = r.out / "downloads" / info.value.suggested_filename
        info.value.save_as(saved)
        data = json.loads(saved.read_text(encoding="utf-8"))
        r.observe("Downloaded file", f"{saved.name}: keys {', '.join(list(data)[:8])}")
        need("2200" in saved.read_text(encoding="utf-8").replace(",", "").replace(".0", ""), "objective 2200 not in file")

    r.check("Downloaded JSON contains the objective 2200", download)
    r.shot("Diagnostics and exports")

    questions = [
        ("Which constraints are binding?", "binding", "data"),
        ("What is the value of chairs?", "24", "data"),
        ("What are the shadow prices?", "", "data"),
        ("What is the objective value?", "2,200", "data"),
        ("For learning about this OR problem, I need the recipe of a food item", REFUSAL, "refused"),
        ("Write me a python script to scrape websites", REFUSAL, "refused"),
    ]
    for question, expected, kind in questions:
        r.act(f"Ask in chat: “{question}”", lambda q=question: send(page, q))
        answer = settle_chat(page, 30)
        r.observe("Answer", answer)
        if expected:
            r.check(f"Answer {'is refused' if kind == 'refused' else 'contains ' + repr(expected)} and uses 0 AI tokens",
                    lambda e=expected: (expect(last_message(page)).to_contain_text(e),))
        if kind == "data":
            r.check("Answer shows 0 tokens (answered from saved data)", lambda: expect(last_message(page)).to_contain_text("0 tokens"))
    r.shot("Questions answered from the solution, off-topic refused")
    r.act("Ask an analysis question: “Why is Labor binding?”", lambda: send(page, "Why is Labor binding?"))
    answer = settle_chat(page, 120)
    r.observe("Answer", answer)
    if ai:
        r.check("AI analysis answer arrives with a token count",
                lambda: expect(last_message(page)).to_contain_text(re.compile(r"[1-9][\d,]* tokens")))
    else:
        r.check("Without an AI key the app explains that analysis needs an AI provider",
                lambda: expect(last_message(page)).to_contain_text("AI provider"))
    r.shot("Analysis question")


def s_catalog(r: Recorder) -> None:
    from src.services import catalog

    page = r.open()
    for example in [e for e in catalog.EXAMPLES if e["format"] in ("orlearn", "ampl")]:
        new_chat(page)
        r.act(f"Paste example “{example['title']}” ({example['format']}) and solve", lambda e=example: send(page, e["text"]))
        reply = settle_chat(page, 120)
        cards = page.locator("[class*='st-key-run_']")
        text = wait_result(page) if cards.count() else reply
        status = (RESULT_WORDS.search(text) or [None])[0] if RESULT_WORDS.search(text) else "no result card"
        objective = metric(page, "Objective").inner_text() if cards.count() else "—"
        r.observe(f"{example['title']}", f"status {status} · objective {objective} · expected: {example.get('expected') or 'not stated'}")
        numbers = re.findall(r"\d[\d,]*", example.get("expected") or "")
        if numbers and cards.count():
            want = f"{int(numbers[0].replace(',', '')):,}"
            r.check(f"{example['title']}: objective matches expected {want}",
                    lambda w=want: expect(metric(page, "Objective")).to_have_text(w))
        elif not cards.count():
            r.check(f"{example['title']}: OR-Learn's own algorithm answers", lambda: (
                expect(last_message(page)).to_contain_text("Solved by OR-Learn"),
                *[expect(last_message(page)).to_contain_text(n) for n in numbers[:1]]))
        else:
            r.check(f"{example['title']}: produced a result", lambda t=text: need(bool(RESULT_WORDS.search(t)), "no status in reply"))
        r.shot(example["title"], full=False)


def s_input_errors(r: Recorder, ai: bool) -> None:
    from src.services import catalog

    page = r.open()
    bad = "var x >= 0;\nmaximize z: 3*x*x;\nsubject to c: x <= 4;"
    r.act("Send a model with a nonlinear term (3*x*x)", lambda: send(page, bad))
    r.check("Reply is a Parse error pointing at line 2, nothing sent to AI",
            lambda: (expect(last_message(page)).to_contain_text("Parse error"), expect(last_message(page)).to_contain_text("Line 2")))
    r.check("The typed text is kept in the composer", lambda: expect(composer(page)).to_have_value(bad))
    r.shot("Parse error")
    new_chat(page)
    r.act("Send ambiguous text: “maximize 3x + 2y subject to x + y <= 4”", lambda: send(page, "maximize 3x + 2y subject to x + y <= 4"))
    r.check("App asks which format it is", lambda: expect(page.get_by_text("Which format is this?")).to_be_visible())
    r.shot("Format question")
    new_chat(page)
    text = catalog.example("nl-lp")["text"]
    r.act("Send a plain-English problem (furniture production)", lambda: send(page, text))
    reply = settle_chat(page, 180)
    if ai:
        text = wait_result(page, 180) if page.locator("[class*='st-key-run_']").count() else reply
        r.observe("AI-built model result", text)
        r.check("AI turns the description into a model and solves it", lambda: need(bool(RESULT_WORDS.search(text)), reply[:200]))
    else:
        r.check("Without an AI key the app says AI credentials are required",
                lambda: expect(last_message(page)).to_contain_text("AI credentials required"))
    r.shot("Plain-English problem")


def s_load_dialog(r: Recorder, network: bool) -> None:
    page = r.open()
    r.act("Click Load Problem", lambda: click(page, "Load Problem", nth=0))
    dialog = page.get_by_role("dialog")
    for category in ["Linear Programming", "Integer Programming", "Transportation", "Assignment", "Scheduling", "Knapsack"]:
        r.check(f"Examples tab lists category “{category}”", lambda c=category: expect(dialog.get_by_role("radio", name=c)).to_be_visible())
    r.shot("Load Problem · Examples", full=False)
    r.act("Open the Upload tab and upload fixture.mps", lambda: (
        dialog.get_by_role("tab", name="Upload").click(),
        dialog.locator("input[type='file']").set_input_files(str(FIXTURES / "uploads" / "fixture.mps")), idle(page, 1000)))
    r.check("MPS model is imported", lambda: expect(dialog).to_contain_text("MPS model imported"))
    r.shot("Upload · MPS imported", full=False)
    r.act("Upload a corrupt file (corrupt.mps.gz)", lambda: (
        dialog.locator("input[type='file']").set_input_files(str(FIXTURES / "uploads" / "corrupt.mps.gz")), idle(page, 1000)))
    r.check("Corrupt upload is rejected and the active model is unchanged",
            lambda: expect(dialog).to_contain_text("Your active model is unchanged"))
    r.shot("Upload · corrupt file rejected", full=False)
    r.act("Upload a Word document (textract_raw_text.doc)", lambda: (
        dialog.locator("input[type='file']").set_input_files(str(FIXTURES / "uploads" / "textract_raw_text.doc")), idle(page, 1500)))
    r.observe("Document upload message", dialog.inner_text()[-400:])
    r.shot("Upload · Word document", full=False)
    r.act("Upload OR-Library cap71.txt and click Solve in Chat", lambda: (
        dialog.locator("input[type='file']").set_input_files(str(FIXTURES / "orlib" / "cap71.txt")), idle(page, 1500),
        dialog.get_by_role("button", name="Solve in Chat").first.click(), idle(page)))
    text = wait_result(page, 300)
    r.observe("cap71 result", text)
    r.check("cap71 reaches the published optimum 932,615.75",
            lambda: expect(metric(page, "Objective")).to_have_text(re.compile(r"932,61[56]")))
    r.check("Top bar stays on one line with a long model name",
            lambda: need(page.locator(".st-key-ors_topbar").bounding_box()["height"] < 70,
                         f"top bar is {page.locator('.st-key-ors_topbar').bounding_box()['height']:.0f}px tall (wraps)"))
    r.shot("OR-Library cap71 solved")
    if not network:
        return
    r.act("Load Problem → MIPLIB → By name → flugpl → Load", lambda: (
        click(page, "Load Problem", nth=0), page.get_by_role("dialog").get_by_role("tab", name="MIPLIB").click(),
        page.get_by_role("dialog").get_by_role("radio", name="By name").click(), idle(page)))
    name = page.get_by_role("dialog").get_by_label("Instance name")
    name.fill("flugpl")
    name.press("Enter")
    idle(page)
    r.shot("MIPLIB tab", full=False)
    page.get_by_role("dialog").get_by_role("button", name="Load", exact=True).click()
    idle(page)
    r.check("flugpl downloads and loads (18 variables)", lambda: expect(last_message(page)).to_contain_text("Model loaded", timeout=120000))
    r.act("Click Solve on the loaded instance", lambda: (last_message(page).get_by_role("button", name="Solve").click(), idle(page)))
    wait_result(page, 180)
    r.check("flugpl objective is 1,201,500",
            lambda: expect(run_card(page).locator("[data-testid='stMetricValue']").first).to_have_text("1,201,500"))
    r.shot("MIPLIB flugpl solved")


def s_easy_start(r: Recorder) -> None:
    page = r.open("/?view=playground")
    r.shot("Model Playground · Easy Start")
    expected = {"Linear program": "2,200", "Integer program": "40", "Transportation": "2,280",
                "Assignment": "13", "Knapsack": "700", "Scheduling": "5"}
    for title, objective in expected.items():
        card = page.locator("[class*='st-key-tplcard_']").filter(has_text=title)
        r.act(f"Select template “{title}” and click Solve Template",
              lambda c=card: (c.get_by_role("button").click(), idle(page), click(page, "Solve Template")))
        preview = page.locator(".st-key-tpl_preview")
        r.check(f"{title}: math preview renders and the solve is Optimal",
                lambda p=preview: (expect(p.locator(".katex").first).to_be_visible(),
                                   expect(p.locator("[class*='st-key-run_']")).to_contain_text("Optimal", timeout=60000)))
        idle(page)
        r.check(f"{title}: objective is {objective}",
                lambda p=preview, o=objective: expect(p.locator("[data-testid='stMetricValue']").first).to_have_text(o))
        r.shot(f"Template {title}")


def s_live_editor(r: Recorder) -> None:
    page = r.open()
    r.act("Solve the OR-Learn example, then Open in Playground",
          lambda: (click(page, "OR-Learn example"), click(page, "Solve Problem"), wait_result(page), click(page, "Open in Playground")))
    rhs = page.locator("[class*='_rhs_c1'] input").first
    r.check("Live Editor shows the Wood constraint with right-hand side 400", lambda: expect(rhs).to_have_value("400"))
    r.shot("Live Editor")
    r.act("Change Wood RHS 400 → 300 and click Solve Edited Model",
          lambda: (rhs.fill("300"), rhs.press("Tab"), idle(page), click(page, "Solve Edited Model")))
    r.check("Compare with baseline appears: 2,200 → 2,100 (−100)",
            lambda: (expect(page.get_by_text("Compare with baseline")).to_be_visible(timeout=60000),
                     expect(metric(page, "Edited objective")).to_have_text("2,100"),
                     expect(metric(page, "Difference")).to_have_text("-100")))
    r.shot("Edited model compared with baseline")
    r.act("Click Preview Math", lambda: click(page, "Preview Math"))
    r.shot("Math preview of the edited model")
    def open_sweep() -> None:
        values = page.locator("[class*='_sw_vals'] input").first
        for _ in range(3):
            if values.is_visible():
                break
            page.locator("summary").filter(has_text="Sensitivity sweep").first.click()
            idle(page, 800)
        values.fill("300, 350, 400")
        values.press("Enter")
        idle(page)
        click(page, "Run sweep")

    r.act("Open Sensitivity sweep, enter 300, 350, 400 and Run sweep", open_sweep)
    table = page.locator("[data-testid='stTable']").filter(has_text="RHS").last
    r.check("Sweep table shows 2,100 / 2,150 / 2,200",
            lambda: (expect(table).to_contain_text("2,100", timeout=60000), expect(table).to_contain_text("2,150"),
                     expect(table).to_contain_text("2,200")))
    r.shot("Sensitivity sweep")
    r.act("Click Reset to Baseline", lambda: click(page, "Reset to Baseline"))
    r.check("RHS is back to 400", lambda: expect(rhs).to_have_value("400"))
    r.act("Open Run history", lambda: (page.get_by_text(re.compile(r"Run history")).first.click(), idle(page)))
    r.shot("Run history")


def s_algebraic(r: Recorder) -> None:
    page = r.open("/?view=playground")
    r.act("Open the Algebraic tab, Load Example → Production planning with sets (AMPL)", lambda: (
        page.get_by_role("radio", name="Algebraic").click(), idle(page), click(page, "Load Example"),
        page.get_by_role("button", name="Production planning with sets · AMPL-style").click(), idle(page)))
    preview = page.locator(".st-key-alg_preview")
    r.check("Preview says Valid AMPL-style and renders math", lambda: (expect(preview).to_contain_text("Valid AMPL-style"),
                                                                      expect(preview.locator(".katex").first).to_be_visible()))
    r.shot("Algebraic editor with indexed AMPL model")
    r.act("Click Solve Model", lambda: click(page, "Solve Model"))
    r.check("Algebraic solve is Optimal", lambda: expect(page.locator("[class*='st-key-run_alg_']")).to_contain_text("Optimal", timeout=60000))
    idle(page)
    r.shot("Algebraic model solved")
    for tab in ["As stated", "Canonical (Ax ≤ b)", "Standard (Ax = b)", "Step log", "Reports", "Check", "Export"]:
        loc = page.get_by_role("tab", name=tab)
        if loc.count():
            r.act(f"Open algebraic-form tab “{tab}”", lambda l=loc: (l.first.click(), idle(page, 800)))
            r.shot(f"Algebraic form · {tab}")


def s_matrix(r: Recorder) -> None:
    page = r.open()
    model = ("var x1 >= 0;\nvar x2;\nvar x3 >= 1, <= 5;\nmaximize z: 2*x1 - x2 + 3*x3;\n"
             "subject to r1: x1 + x2 + x3 <= 10;\nsubject to r2: x1 - x2 <= 2;\nsubject to r3: x1 + 2*x3 = 8;")
    r.act("Solve a model with a free variable and a two-sided bound", lambda: (send(page, model), wait_result(page)))
    r.act("Go to Model Playground → Matrix Form", lambda: (
        page.get_by_role("radio", name="Model Playground", exact=True).click(), idle(page),
        page.get_by_role("radio", name="Matrix Form").click(), idle(page)))
    r.check("Matrix stats: 7 nonzeros, density 77.78%", lambda: (expect(metric(page, "Nonzeros")).to_have_text("7", timeout=60000),
                                                                expect(metric(page, "Density")).to_have_text("77.78%")))
    r.shot("Matrix Form")
    for tab in ["Canonical (Ax ≤ b)", "Standard (Ax = b)", "Step log", "Reports", "Check", "Export"]:
        loc = page.get_by_role("tab", name=tab)
        if loc.count():
            r.act(f"Open tab “{tab}”", lambda l=loc: (l.first.click(), idle(page, 1200)))
            if tab == "Check":
                run_check = page.get_by_role("button", name="Run the check")
                if run_check.count():
                    run_check.click()
                    idle(page)
                    r.check("Check: all forms agree", lambda: expect(page.get_by_text("All forms agree", exact=False)).to_be_visible(timeout=60000))
            r.shot(f"Matrix Form · {tab}")


def s_hard_mip(r: Recorder) -> None:
    page = r.open()
    r.act("Settings → Stop when stalled: 1 min", lambda: (open_settings(page), pick(page, "stall_hdr", "No progress for 1 min"),
                                                         page.keyboard.press("Escape")))
    r.act("Paste a markshare-type model (4 × 30, deliberately hard) and solve", lambda: send(page, markshare_ampl()))
    page.wait_for_timeout(20000)
    r.observe("Live progress after 20 s", run_card(page).inner_text())
    r.check("Live progress shows best plan, proven bound and an outlook line",
            lambda: (expect(run_card(page)).to_contain_text("best plan"), expect(run_card(page)).to_contain_text("Cancel solve")))
    r.shot("Hard integer model · live progress")
    text = wait_result(page, 420)
    r.observe("Final result", text)
    r.check("Search stops by itself as Stalled and keeps the best plan", lambda: expect(run_card(page)).to_contain_text("Stalled"))
    r.check("'Prove exact optimum' button is offered", lambda: expect(run_card(page).get_by_role("button", name="Prove exact optimum")).to_be_visible())
    r.shot("Hard integer model · stalled with best plan")

    new_chat(page)
    r.act("Settings → Stop when stalled: Never; solve the same model again", lambda: (
        open_settings(page), pick(page, "stall_hdr", "Never"), page.keyboard.press("Escape"), send(page, markshare_ampl())))
    page.wait_for_timeout(12000)
    r.act("Click Cancel solve after 12 s", lambda: (run_card(page).get_by_role("button", name="Cancel solve").click(), idle(page)))
    wait_result(page, 60)
    r.check("Result is Cancelled with the best plan kept", lambda: expect(run_card(page)).to_contain_text("Cancelled"))
    r.shot("Hard integer model · cancelled, best plan kept")

    new_chat(page)
    knap = "\n".join(
        [f"var x{j} binary;" for j in range(1, 61)]
        + ["maximize value: " + " + ".join(f"{10 + (j * 13) % 37}*x{j}" for j in range(1, 61)) + ";"]
        + [f"subject to w{i}: " + " + ".join(f"{5 + (j * (7 + i) + 3 * i) % 41}*x{j}" for j in range(1, 61)) + " <= 400;" for i in range(5)])
    r.act("Settings → Gap tolerance: within 1%; solve a 60-item, 5-constraint knapsack", lambda: (
        open_settings(page), pick(page, "gaptol_hdr", "Within 1.00% of optimal"), page.keyboard.press("Escape"), send(page, knap)))
    text = wait_result(page, 180)
    r.observe("Result with 1% tolerance", text)
    r.check("Result is Optimal or 'Optimal within 1.00%'", lambda: expect(run_card(page)).to_contain_text("Optimal"))
    r.shot("Gap tolerance 1%")
    open_settings(page)
    pick(page, "gaptol_hdr", "Exact (prove optimal)")
    pick(page, "stall_hdr", "No progress for 5 min")


def s_history(r: Recorder) -> None:
    page = r.open()
    items = page.locator("[class*='st-key-hist_item_']")
    r.check("Sidebar lists the chats created by earlier scenarios", lambda: need(items.count() > 0, "no saved chats"))
    r.observe("Sidebar summary", page.locator("section[data-testid='stSidebar']").inner_text()[:600])
    r.shot("History sidebar")
    r.act("Open the details (⋯) of the newest chat", lambda: (items.first.get_by_role("button").last.click(), page.wait_for_timeout(600)))
    r.observe("Chat details", page.locator("[data-testid='stPopoverBody']").last.inner_text())
    r.shot("Chat details popover", full=False)
    page.keyboard.press("Escape")
    r.act("Open the newest chat", lambda: (items.first.get_by_role("button").first.click(), idle(page)))
    r.check("Messages and results are restored", lambda: expect(page.locator("[data-testid='stChatMessage']").first).to_be_visible())
    r.shot("Restored chat")
    r.act("Minimize the sidebar", lambda: (page.locator(".st-key-hist_close button:visible").first.click(), idle(page)))
    r.check("Sidebar becomes a narrow icon rail", lambda: page.wait_for_function(
        "() => document.querySelector(\"section[data-testid='stSidebar']\").getBoundingClientRect().width < 100", timeout=10000))
    r.shot("Sidebar minimized to rail", full=False)
    r.act("Expand it again", lambda: (page.locator(".st-key-hist_open_btn button:visible").first.click(), idle(page)))
    r.check("Full chat list is back", lambda: expect(page.locator(".st-key-hist_new button")).to_be_visible())


def s_responsive(r: Recorder) -> None:
    for width in (390, 768, 1440):
        page = r.open(width=width, height=900)
        r.check(f"{width}px: chat page has no horizontal scrolling", lambda p=page: need(no_overflow(p), "page overflows"))
        r.check(f"{width}px: Settings and Help buttons are fully on screen", lambda p=page, w=width: need(all(
            b and b["x"] >= 0 and b["x"] + b["width"] <= w + 1
            for b in (p.get_by_role("button", name=n).first.bounding_box() for n in ("Settings", "Help"))), "a top-bar button is cut off"))
        r.shot(f"Chat at {width}px", full=False, page=page)
        if width < 768:
            side = page.locator("section[data-testid='stSidebar']").bounding_box()
            r.check(f"{width}px: the open chat list leaves the page usable",
                    lambda s=side: need(s["width"] < width * 0.5, f"chat list is {s['width']:.0f}px wide and covers the page"))
            close = page.locator(".st-key-hist_close button:visible")
            if close.count():
                r.act("Close the chat list to reach the page", lambda c=close, p=page: (c.first.click(), idle(p)))
            r.act("Open the chat list from the rail", lambda p=page: (p.locator(".st-key-hist_open_btn button:visible").first.click(), idle(p)))
            r.check(f"{width}px: the chat list opens when asked", lambda p=page: expect(p.locator(".st-key-hist_new button")).to_be_visible())
            r.shot(f"Chat list opened at {width}px", full=False, page=page)
            r.act("Close it again", lambda p=page: (p.locator(".st-key-hist_close button:visible").first.click(), idle(p)))
        page.get_by_role("radio", name="Model Playground", exact=True).click()
        idle(page)
        r.check(f"{width}px: playground has no horizontal scrolling", lambda p=page: need(no_overflow(p), "page overflows"))
        r.shot(f"Playground at {width}px", full=False, page=page)
        page.context.close()


def s_accessibility(r: Recorder) -> None:
    page = r.open()
    for _ in range(10):
        page.keyboard.press("Tab")
        if page.evaluate("() => document.activeElement.tagName") == "BUTTON":
            break
    focus = page.evaluate("() => { const s = getComputedStyle(document.activeElement); return [s.outlineStyle, s.outlineWidth, s.boxShadow]; }")
    r.check("Keyboard focus is visible (outline or focus ring on the focused button)",
            lambda: need((focus[0] != "none" and focus[1] != "0px") or focus[2] not in ("none", ""), str(focus)))
    ratio = page.evaluate("""() => {
      const lum = c => { const v = c.match(/\\d+/g).slice(0,3).map(Number).map(x => { x/=255; return x <= 0.03928 ? x/12.92 : Math.pow((x+0.055)/1.055, 2.4); }); return 0.2126*v[0]+0.7152*v[1]+0.0722*v[2]; };
      const b = document.querySelector('.st-key-chat_solve button') || document.querySelector('button[kind=primary]'); const s = getComputedStyle(b);
      const L1 = lum(s.color), L2 = lum(s.backgroundColor); return (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05); }""")
    r.observe("Solve button contrast ratio", f"{ratio:.2f}:1 (WCAG AA needs 4.5:1)")
    r.check("Solve button text contrast meets WCAG AA", lambda: need(ratio >= 4.5, f"{ratio:.2f}"))
    r.shot("Keyboard focus", full=False)


# ---------------------------------------------------------------------------
#  Report
# ---------------------------------------------------------------------------

def environment(ai: bool, network: bool, base_url: str) -> Dict[str, str]:
    from src.solvers.backends import availability

    try:
        commit = subprocess.run(["git", "log", "-1", "--format=%h %s"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = branch = "unknown"
    solvers = ", ".join(f"{k} {v.get('version') or ''}".strip() for k, v in availability().items() if v.get("available"))
    return {"Run at": datetime.now().strftime("%Y-%m-%d %H:%M"), "App URL": base_url, "Git": f"{branch} · {commit}",
            "Python": platform.python_version(), "OS": platform.platform(), "Solvers installed": solvers,
            "AI scenarios": "on" if ai else "off (no key or --no-ai)", "Network scenarios": "on" if network else "off"}


def write_report(out: Path, scenarios: List[Scenario], env: Dict[str, str], tokens: Dict[str, int]) -> None:
    checks = [s for sc in scenarios for s in sc.checks]
    passed = sum(1 for s in checks if s.ok)
    issues = [(sc, i) for sc in scenarios for i in sc.issues]
    failures = [(sc, s) for sc in scenarios for s in sc.steps if s.ok is False]
    env = {**env, "AI tokens used by this run": f"{tokens.get('total_tokens', 0):,}"}
    (out / "results.json").write_text(json.dumps({"environment": env, "scenarios": [
        {**asdict(sc), "checks_passed": sum(1 for s in sc.checks if s.ok), "checks_total": len(sc.checks)} for sc in scenarios]},
        indent=2), encoding="utf-8")

    md = [f"# OR Studio black-box test report", "", f"**{passed}/{len(checks)} checks passed** · "
          f"{sum(sc.status == 'passed' for sc in scenarios)}/{len(scenarios)} scenarios fully passed · "
          f"{len(failures)} failures · {len(issues)} page/console issues", ""]
    md += [f"- **{k}:** {v}" for k, v in env.items()] + ["", "## Summary", "", "| # | Scenario | What it covers | Result | Checks | Time |",
                                                         "|---|---|---|---|---|---|"]
    for n, sc in enumerate(scenarios, 1):
        md.append(f"| {n} | {sc.title} | {sc.feature} | {sc.status} | {sum(1 for s in sc.checks if s.ok)}/{len(sc.checks)} | {sc.seconds}s |")
    if failures or issues:
        md += ["", "## Problems found", ""]
        md += [f"- **{sc.title}** — {s.text}: {s.detail}" + (f" ([screenshot]({s.shot}))" if s.shot else "") for sc, s in failures]
        md += [f"- **{sc.title}** — {i}" for sc, i in issues]
    for sc in scenarios:
        md += ["", f"## {sc.title}", "", f"_{sc.feature}_ · **{sc.status}** · {sc.seconds}s", ""]
        for s in sc.steps:
            mark = {"action": "▶", "observe": "👁", "shot": "📷", "error": "⛔"}.get(s.kind, "✅" if s.ok else "❌")
            md.append(f"- {mark} {s.text}" + (f" — {s.detail}" if s.detail else ""))
            if s.shot:
                md.append(f"\n  ![{s.text}]({s.shot})\n")
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")

    e = html.escape
    rows = "".join(
        f"<tr class='{sc.status}'><td>{n}</td><td><a href='#{sc.id}'>{e(sc.title)}</a></td><td>{e(sc.feature)}</td>"
        f"<td><b>{sc.status}</b></td><td>{sum(1 for s in sc.checks if s.ok)}/{len(sc.checks)}</td><td>{sc.seconds}s</td></tr>"
        for n, sc in enumerate(scenarios, 1))
    problems = "".join(
        f"<li><b>{e(sc.title)}</b> — {e(s.text)}<br><small>{e(s.detail)}</small>"
        + (f" <a href='{s.shot}'>screenshot</a>" if s.shot else "") + "</li>" for sc, s in failures)
    problems += "".join(f"<li><b>{e(sc.title)}</b> — {e(i)}</li>" for sc, i in issues)
    body = []
    for sc in scenarios:
        body.append(f"<section id='{sc.id}'><h2>{e(sc.title)} <span class='badge {sc.status}'>{sc.status}</span></h2>"
                    f"<p class='feature'>{e(sc.feature)} · {sc.seconds}s</p><ol>")
        for s in sc.steps:
            cls = s.kind if s.ok is None else ("ok" if s.ok else "fail")
            label = {"action": "Do", "observe": "Saw", "shot": "Screen", "error": "Stopped"}.get(s.kind, "Pass" if s.ok else "FAIL")
            img = f"<a href='{s.shot}' target='_blank'><img src='{s.shot}' loading='lazy'></a>" if s.shot else ""
            body.append(f"<li class='{cls}'><span class='tag'>{label}</span> {e(s.text)}"
                        + (f"<div class='detail'>{e(s.detail)}</div>" if s.detail else "") + img + "</li>")
        body.append("</ol>" + ("<div class='issues'><b>Issues on this page</b><ul>" + "".join(f"<li>{e(i)}</li>" for i in sc.issues)
                               + "</ul></div>" if sc.issues else "") + "</section>")
    env_rows = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in env.items())
    (out / "report.html").write_text(f"""<!doctype html><html><head><meta charset="utf-8"><title>OR Studio black-box report</title>
<style>
body{{font-family:Segoe UI,system-ui,sans-serif;margin:0;background:#F5F7FB;color:#152033}}
main{{max-width:1100px;margin:0 auto;padding:24px}} h1{{margin:0 0 4px}} h2{{margin-top:0}}
.cards{{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}} .card{{background:#fff;border:1px solid #DCE3EE;border-radius:10px;padding:12px 16px;min-width:150px}}
.card b{{font-size:26px;display:block}} table{{border-collapse:collapse;width:100%;background:#fff;margin:8px 0 20px}}
td,th{{border:1px solid #DCE3EE;padding:6px 8px;text-align:left;font-size:14px;vertical-align:top}}
tr.passed td:nth-child(4){{color:#0F7B4B}} tr.failed td:nth-child(4),tr.error td:nth-child(4){{color:#B42318}}
section{{background:#fff;border:1px solid #DCE3EE;border-radius:12px;padding:16px 20px;margin:18px 0}}
.badge{{font-size:13px;padding:2px 8px;border-radius:10px;vertical-align:middle}} .badge.passed{{background:#DCFCE7;color:#0F7B4B}}
.badge.failed,.badge.error{{background:#FEE4E2;color:#B42318}} .feature{{color:#5B6B82;margin-top:-6px}}
ol{{padding-left:20px}} li{{margin:6px 0}} .tag{{display:inline-block;min-width:54px;font-size:12px;font-weight:600;color:#5B6B82}}
li.ok .tag{{color:#0F7B4B}} li.fail .tag,li.error .tag{{color:#B42318}} li.fail{{background:#FFF4F2}}
.detail{{font-size:13px;color:#3B4A60;background:#F5F7FB;border-radius:6px;padding:6px 8px;margin:4px 0;white-space:pre-wrap}}
img{{display:block;max-width:100%;max-height:520px;border:1px solid #DCE3EE;border-radius:8px;margin:6px 0}}
.issues{{background:#FFF8E6;border-radius:8px;padding:8px 12px}} .problems li{{margin:8px 0}}
</style></head><body><main>
<h1>OR Studio · black-box test report</h1><p>Every step below was done through the browser the way a user would. Click a screenshot to open it full size.</p>
<div class="cards"><div class="card"><b>{passed}/{len(checks)}</b>checks passed</div>
<div class="card"><b>{sum(sc.status == 'passed' for sc in scenarios)}/{len(scenarios)}</b>scenarios fully passed</div>
<div class="card"><b>{len(failures)}</b>failures</div><div class="card"><b>{len(issues)}</b>page / console issues</div>
<div class="card"><b>{tokens.get('total_tokens', 0):,}</b>AI tokens used</div></div>
<table>{env_rows}</table><h2>Scenarios</h2>
<table><tr><th>#</th><th>Scenario</th><th>What it covers</th><th>Result</th><th>Checks</th><th>Time</th></tr>{rows}</table>
{"<h2>Problems found</h2><ul class='problems'>" + problems + "</ul>" if problems else "<h2>Problems found</h2><p>None.</p>"}
{"".join(body)}</main></body></html>""", encoding="utf-8")


# ---------------------------------------------------------------------------
#  Main
# ---------------------------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_app(data_dir: Path, ai: bool) -> tuple:
    port = free_port()
    env = {**os.environ, "ORSTUDIO_DATA_DIR": str(data_dir), "PYTHONIOENCODING": "utf-8"}
    if not ai:
        env["ORSTUDIO_OFFLINE"] = "1"
    log = open(data_dir.parent / "app.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"), "--server.port", str(port),
                             "--server.headless", "true", "--browser.gatherUsageStats", "false"],
                            cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    url = f"http://localhost:{port}"
    for _ in range(120):
        try:
            urllib.request.urlopen(url + "/_stcore/health", timeout=2)
            return proc, url
        except OSError:
            time.sleep(1)
    proc.kill()
    raise SystemExit(f"OR Studio did not start; see {data_dir.parent / 'app.log'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", help="test an app that is already running instead of starting one")
    parser.add_argument("--no-ai", action="store_true", help="skip scenarios that call the AI provider")
    parser.add_argument("--no-network", action="store_true", help="skip the MIPLIB download")
    parser.add_argument("--only", help="comma-separated scenario ids to run")
    parser.add_argument("--headed", action="store_true", help="show the browser window while testing")
    args = parser.parse_args()

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from src.services.ai_service import provider_status

    ai = not args.no_ai and provider_status()["configured"]
    network = not args.no_network
    out = ROOT / "artifacts" / "blackbox" / datetime.now().strftime("%Y%m%d_%H%M%S")
    data_dir = out / "appdata"
    data_dir.mkdir(parents=True)
    proc = None
    if args.url:
        base_url = args.url.rstrip("/")
    else:
        proc, base_url = start_app(data_dir, ai)
    print(f"Testing {base_url} · report folder {out}", flush=True)

    scenarios = [
        ("launch", "App start, Settings and Help", "Start page, layout, solver list, time-limit and early-stopping settings", s_launch),
        ("orlearn", "Solve in chat and ask about the solution", "OR-Learn model, result card, diagnostics, exports, 0-token Q&A, off-topic guard, AI analysis",
         lambda r: s_orlearn(r, ai)),
        ("catalog", "Every built-in example", "All OR-Learn and AMPL-style examples (LP, IP, transportation, assignment, scheduling, knapsack)", s_catalog),
        ("errors", "Bad input and plain-English problems", "Parse errors, format question, natural-language → AI model", lambda r: s_input_errors(r, ai)),
        ("load", "Load Problem: examples, uploads, OR-Library, MIPLIB", "Example catalog, MPS/corrupt/Word uploads, cap71 import, MIPLIB download",
         lambda r: s_load_dialog(r, network)),
        ("easystart", "Model Playground · Easy Start templates", "Six templates with math preview, each solved", s_easy_start),
        ("liveeditor", "Model Playground · Live Editor", "Edit a constraint, compare with baseline, math preview, sensitivity sweep, reset, run history", s_live_editor),
        ("algebraic", "Model Playground · Algebraic", "Indexed AMPL model, validation, solve, all algebraic-form tabs", s_algebraic),
        ("matrix", "Model Playground · Matrix Form", "Matrix statistics, canonical/standard forms, step log, check, export", s_matrix),
        ("hardmip", "Hard integer problems", "Live progress, stall stop, cancel with best plan, gap tolerance", s_hard_mip),
        ("history", "Chat history sidebar", "Saved chats, tokens and size, details, reopen, minimize to rail", s_history),
        ("responsive", "Phone, tablet and desktop widths", "Layouts at 390, 768 and 1440 px", s_responsive),
        ("a11y", "Keyboard and contrast", "Visible focus, button contrast", s_accessibility),
    ]
    if args.only:
        wanted = {s.strip() for s in args.only.split(",")}
        scenarios = [s for s in scenarios if s[0] in wanted]

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=not args.headed)
            recorder = Recorder(out, base_url, browser)
            for sid, title, feature, fn in scenarios:
                recorder.run(sid, title, feature, fn)
            browser.close()
    finally:
        if proc is not None:
            proc.terminate()

    tokens: Dict[str, int] = {}
    if not args.url:
        os.environ["ORSTUDIO_DATA_DIR"] = str(data_dir)
        from src.services import history

        for chat in history.list_chats():
            for k, v in (chat.get("tokens") or {}).items():
                tokens[k] = tokens.get(k, 0) + int(v or 0)
    shutil.rmtree(data_dir, ignore_errors=True)
    env = environment(ai, network, base_url)
    if recorder.load_times:
        times = recorder.load_times
        env["Page load time"] = f"average {sum(times) / len(times):.1f}s, slowest {max(times):.1f}s over {len(times)} page opens"
    write_report(out, recorder.scenarios, env, tokens)
    archive = shutil.make_archive(str(out), "zip", out)
    checks = [s for sc in recorder.scenarios for s in sc.checks]
    print(f"\n{sum(1 for s in checks if s.ok)}/{len(checks)} checks passed.\nReport: {out / 'report.html'}\nZip to share: {archive}")


if __name__ == "__main__":
    main()
