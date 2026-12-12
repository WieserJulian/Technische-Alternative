"""Fake BL-NET web server serving the saved pages. Nothing here ever touches a real device."""
import asyncio
import json
from pathlib import Path
from urllib.parse import quote

from aiohttp import web

FIX = Path(__file__).parent / "fixtures"
PAR = json.loads((FIX / "par_options.json").read_text())
NOT_AVAILABLE = (FIX / "pages" / "n1_580200.htm").read_bytes()
DENIED = b"<html><body>Zugang verweigert</body></html>"
TOKEN = 'TAID="tok123"'


class FakeBlnet:
    """Mimics login/cookie, global server-side node selection, par.htm and parameter writes."""

    def __init__(self, password: str = "p&ss w0rd"):
        self.password = password
        self.node = 1
        self.logged_in = False
        self.expire = 0  # next N page requests answer "Zugang verweigert" (session expired)
        self.fail_logout = False
        self.delay = 0.0  # seconds every non-login request is held back
        self.fail: dict[str, int] = {}  # page id -> next N requests for it answer HTTP 500 (a stalled page)
        self.requests: list[str] = []
        self.logins = self.logouts = 0
        self.writes: list[tuple[int, str, str]] = []  # (node, page id, query)
        self.app = web.Application()
        self.app.router.add_route("*", "/{tail:.*}", self.handle)

    async def handle(self, request: web.Request) -> web.Response:
        path = request.path_qs
        self.requests.append(path)
        if request.method == "POST":  # login; field order matters on the real device
            body = await request.text()
            ok = body == f"blu=1&blp={quote(self.password)}&bll=Login"
            self.logged_in = ok
            self.logins += ok
            return web.Response(body=b"<html>main</html>",
                                headers={"Set-Cookie": TOKEN + "; path=/"} if ok else {})
        if path == "/main.html?blL=1":
            self.logouts += 1
            self.logged_in = False
            return web.Response(status=500 if self.fail_logout else 200, body=b"bye")
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.expire and self.logged_in:
            self.expire -= 1
            self.logged_in = False
        if not self.logged_in or request.headers.get("Cookie") != TOKEN:
            return web.Response(body=DENIED)
        if request.path == "/can.htm":
            if "blaB" in request.query:
                self.node = int(request.query["blaB"])
            radios = "".join(f'<input type="radio" name="blaB" value="{n}">' for n in (1, 2))
            return web.Response(body=f"<html><form>{radios}</form></html>".encode())
        if request.path == "/par.htm":
            return web.Response(body=PAR.get(request.query["blp"], "<html></html>").encode("latin-1"))
        pid = request.path[1:7]
        if self.fail.get(pid):
            self.fail[pid] -= 1
            return web.Response(status=500)
        if request.query_string:
            self.writes.append((self.node, pid, request.query_string))
        file = FIX / "pages" / f"n{self.node}_{pid}.htm"
        gone = NOT_AVAILABLE.replace(b"UVR1611", b"CAN_MON") if self.node == 2 else NOT_AVAILABLE
        return web.Response(body=file.read_bytes() if file.exists() else gone)
