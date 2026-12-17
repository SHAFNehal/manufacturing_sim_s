"""Optional browser release check. Install Playwright and its Chromium headless shell."""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from pathlib import Path
import socket
import subprocess
import tempfile
import time

from playwright.sync_api import sync_playwright


def check_interpretation(page, tmp):
    """Exercise a saved local profile through the worker without requiring an LLM."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert self.path == "/api/chat" and "Units Produced" in request["messages"][0]["content"]
            sections = {key: {"text": "Check the recorded evidence.", "evidence": ["Units Produced"]}
                        for key in ("summary", "causes", "improvements", "financial", "experiments")}
            sections["financial"]["evidence"] = ["economics.total_cost"]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"message": {"content": json.dumps(sections)}}).encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 20
        Thread(target=server.handle_request, daemon=True).start()
        profiles = Path(tmp) / "profiles"
        profiles.mkdir(exist_ok=True)
        (profiles / "fixture.json").write_text(json.dumps({
            "provider": "ollama", "model": "test", "base_url": f"http://127.0.0.1:{server.server_port}"}))
        page.click("#home")
        page.click("#demo")
        page.click("#prepared")
        page.click("#settings")
        page.click("#profile0")
        page.wait_for_selector("#analyze:enabled")
        assert not page.is_checked("#analyze")
        page.check("#analyze")
        page.fill("#hours", "0.25")
        page.check("#approve")
        page.click("#run")
        page.locator(".interpretation").wait_for(timeout=20000)
        assert page.locator(".interpretation h4").count() == 5
        assert not page.is_checked("#analyze")
        page.click("#report")
        page.frame_locator("iframe").get_by_text("Suggested experiments").wait_for()
        page.click(".close")


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        env = dict(os.environ, MFG_HOME=tmp, MPLBACKEND="Agg")
        python = root / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        code = ("from manufacturing_sim_s.ai.webapp import make_app; import uvicorn; "
                f"uvicorn.run(make_app('check', '{origin}'), host='127.0.0.1', port={port}, log_level='error')")
        proc = subprocess.Popen([str(python), "-c", code], env=env)
        try:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda msg: print(msg.text[:200]) if msg.type == "error" else None)
            for _ in range(200):
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", port)) == 0:
                        break
                if proc.poll() is not None:
                    raise RuntimeError("The local server exited.")
                time.sleep(.1)
            page.goto(origin + "/#check")
            page.click("#demo")
            page.click("#prepared")
            assert page.is_disabled("#analyze")
            page.fill("#hours", "0.25")
            page.check("#approve")
            page.click("#run")
            page.wait_for_selector("#watch, #notice.error", timeout=20000)
            print(page.locator("#notice").inner_text(), errors, flush=True)
            assert page.locator("#watch").count()
            page.click("#watch")
            page.frame_locator("iframe").locator("#cv").wait_for()
            page.frame_locator("iframe").locator("#btnPlay").click()
            page.click(".close")
            page.click("#report")
            page.frame_locator("iframe").locator("h1").wait_for()
            page.click(".close")
            page.click("#ask")
            page.locator("#evidence pre").wait_for()
            page.click("#plan")
            page.click("#optimize")
            page.click("#best")
            page.check("#approve")
            page.click("#compare")
            page.locator("#paired").wait_for()
            page.click("#addons")
            page.click("#example")
            page.check("#trust")
            page.click("#enable")
            page.get_by_text("Updated cleaning").wait_for()
            check_interpretation(page, tmp)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors, errors
            print("Browser demo, replay and report passed")
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
