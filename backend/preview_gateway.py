"""Loopback-only gateway for owner-authorized generated web apps."""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select

from .build_profiles import BUILD_PROFILES, profile_digest
from .config import DATA, LOCAL_WEB_BUILD
from .db import PreviewRun, transaction
from .sandboxes import DockerSandbox, DockerSandboxProvider, SandboxError, SandboxSpec, sbx_checked
from .web_build import prepare_candidate, sandbox_command
from .web_source import load_source

PORT = 8010
LIFETIME = 900
HOST = re.compile(r"([0-9a-f]{32})\.localhost:8010\Z")
COOKIE = "agenthive_preview"
MAX_REQUEST = 32768
MAX_RESPONSE = 640_000
ACTIVE = ("queued", "starting", "ready", "cleaning")
logger = logging.getLogger(__name__)

BRIDGE = """
import base64,json,http.client,sys
method,path,headers,payload,max_response=json.loads(sys.argv[1])
connection=http.client.HTTPConnection("127.0.0.1",8080,timeout=5)
try:
    connection.request(method,path,body=base64.b64decode(payload) if payload else None,headers=headers)
    result=connection.getresponse()
    body=result.read(max_response+1)
    if len(body)>max_response:
        sys.exit(3)
    print(json.dumps([result.status,result.getheader("Content-Type"),result.getheader("Location"),
                      base64.b64encode(body).decode("ascii")]))
finally:
    connection.close()
"""

CLAIM = """<!doctype html><meta charset="utf-8"><title>AgentHive preview</title>
<p id="status">Opening private preview…</p>
<script>
const ticket = location.hash.slice(1);
history.replaceState(null, "", location.pathname);
fetch(location.pathname, {method:"POST",body:ticket}).then(response => {
  if (response.ok) location.replace("/");
  else document.querySelector("#status").textContent = "Preview access expired. Open it again from AgentHive.";
}).catch(() => {document.querySelector("#status").textContent = "Could not reach the preview gateway.";});
</script>"""


def clock():
    return int(time.time())


def hash_token(value):
    return hashlib.sha256(value.encode()).hexdigest()


def preview_url(run_id):
    return f"http://{UUID(run_id).hex}.localhost:{PORT}"


def sandbox_name(run_id):
    return "agenthive-preview-" + UUID(run_id).hex


def public_preview(run):
    return {key: getattr(run, key) for key in ("id", "digest", "status", "expires_at", "message")}


def response_headers():
    return {
        "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
        "form-action 'self'; frame-ancestors 'none'; frame-src 'none'; object-src 'none'; "
        "worker-src 'none'; base-uri 'none'",
        "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    }


async def bridge(box, method, path, headers=None, body=b""):
    arguments = json.dumps([method, path, headers or {}, base64.b64encode(body).decode(), MAX_RESPONSE])
    value = await box.execute(("python3", "-I", "-c", BRIDGE, arguments), timeout=8)
    if value.exit_code:
        raise SandboxError("Preview response unavailable.")
    status, kind, location, data = json.loads(value.stdout)
    if type(status) is not int or not 200 <= status <= 599:
        raise ValueError("Invalid preview status")
    payload = base64.b64decode(data, validate=True)
    if len(payload) > MAX_RESPONSE:
        raise ValueError("Preview response exceeds its limit")
    return status, kind, location, payload


def set_state(run_id, status, message=None):
    with transaction(write=True) as db:
        run = db.get(PreviewRun, run_id)
        if run.status in ("starting", "ready"):
            run.status, run.message = status, message
            if status == "ready":
                run.expires_at = clock() + LIFETIME


async def run_preview(run_id, project_id, digest, pinned):
    try:
        record = load_source(DATA, project_id, digest)
        profile = BUILD_PROFILES[record["runtime"]]
        if not profile.health or profile_digest(record["runtime"]) != pinned:
            raise SandboxError("The build profile changed. Rebuild this revision before previewing.")
        kit = {"kit": profile.kit} if profile.kit else {}
        provider = DockerSandboxProvider(name=sandbox_name(run_id), **kit)
        box = await provider.create(SandboxSpec("python", registries=profile.registries))
        try:
            async with asyncio.timeout(360):
                await prepare_candidate(box, record, profile)
            server = asyncio.create_task(box.execute(sandbox_command(profile.start, "candidate"), timeout=LIFETIME + 20))
            try:
                for _ in range(15):
                    if server.done():
                        raise SandboxError("The app exited during startup.")
                    try:
                        status, _, _, _ = await bridge(box, "GET", profile.health)
                        if status == 200:
                            break
                    except (SandboxError, TimeoutError):
                        pass
                    await asyncio.sleep(0.4)
                else:
                    raise SandboxError("The app did not become ready.")
                set_state(run_id, "ready")
                while not server.done():
                    with transaction() as db:
                        run = db.get(PreviewRun, run_id)
                        if run.status != "ready" or run.expires_at <= clock():
                            break
                    await asyncio.wait({server}, timeout=1)
                if server.done():
                    raise SandboxError("The preview app stopped.")
            finally:
                server.cancel()
                await asyncio.gather(server, return_exceptions=True)
        finally:
            await box.destroy()
        set_state(run_id, "expired")
    except (SandboxError, OSError, LookupError, ValueError, TimeoutError) as error:
        logger.warning("Preview %s stopped: %s", run_id, type(error).__name__)
        set_state(run_id, "cleaning", "The preview failed or timed out. You can relaunch it after cleanup.")


async def reconcile(run_id):
    try:
        name = sandbox_name(run_id)
        if name in (await sbx_checked("ls", "--quiet")).splitlines():
            await DockerSandbox(name).destroy()
    except (SandboxError, OSError, TimeoutError):
        return
    with transaction(write=True) as db:
        run = db.get(PreviewRun, run_id)
        run.status = "failed" if run.message else "expired"


async def worker():
    with transaction(write=True) as db:
        for run in db.scalars(select(PreviewRun).where(PreviewRun.status.in_(("starting", "ready")))):
            run.status = "cleaning"
            run.message = "The preview gateway restarted. Relaunch this revision."
    while True:
        work = None
        with transaction(write=True) as db:
            run = db.scalar(select(PreviewRun).where(PreviewRun.status == "cleaning").limit(1))
            if run:
                work = (run.id,)
            else:
                run = db.scalar(select(PreviewRun).where(PreviewRun.status == "queued")
                                .order_by(PreviewRun.created_at).limit(1))
                if run:
                    if run.expires_at <= clock():
                        run.status = "expired"
                    else:
                        run.status = "starting"
                        work = (run.id, run.project_id, run.digest, run.profile_digest)
        if work and len(work) == 1:
            await reconcile(*work)
        elif work:
            await run_preview(*work)
        await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(_app):
    from .build_jobs import worker_lock

    if not LOCAL_WEB_BUILD:
        raise RuntimeError("The preview gateway requires the single-user local build profile.")
    with worker_lock("preview-worker.lock"):
        task = asyncio.create_task(worker())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def preview_id(request):
    match = HOST.fullmatch(request.headers.get("host", ""))
    return str(UUID(hex=match[1])) if match else None


def ready(db, run_id):
    run = db.get(PreviewRun, run_id) if run_id else None
    return run if run and run.status == "ready" and run.expires_at > clock() else None


async def bounded_body(request, limit):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise ValueError("Request exceeds its limit")
    return bytes(body)


@app.get("/_agenthive/claim")
async def claim_page(request: Request):
    if not preview_id(request):
        return Response(status_code=404)
    return HTMLResponse(CLAIM, headers=response_headers())


@app.post("/_agenthive/claim")
async def claim(request: Request):
    run_id = preview_id(request)
    if not run_id or request.headers.get("origin") != preview_url(run_id):
        return Response(status_code=403)
    try:
        ticket = (await bounded_body(request, 128)).decode("ascii")
    except (ValueError, UnicodeError):
        return Response(status_code=400)
    token = secrets.token_urlsafe(32)
    with transaction(write=True) as db:
        run = ready(db, run_id)
        if (not run or not run.ticket_hash or not run.ticket_expires_at or run.ticket_expires_at <= clock()
                or not hmac.compare_digest(run.ticket_hash, hash_token(ticket))):
            return Response(status_code=403)
        run.ticket_hash = None
        run.ticket_expires_at = None
        run.session_hash = hash_token(token)
        age = run.expires_at - clock()
    response = Response(status_code=204, headers=response_headers())
    response.set_cookie(COOKIE, token, max_age=age, httponly=True, samesite="strict")
    return response


@app.api_route("/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"])
async def proxy(path: str, request: Request):
    run_id = preview_id(request)
    with transaction() as db:
        run = ready(db, run_id)
        cookie = request.cookies.get(COOKIE, "")
        if not run or not run.session_hash or not hmac.compare_digest(run.session_hash, hash_token(cookie)):
            return Response("Open this preview from AgentHive.", status_code=403, headers=response_headers())
    if request.method not in ("GET", "HEAD") and request.headers.get("origin") != preview_url(run_id):
        return Response(status_code=403)
    try:
        raw_path = request.scope.get("raw_path", b"/").decode("ascii")
        query = request.scope["query_string"].decode("ascii")
        target = raw_path + ("?" + query if query else "")
        if not raw_path.startswith("/") or raw_path.startswith("//") or len(target) > 2000:
            raise ValueError("Invalid preview path")
        body = await bounded_body(request, MAX_REQUEST)
        headers = {key: request.headers[key] for key in ("accept", "content-type") if key in request.headers}
        status, kind, location, content = await bridge(DockerSandbox(sandbox_name(run_id)), request.method,
                                                      target, headers, body)
        result_headers = response_headers()
        if kind and re.fullmatch(r"[ -~]{1,180}", kind):
            result_headers["Content-Type"] = kind
        if location and 300 <= status < 400:
            parsed = urlsplit(location)
            if (not location.startswith("/") or location.startswith("//") or "\\" in location
                    or parsed.scheme or parsed.netloc or not re.fullmatch(r"[!-~]{1,2000}", location)):
                return Response("Preview redirect blocked.", status_code=502, headers=result_headers)
            result_headers["Location"] = location
        return Response(content, status_code=status, headers=result_headers)
    except (SandboxError, OSError, TypeError, ValueError, TimeoutError):
        return Response("The preview could not complete this request.", status_code=502, headers=response_headers())


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)
