"""The installed app's UI checked in a browser (PLAN.md Phase 12, the release builds):
the app started in browser mode, the licence accepted, the first window's preview
compiled with the bundled Tectonic, the page without script errors, the log without
tracebacks.

    python packaging/smoke_ui.py PATH_TO_SCIRIBE_PROGRAM HOME_FOLDER

HOME_FOLDER is Sciribe's own folder for the run (SCIRIBE_HOME); the keychain is the
null one, so no key is read or written."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.async_api import async_playwright


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def _check(url: str, shots: Path) -> list[str]:
    problems: list[str] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("SMOKE_CHROMIUM"))
        page = await browser.new_page(viewport={"width": 1400, "height": 900})
        page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
        pdfs: list[int] = []
        page.on(
            "response",
            lambda r: (
                pdfs.append(r.status) if "/preview/" in r.url and r.url.endswith(".pdf") else None
            ),
        )
        response = await page.goto(url, wait_until="domcontentloaded")
        if response is None or response.status != 200:
            problems.append(f"the window's page: HTTP {response.status if response else '?'}")
            await page.screenshot(path=str(shots / "smoke.png"))
            await browser.close()
            return problems
        welcome = page.locator(".q-dialog", has_text="Welcome to Sciribe")
        await welcome.wait_for(timeout=60_000)
        await welcome.get_by_role("button", name="Accept").click()
        await page.wait_for_timeout(1500)
        for label in ("Set up AI later", "Later"):
            button = page.get_by_text(label)
            if await button.count():
                await button.first.click()
                await page.wait_for_timeout(500)
        editor = page.locator(".ProseMirror").first
        await editor.click()
        await page.wait_for_timeout(800)  # TipTap focuses a moment later
        await page.keyboard.type("A smoke test")
        await page.keyboard.press("Enter")
        await page.keyboard.type("Sciribe writes æøå and the preview compiles.")
        for _ in range(120):  # the first preview: the TeX files copied, then compiled
            if 200 in pdfs:
                break
            await page.wait_for_timeout(1000)
        await page.screenshot(path=str(shots / "smoke.png"))
        if 200 not in pdfs:
            problems.append(f"no preview PDF in 120 s (responses: {pdfs})")
        await browser.close()
    return problems


def _recent_paper(home: Path) -> None:
    """A paper in File → Open Recent whose path has what Python reads as escapes on
    Windows (\\Users\\x1 …\\usability: a tester's window stopped at \\U, v0.1.0)."""
    paper = home / "Users" / "x1 Notes" / "usability.sciribe"
    paper.parent.mkdir(parents=True, exist_ok=True)
    paper.write_text("{}", encoding="utf-8")
    recent = {"version": 1, "files": [{"path": str(paper), "title": 'A "quoted" title'}]}
    (home / "state").mkdir(exist_ok=True)
    (home / "state" / "recent.json").write_text(json.dumps(recent), encoding="utf-8")


def main() -> int:
    program, home = sys.argv[1], Path(sys.argv[2]).resolve()
    home.mkdir(parents=True, exist_ok=True)
    _recent_paper(home)
    port = _port()
    env = {
        **os.environ,
        "SCIRIBE_HOME": str(home),
        "SCIRIBE_APP__SAVING__FOLDER": str(home / "papers"),
        "SCIRIBE_OLLAMA__AUTO_START": "false",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
    }
    log = (home / "smoke-app.log").open("w", encoding="utf-8")
    app = subprocess.Popen(
        [program, "--browser", "--no-show", "--port", str(port)],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                urlopen(url, timeout=2)
                break
            except OSError:
                time.sleep(1)
        else:
            print("the app's page didn't open in 120 s")
            return 1
        problems = asyncio.run(_check(url, home))
    finally:
        app.terminate()
        try:
            app.wait(timeout=20)
        except subprocess.TimeoutExpired:
            app.kill()
        log.close()
    text = ""
    for path in [home / "smoke-app.log", *home.glob("logs/*.log")]:
        text += path.read_text(encoding="utf-8", errors="replace")
    if "Traceback" in text:
        problems.append("a traceback in the log")
    print(text[-4000:])
    for problem in problems:
        print("FAIL", problem)
    print("PASSED" if not problems else "FAILED")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
