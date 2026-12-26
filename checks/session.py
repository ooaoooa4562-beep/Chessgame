"""Real ASGI and disposable data. On Windows, use a subprocess-capable event loop for Stockfish."""

import hmac
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode, urlsplit

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path(os.getenv("NEX_TEST_OUTPUT", ROOT / "test-results"))
CHROME = os.getenv("CHROMIUM_PATH") or shutil.which("chromium")
BROWSER = os.getenv("NEX_BROWSER", "chromium")


@contextmanager
def database(temp):
    # Do not inherit DATABASE_URL or REDIS_URL from an operator's shell.
    dsn = os.getenv("NEX_E2E_POSTGRES")
    if not dsn:
        yield "sqlite:///" + str(temp / "test.sqlite3")
        return
    import psycopg
    from psycopg import sql

    base = urlsplit(dsn)
    if (base.hostname or "localhost") not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("NEX_E2E_POSTGRES must point to a local test server")
    name = "nex_browser_" + secrets.token_hex(8)
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield (
                dsn.replace(base.path + "?", "/" + name + "?", 1)
                if base.query
                else dsn.removesuffix(base.path) + "/" + name
            )
        finally:
            connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )


@contextmanager
def server():
    with (
        TemporaryDirectory(prefix="nex-browser-") as folder,
        database(Path(folder)) as db,
    ):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        token = secrets.token_hex(32)
        env = {
            **os.environ,
            "DEBUG": "1",
            "PORT": str(port),
            "BOT_TOKEN": token,
            "BOT_USERNAME": "",
            "SECRET_KEY": secrets.token_hex(40),
            "DATABASE_URL": db,
            "REDIS_URL": os.getenv("NEX_E2E_REDIS", ""),
            "TRUST_PROXY": "0",
            "RENDER_EXTERNAL_HOSTNAME": "",
            "PYTHONUNBUFFERED": "1",
        }
        if os.name == "nt":
            # Spawn the interpreter itself. Terminating a venv launcher can leave
            # its child holding the SQLite database and test port on Windows.
            env["PYTHONPATH"] = os.pathsep.join(sys.path)
        url = f"http://127.0.0.1:{port}"
        OUTPUT.mkdir(parents=True, exist_ok=True)
        log = OUTPUT / "browser-server.log"
        subprocess.run(
            [sys.executable, "manage.py", "migrate", "--noinput"],
            cwd=ROOT,
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        with log.open("w") as stream:
            child = subprocess.Popen(
                [
                    sys._base_executable,
                    "-m",
                    "uvicorn",
                    "config.asgi:application",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--loop",
                    "asyncio",
                    "--lifespan",
                    "off",
                ]
                if os.name == "nt"
                else [
                    sys.executable,
                    "-m",
                    "daphne",
                    "-b",
                    "127.0.0.1",
                    "-p",
                    str(port),
                    "config.asgi:application",
                ],
                env=env,
                cwd=ROOT,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
            try:
                with httpx.Client(timeout=1, trust_env=False) as http:
                    for _ in range(240):
                        if child.poll() is not None:
                            raise RuntimeError(log.read_text()[-1800:])
                        try:
                            if http.get(url + "/health").status_code == 200:
                                break
                        except httpx.TransportError:
                            pass
                        time.sleep(0.1)
                    else:
                        raise TimeoutError(log.read_text()[-1800:])
                yield url, token
            finally:
                child.terminate()
                try:
                    child.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise


def init_data(token, uid, name):
    fields = {
        "query_id": "browser-test",
        "auth_date": str(int(time.time())),
        "user": json.dumps({"id": uid, "first_name": name}),
    }
    key = hmac.digest(b"WebAppData", token.encode(), "sha256")
    body = "\n".join(k + "=" + v for k, v in sorted(fields.items()))
    fields["hash"] = hmac.new(key, body.encode(), "sha256").hexdigest()
    return urlencode(fields)


class Session:
    def __init__(self, browser, url, token):
        self.browser = browser
        self.url = url
        self.token = token
        self.errors = []
        self.sockets = []
        self.responses = []

    def page(
        self,
        uid=None,
        name="Алиса",
        width=1340,
        height=850,
        touch=False,
        path="/",
        http_only=False,
        reduced_motion=False,
        storage=None,
    ):
        browser_context = self.browser.new_context(
            viewport={"width": width, "height": height},
            is_mobile=touch and BROWSER != "firefox",
            has_touch=touch,
            device_scale_factor=1,
            locale="ru-RU",
            reduced_motion="reduce" if reduced_motion else "no-preference",
            storage_state=storage,
            base_url=self.url,
        )
        browser_context.set_default_timeout(18000)
        if http_only:
            # Do not block the Playwright dispatcher inside a synchronous close
            # callback. This peer has HTTP only. The other peer tests reconnect.
            browser_context.add_init_script(
                'Object.defineProperty(window, "WebSocket", {value: undefined})'
            )
        if uid:
            signed = init_data(self.token, uid, name)
            # Stub only the host bridge. Django validates the genuine HMAC format.
            browser_context.add_init_script(
                script="""
                window.Telegram={WebApp:{
                    initData:"""
                + json.dumps(signed)
                + """,
                    initDataUnsafe:{}, isVersionAtLeast:()=>true, isFullscreen:false,
                    requestFullscreen(){this.isFullscreen=true},exitFullscreen(){this.isFullscreen=false},
                    BackButton:{hide(){},show(){},onClick(fn){this.fn=fn}},
                    onEvent(){},expand(){},ready(){},disableVerticalSwipes(){},
                    setHeaderColor(){},setBackgroundColor(){}
                }};
            """
            )
        page = browser_context.new_page()
        page.on(
            "pageerror",
            lambda error: (
                print(error.stack, flush=True),
                self.errors.append((page.url, str(error))),
            ),
        )
        page.on("websocket", lambda socket: self.sockets.append(socket.url))
        page.on(
            "response",
            lambda r: (
                self.responses.append((r.status, r.url)) if r.status >= 400 else None
            ),
        )
        page.on(
            "dialog",
            lambda dialog: (
                self.errors.append(("native dialog", dialog.message)),
                dialog.dismiss(),
            ),
        )
        page.goto(path, wait_until="domcontentloaded")
        page.wait_for_function(
            "typeof authReady!=='undefined' && authReady && (state || document.querySelector('#homeBoard .sq'))"
        )
        page.evaluate("document.fonts.ready")
        return page

    def capture(self, name):
        for i, context in enumerate(self.browser.contexts):
            for n, page in enumerate(context.pages):
                if not page.is_closed():
                    print(
                        f"Page {i}.{n}",
                        page.url,
                        page.locator("body").inner_text()[-700:],
                    )
                    page.screenshot(path=OUTPUT / f"{name}-{i}-{n}.png")
        print("JS errors", self.errors, "failed responses", self.responses[-6:])

    def cleanup(self):
        for context in list(self.browser.contexts):
            context.close()


@contextmanager
def running():
    with server() as (url, token), sync_playwright() as p:
        browser = getattr(p, BROWSER).launch(
            headless=True,
            **(
                {"executable_path": CHROME, "args": ["--disable-dev-shm-usage"]}
                if BROWSER == "chromium"
                else {}
            ),
        )
        sess = Session(browser, url, token)
        print(
            "Server",
            url,
            "Database",
            "PostgreSQL" if os.getenv("NEX_E2E_POSTGRES") else "SQLite",
            "Channel layer",
            "Redis" if os.getenv("NEX_E2E_REDIS") else "in-memory",
            BROWSER,
            browser.version,
            flush=True,
        )
        try:
            yield sess
            assert not sess.errors, sess.errors
        finally:
            sess.cleanup()
            browser.close()
