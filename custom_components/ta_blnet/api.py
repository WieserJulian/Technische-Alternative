"""BL-NET (Technische Alternative) web scraper. No Home Assistant imports."""
import asyncio
import re
from urllib.parse import quote

import aiohttp

DENIED = "Zugang verweigert"
_NUM = re.compile(r"(-?\d+(?:,\d+)?) ?([^\d\s]+)?$")
_MODE = re.compile(r"(AUTO|HAND)(?:/(EIN|AUS))?")


class AuthError(Exception):
    """Wrong password."""


class SessionExpired(Exception):
    """BL-NET answered with the access denied page."""


def _rows(html: str) -> list[list[str]]:
    """Split the value block of a 5805xx/5806xx page into rows of text lines."""
    m = re.search(r'<div class="c" style="width:21em;">(.*?)</div>', html, re.S)
    if not m:
        return []
    body = re.sub(r"<button.*?</button>", "", m.group(1), flags=re.S)
    body = body.replace("&nbsp;", " ").replace("&deg;", "°").replace("PAR?", "")
    body = re.sub(r"<br\s*/?>", "\n", body)
    body = re.sub(r"<[^>]+>", "", body)
    rows: list[list[str]] = []
    for line in (x.strip() for x in body.split("\n")):
        if not line:
            continue
        if re.match(r"\d+:", line):
            rows.append([line])
        elif rows:
            rows[-1].append(line)
    return rows


def _num(text: str):
    m = _NUM.search(text)
    if not m:
        return None, None
    return float(m.group(1).replace(",", ".")), m.group(2)


def _head(row: list[str]) -> tuple[int, str]:
    idx, name = row[0].split(":", 1)
    return int(idx), name.strip()


def parse_inputs(html: str) -> dict[int, dict]:
    out = {}
    for row in _rows(html):
        idx, name = _head(row)
        if name.startswith("-----") or len(row) < 2:
            continue
        value, unit = _num(row[1])
        out[idx] = {"name": name, "value": row[1] if value is None else value, "unit": unit}
    return out


def parse_outputs(html: str) -> dict[int, dict]:
    ctrl = {int(i[4:6], 16): i[:6] for i in re.findall(r'id="([A-Z][0-9A-F]{7})"', html)}
    out: dict[int, dict] = {}
    for row in _rows(html):
        idx, name = _head(row)
        if name.startswith("-----"):
            continue
        if name.startswith("zu:"):  # second line of a mixer (previous output)
            prev = out.get(idx - 1)
            if prev and name.endswith("EIN"):
                prev["state"] = "ZU"
            continue
        o = {"name": name, "kind": "digital", "mode": None, "state": None, "value": None,
             "unit": None, "ctrl": ctrl.get(idx)}
        for line in row[1:]:
            if m := _MODE.fullmatch(line):
                o["mode"], o["state"] = m.group(1), m.group(2)
            elif line.startswith("auf:"):  # mixer
                o["kind"], o["state"] = "mixer", "AUF" if line.endswith("EIN") else "AUS"
            elif o["value"] is None and re.search(r"\d", line):
                o["value"], o["unit"] = _num(line)
                o["kind"] = "analog"
        out[idx] = o
    return out


def parse_monitor(html: str) -> dict[int, dict]:
    """CAN monitor style page: 'Label: value unit' lines."""
    m = re.search(r'<div class="c" style="width:21em;">(.*?)</div>', html, re.S)
    text = re.sub(r"<[^>]+>", "\n", (m.group(1) if m else "").replace("&nbsp;", " ")
                  .replace("&deg;", "°"))
    out = {}
    for line in (x.strip() for x in text.split("\n")):
        if ":" in line:
            label, rest = line.split(":", 1)
            value, unit = _num(rest.strip())
            if value is not None:
                out[len(out) + 1] = {"name": label.strip().rstrip("."), "value": value, "unit": unit}
    return out


def parse_options(html: str) -> tuple[str, dict[str, str]] | None:
    """par.htm answer -> (form field name, {label: value})."""
    m = re.search(r'<select name="([^"]+)"', html)
    if not m:
        return None
    return m.group(1), {lbl: val for val, lbl in
                        re.findall(r'<option value="([^"]+)"[^>]*>([^<]+)</option>', html)}


class BlnetApi:
    def __init__(self, host: str, password: str, session: aiohttp.ClientSession):
        self.base = f"http://{host}"
        self._password = password
        self._session = session
        self._timeout = aiohttp.ClientTimeout(total=15)
        self._cookie: str | None = None
        # ponytail: one lock per api object; BL-NET has one global session and
        # server-side node selection, so every request sequence is serialized.
        self._lock = asyncio.Lock()
        self.options: dict[tuple[int, str], tuple[str, dict[str, str]]] = {}

    async def _get(self, path: str) -> str:
        headers = {"Cookie": self._cookie} if self._cookie else {}
        async with self._session.get(self.base + path, headers=headers,
                                     timeout=self._timeout) as r:
            r.raise_for_status()
            text = (await r.read()).decode("latin-1")
        if DENIED in text:
            raise SessionExpired(path)
        return text

    async def _login(self) -> None:
        # Field order matters to the BL-NET; aiohttp's cookie jar drops cookies
        # from bare IPs, so the TAID cookie is handled by hand.
        body = f"blu=1&blp={quote(self._password)}&bll=Login"
        async with self._session.post(
            self.base + "/main.html", data=body, timeout=self._timeout,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        ) as r:
            r.raise_for_status()
            m = re.search(r'TAID="?[^";]+"?', r.headers.get("Set-Cookie", ""))
        if not m:
            raise AuthError
        self._cookie = m.group(0)

    async def _logout(self) -> None:
        try:
            await self._get("/main.html?blL=1")
        except Exception:  # noqa: BLE001 - logout is best effort
            pass
        self._cookie = None

    async def _session_run(self, fn):
        async with self._lock:
            for attempt in (1, 2):
                await self._login()
                try:
                    return await fn()
                except SessionExpired:
                    if attempt == 2:
                        raise
                finally:
                    await self._logout()

    async def _select(self, node: int) -> None:
        await self._get(f"/can.htm?blaB={node}")

    async def _read_all(self) -> dict[int, dict]:
        nodes = [int(n) for n in re.findall(r'name="blaB"[^>]*value="(\d+)"',
                                            await self._get("/can.htm"))]
        data = {}
        for node in nodes:
            await self._select(node)
            page = await self._get("/580500.htm")
            title = re.search(r"<title>([^<]*)</title>", page)
            ntype = (title.group(1) if title else "").split(" / ")[0] or f"Node {node}"
            inputs = parse_inputs(page)
            if not inputs:  # no UVR input page ("Seite nicht verfuegbar"), e.g. CAN monitor
                data[node] = {"type": ntype, "outputs": {},
                              "inputs": parse_monitor(await self._get("/580000.htm"))}
                continue
            outputs = parse_outputs(await self._get("/580600.htm"))
            for o in outputs.values():
                key = (node, o["ctrl"])
                if o["ctrl"] and key not in self.options:
                    if opts := parse_options(await self._get(f"/par.htm?blp={o['ctrl']}01")):
                        self.options[key] = opts
            data[node] = {"type": ntype, "inputs": inputs, "outputs": outputs}
        return data

    async def fetch_all(self) -> dict[int, dict]:
        return await self._session_run(self._read_all)

    async def set_output(self, node: int, ctrl: str, label: str) -> None:
        field, opts = self.options[(node, ctrl)]

        async def _write():
            await self._select(node)
            await self._get(f"/580600.htm?{field}={opts[label]}")

        await self._session_run(_write)
