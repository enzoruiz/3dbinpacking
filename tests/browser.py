"""Drives Chrome without a window, to see what a page really does.

It talks to Chrome through a pipe, with the protocol of its developer tools, so the
tests need nothing else.
"""

import base64
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

NAMES = ("google-chrome", "chromium", "chromium-browser")
CHROME = os.name == "posix" and next(filter(None, map(shutil.which, NAMES)), None)


class Browser:
    def __init__(self, *options):
        from fcntl import F_DUPFD, fcntl  # not in Windows

        self._folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        to_read, chrome_writes = os.pipe()
        chrome_reads, to_write = os.pipe()
        # Chrome reads from 3 and writes to 4, so neither of them can be in use here.
        ends = [fcntl(end, F_DUPFD, 10) for end in (chrome_reads, chrome_writes)]
        os.close(chrome_reads)
        os.close(chrome_writes)
        self._process = subprocess.Popen(
            [
                "bash",
                "-c",
                f'exec "$@" 3<&{ends[0]} 4>&{ends[1]}',
                "bash",
                CHROME,
                "--headless=new",
                "--remote-debugging-pipe",
                "--no-sandbox",
                "--no-first-run",
                "--disable-dev-shm-usage",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
                f"--user-data-dir={self._folder.name}/profile",
                *options,
                "about:blank",
            ],
            pass_fds=ends,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for end in ends:
            os.close(end)
        self._input = os.fdopen(to_write, "wb", buffering=0)
        self._output = os.fdopen(to_read, "rb")
        self._number = 0
        self._session = None
        self.problems = []  # errors and network requests of the page

        targets = self.call("Target.getTargets")["targetInfos"]
        page = next(target for target in targets if target["type"] == "page")
        self._session = self.call(
            "Target.attachToTarget", targetId=page["targetId"], flatten=True
        )["sessionId"]
        for domain in ("Page", "Runtime", "Log", "Network"):
            self.call(f"{domain}.enable")

    def close(self):
        self._process.terminate()
        self._process.wait(20)
        self._input.close()
        self._output.close()
        self._folder.cleanup()

    def call(self, method, **params):
        self._number += 1
        number = self._number
        message = {"id": number, "method": method, "params": params}
        if self._session:
            message["sessionId"] = self._session
        self._input.write(json.dumps(message).encode() + b"\0")
        while True:
            answer = self._read()
            if answer.get("id") == number:
                assert "error" not in answer, answer
                return answer["result"]

    def _read(self):
        text = bytearray()
        while (letter := self._output.read(1)) != b"\0":
            assert letter, "Chrome has stopped"
            text += letter
        answer = json.loads(text)
        method, params = answer.get("method"), answer.get("params", {})
        if method == "Runtime.exceptionThrown":
            self.problems.append(params["exceptionDetails"])
        elif method == "Log.entryAdded" and params["entry"]["level"] == "error":
            self.problems.append(params["entry"])
        elif method == "Network.requestWillBeSent":
            url = params["request"]["url"]
            if not url.startswith("file:"):
                self.problems.append(url)
        return answer

    def open(self, html, address="", width=1280, height=800, **options):
        """Open a page, and wait until it is drawn."""
        self.problems.clear()
        path = Path(self._folder.name, "page.html")
        path.write_text(html, encoding="ascii")
        self.call(
            "Emulation.setDeviceMetricsOverride",
            width=width,
            height=height,
            deviceScaleFactor=options.get("density", 1),
            mobile=options.get("mobile", False),
        )
        dark = "dark" if options.get("dark") else "light"
        self.call(
            "Emulation.setEmulatedMedia",
            features=[
                {"name": "prefers-color-scheme", "value": dark},
                {"name": "prefers-reduced-motion", "value": "reduce"},
            ],
        )
        self.call("Page.navigate", url="about:blank")
        self.call("Page.navigate", url=path.as_uri() + address)
        self.run("document.readyState === 'complete' || new Promise(r => onload = r)")
        self.wait()
        assert self.problems == [], self.problems

    def wait(self):
        """Wait until the page has drawn its last change."""
        self.run(
            "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
        )

    def run(self, code):
        """Return the value of some JavaScript."""
        answer = self.call(
            "Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True
        )
        assert "exceptionDetails" not in answer, answer
        return answer["result"].get("value")

    def text(self, selector):
        code = f"document.querySelector({json.dumps(selector)}).innerText"
        return self.run(code)

    def press(self, selector):
        """Click a button with the mouse."""
        x, y = self.run(
            f"(() => {{ const e = document.querySelector({json.dumps(selector)});"
            "e.scrollIntoView({block: 'nearest'}); const r = e.getBoundingClientRect();"
            "return [r.x + r.width / 2, r.y + r.height / 2]; })()"
        )
        self.click(x, y)

    def mouse(self, kind, x, y, **options):
        self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, **options)

    def click(self, x, y):
        self.drag((x, y))

    def drag(self, *points, **options):
        """Press the button at the first point and let it go at the last one."""
        self.mouse("mouseMoved", *points[0])
        options = {"button": "left", "buttons": 1, "clickCount": 1, **options}
        self.mouse("mousePressed", *points[0], **options)
        for point in points[1:]:
            self.mouse("mouseMoved", *point, **options)
        self.mouse("mouseReleased", *points[-1], **{**options, "buttons": 0})
        self.wait()

    def type(self, name):
        """Press one of the keyboard, such as "a" or "Escape"."""
        text = "\r" if name == "Enter" else name if len(name) == 1 else ""
        # Without its number, these do nothing to what has the focus.
        number = {"Tab": 9, "Enter": 13, " ": 32}.get(name, 0)
        options = {"key": name, "windowsVirtualKeyCode": number}
        self.call("Input.dispatchKeyEvent", type="keyDown", text=text, **options)
        self.call("Input.dispatchKeyEvent", type="keyUp", **options)
        self.wait()

    def photo(self, path):
        data = self.call("Page.captureScreenshot", format="png")["data"]
        Path(path).write_bytes(base64.b64decode(data))
