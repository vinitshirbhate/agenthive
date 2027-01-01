"""Fixed observation program executed in a credential-free verifier sandbox."""

import base64
import http.client
import json
import os
import selectors
import signal
import subprocess
import sys
import time

LIMIT = 16384
PLAYWRIGHT = """
let chromium;
try { ({ chromium } = require("playwright")); } catch { process.exit(2); }
(async () => {
  const input = JSON.parse(process.argv[1]);
  const origin = "http://127.0.0.1:8080";
  let browser;
  try { browser = await chromium.launch(); } catch { process.exit(2); }
  try {
    const context = await browser.newContext({ serviceWorkers: "block" });
    await context.route("**/*", route => {
      const url = new URL(route.request().url());
      return url.origin === origin ? route.continue() : route.abort();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(2500);
    await page.goto(origin + input.path);
    for (const step of input.steps) {
      if (step.action === "fill") await page.getByLabel(step.label, { exact: true }).fill(step.value);
      else await page.getByRole(step.role, { name: step.label, exact: true }).click();
    }
    await page.getByText(input.visible_text, { exact: true }).waitFor({ state: "visible" });
  } finally {
    await browser.close();
  }
})().catch(() => { process.exitCode = 1; });
"""


def observation(code=None, body=b"", error=None):
    if len(body) > LIMIT:
        body, error = b"", "output_limit"
    return {"code": code, "body": base64.b64encode(body).decode("ascii"), "error": error}


def stop(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait(timeout=3)


def request(method, path, body=None, *, limit=LIMIT + 1):
    client = http.client.HTTPConnection("127.0.0.1", 8080, timeout=3)
    try:
        headers = {} if body is None else {"Content-Type": "application/json"}
        client.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        response = client.getresponse()
        return observation(response.status, response.read(limit))
    except (OSError, http.client.HTTPException, ValueError):
        return observation(error="unreachable")
    finally:
        client.close()


def wait_for_health(server, route):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and server.poll() is None:
        health = request("GET", route, limit=1)
        if health["code"] == 200 and health["body"]:
            return True
        time.sleep(0.2)
    return False


def cli(command, args):
    with subprocess.Popen([*command, *args], cwd="candidate", stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True) as process:
        try:
            deadline = time.monotonic() + 10
            output = bytearray()
            with selectors.DefaultSelector() as monitor:
                monitor.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not monitor.select(remaining):
                        return observation(error="timed_out")
                    chunk = os.read(process.stdout.fileno(), min(4096, LIMIT + 1 - len(output)))
                    if not chunk:
                        return observation(process.wait(timeout=max(0.01, remaining)), output)
                    output.extend(chunk)
                    if len(output) > LIMIT:
                        return observation(error="output_limit")
        except subprocess.TimeoutExpired:
            return observation(error="timed_out")
        finally:
            stop(process)


def browser(case):
    with subprocess.Popen(["node", "-e", PLAYWRIGHT, json.dumps(case)], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True) as process:
        try:
            code = process.wait(timeout=20)
            return observation(code, error="browser_unavailable" if code == 2 else None)
        except subprocess.TimeoutExpired:
            return observation(error="timed_out")
        finally:
            stop(process)


def main():
    settings = json.loads(sys.argv[1])
    cases = settings["cases"]
    command = settings["start"]
    if settings["health"] is None:
        startup = cli(command, [])
        if startup["code"] != 0 or startup["error"]:
            sys.exit(2)
        observed = [cli(command, case["args"]) for case in cases]
    else:
        with subprocess.Popen(command, cwd="candidate", stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True) as server:
            try:
                if not wait_for_health(server, settings["health"]):
                    sys.exit(2)
                observed = [browser(case) if case["kind"] == "browser"
                            else request(case["method"], case["path"], case.get("body")) for case in cases]
            finally:
                stop(server)
    print(json.dumps(observed, separators=(",", ":")))


if __name__ == "__main__":
    main()
