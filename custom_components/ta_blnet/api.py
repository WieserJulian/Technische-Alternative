"""BL-NET (Technische Alternative) web scraper. No Home Assistant imports."""
import asyncio
import html as htmllib
import logging
import re
from urllib.parse import quote

import aiohttp

_LOGGER = logging.getLogger(__name__)
DENIED = "Zugang verweigert"
_NUM = re.compile(r"(-?\d+(?:,\d+)?) ?([^\d\s]+)?$")
_MODE = re.compile(r"(AUTO|HAND)(?:/(EIN|AUS))?")

# Pages that must never be requested: data management (destructive) and pages that hang the device.
BLOCKED = {"580B00", "581300", "581400", "581500", "581900", "581A00", "581B00", "581C00", "581D00", "582200",
           "582F00", "583000"}
# (regex on the page id, group); first match wins.
PAGE_GROUPS = (
    ("580500", "inputs"), ("580600", "outputs"), ("580400", "overview"), ("580300", "clock"),
    ("580100|581E01", "version"), ("580000|580701|580800", "menu"),
    ("580C", "input_param"), ("580D", "output_param"), ("580E", "function"), ("580F", "time_program"),
    ("582B", "antiblock"), ("582D", "output_status"), ("582E", "datalog"),
    ("5809|582[6-9AC]|583[0-9A-C]", "network"), ("582[345]", "message"), ("59|5A", "function_detail"),
)
_FAST_GROUPS = {"inputs", "outputs", "overview", "clock", "function", "monitor"}
_FAST_PREFIX = ("5905", "5932", "5952", "5825")  # function status pages, message outputs


class AuthError(Exception):
    """Wrong password."""


class SessionExpired(Exception):
    """BL-NET answered with the access denied page."""


_BLOCK = re.compile(r'<div class="c" style="width:21em;">(.*?)</div>', re.S)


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
    return m.group(1), {" ".join(htmllib.unescape(lbl).split()): val for val, lbl in
                        re.findall(r'<option value="([^"]+)"[^>]*>([^<]+)</option>', html)}

def page_group(pid: str) -> str:
    return next((g for pat, g in PAGE_GROUPS if re.match(pat, pid.upper())), "other")


def is_fast(pid: str) -> bool:
    return page_group(pid) in _FAST_GROUPS or pid.upper().startswith(_FAST_PREFIX)


# --- generic page parser -------------------------------------------------------------------------------
# Markers inside the value block: \x00ID\x00 = editable parameter, \x01PID\x01 = link to a sub page.
_PARAM = re.compile(r'<span id="([0-9A-F]{8})">.*?</span>', re.S)
_LINK = re.compile(r"<button[^>]*location\.href='([0-9A-F]{6})\.htm'[^>]*>.*?</button>", re.S)
_TIME = re.compile(r"(\d\d,\d\d) ?- ?(\d\d,\d\d)(?: Uhr)?")
_DURATION = re.compile(r"(\d+) Std (\d+) Min")
_VALUE = re.compile(r"(-?\d+(?: \d{3})*(?:,\d+)?) ?([^\d\s.,-]\S*)?")
_BARE_NUMBER = re.compile(r"([\w.]+) +(-?\d+(?:,\d+)?) ?([^\d\s]\S*)")  # "DIFFERENZ 0,00 K"
_WEEKDAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_VERSION_LINES = ("Bezeichnung", "Version", "Programm")  # bare lines above "Betriebssyst:" on 580100
_CLOCK = {"14": "Tag", "15": "Monat", "16": "Jahr", "13": "Zeitmodus", "12": "Stunde", "11": "Minute"}
_LIST = re.compile(r"\d+(?: \d{1,2})+")  # "9 10 11 12": output lists, never a value


def _clean(text: str) -> str:
    return " ".join(text.replace("PAR?", "").split())


def _classify(text: str) -> tuple[str, float | None, str | None]:
    if (m := _DURATION.fullmatch(text)):
        return "number", int(m[1]) + int(m[2]) / 60, "h"
    if not re.fullmatch(r"\d\d,\d\d( Uhr)?", text) and (m := _VALUE.fullmatch(text)):
        return "number", float(m[1].replace(" ", "").replace(",", ".")), m[2]
    return ("state" if text.lower() in ("ein", "aus", "ja", "nein") else "text"), None, None


def _item(section, label, text, param=None, kind=None) -> dict:
    text = _clean(text)
    kind_, value, unit = _classify(text)
    if kind:  # forced kind (check, version text): no numeric value
        value = unit = None
    return {"key": param, "section": section, "label": _clean(label) or section or text, "text": text,
            "value": value, "unit": unit, "param": param, "kind": kind or kind_}


def _line_items(section, raw: str, slot: int) -> list[dict]:
    """Items of one text line (parameter markers still inside); lines without value or parameter yield none."""
    parts = re.split(r"\x00(\w{8})\x00", raw)
    segs, ids = parts[0:-1:2], parts[1::2]  # text before each parameter marker, parameter ids
    if not ids:
        if _clean(raw).endswith(("✓", "✗")):  # check mark rows: "FREIGABE PUMPE ✓"
            label = _clean(raw)[:-1].replace(":", "")
            return [_item(section, label, "on" if "✓" in raw else "off", kind="check")]
        label, sep, val = raw.partition(":")
        if not sep or _clean(val) in ("", "-----", "unbenutzt"):
            return []
        two = re.split(r"\s{2,}", val.strip())  # overview row "3: 32,7 °C  42,1 °C" = inputs 3 and 4
        if label.strip().isdigit() and len(two) == 2 and all(re.search(r"\d|-----", v) for v in two):
            return [_item(section, f"Eingang {int(label) + n}", v) for n, v in enumerate(two) if "-----" not in v]
        return [_item(section, label, val)]
    text = _clean(" ".join(segs))
    if len(ids) == 2 and (m := _TIME.fullmatch(text)):  # time program row "06,00 - 08,00 Uhr"
        return [_item(section, f"{name} {slot}", m[n + 1], ids[n]) for n, name in enumerate(("Beginn", "Ende"))]
    label0, colon, val0 = segs[0].partition(":")
    out = []
    for n, (seg, pid) in enumerate(zip(segs, ids, strict=True)):
        if n == 0 and colon:
            label, val = label0, val0
        elif n == 0 and len(ids) == 1:  # no colon: "IST > SOLL ?  ja" or a bare "unbenutzt"
            head, _, tail = seg.strip().rpartition(" ")
            label, val = (head, tail) if head else (section or "", seg)
        else:  # several parameters in one row (date, scaling): "<label> 2"
            label, val = f"{label0 if colon else section or 'Wert'} {n + 1}", seg.strip(" :-")
        out.append(_item(section, label, val, pid))
    return out


def parse_page(html: str) -> dict:
    """Generic BL-NET page -> header, title, availability, items (see SPEC) and sub page links."""
    def first(pat):
        return _clean(htmllib.unescape(m[1])) if (m := re.search(pat, html, re.S)) else ""

    page = {"header": first(r'<span class="men">(.*?)<br>'), "title": first(r"<title>([^<]*)</title>"),
            "available": False, "items": [], "links": []}
    if not (block := _BLOCK.search(html)):
        return page
    body = _PARAM.sub(lambda m: f"\x00{m[1]}\x00", block[1])
    body = _LINK.sub(lambda m: f"\x01{m[1]}\x01", body)
    body = re.sub(r"<button.*?</button>", "", body, flags=re.S)
    body = re.sub(r"</?[a-zA-Z][^>]*>", "", re.sub(r"<br\s*/?>", "\n", body))
    lines = htmllib.unescape(body).replace("\xa0", " ").split("\n")
    page["available"] = not re.search(r"Seite nicht\s+verfügbar", "\n".join(lines))
    version = any(x.strip().startswith("Betriebssyst:") for x in lines)
    section, prev, i, nver = None, None, 0, 0  # prev: label of the parameter row directly above, if any
    while i < len(lines):
        raw = lines[i]
        i += 1
        above, prev = prev, None
        links = re.findall(r"\x01(\w+)\x01", raw)
        page["links"] += links
        raw = re.sub(r"\x01\w+\x01", "", raw)
        if (links and "\x00" not in raw) or not (text := _clean(re.sub(r"\x00\w+\x00", "", raw))):
            continue  # empty line, or a pure link line ("EINGANGSVARIABLE: [->595001]")
        bare = ":" not in text and "\x00" not in raw  # a line with only a value or a name
        if bare and above and not text.endswith("-") and not _LIST.fullmatch(text) \
                and text not in ("unbenutzt", "-----"):  # bare value under a parameter row
            page["items"].append(_item(section, f"{above} Status", text))
            continue
        if bare and (m := _BARE_NUMBER.fullmatch(text)):
            page["items"].append(_item(section, m[1], f"{m[2]} {m[3]}"))
            continue
        if bare and text in _WEEKDAYS:
            page["items"].append(_item(section, "Wochentag", text))
            continue
        if bare and version and nver < len(_VERSION_LINES):
            page["items"].append(_item(section, _VERSION_LINES[nver], text.removeprefix("V "), kind="text"))
            nver += 1
            continue
        if bare and page["header"] == "FUNKTIONSSTATUS" and not text.endswith(("✓", "✗", "-")) \
                and not _LIST.fullmatch(text) and text not in ("unbenutzt", "-----"):
            if i < len(lines) and lines[i].strip():  # followed by rows: a heading
                section = text
            else:  # check row whose marker is missing = condition not met
                page["items"].append(_item(section, text, "off", kind="check"))
            continue
        if text.endswith(":") and "\x00" not in raw:  # heading, or label whose value is on the next line
            nxt = _clean(lines[i]) if i < len(lines) else ""
            if not nxt or ":" in nxt or "\x01" in lines[i] or _LIST.fullmatch(nxt):
                section = text[:-1].strip()
                continue
            raw, i = raw + lines[i], i + 1
        slot = sum(it["label"].startswith("Beginn") for it in page["items"]) + 1
        page["items"] += (new := _line_items(section, raw, slot))
        prev = new[-1]["label"] if new and new[-1]["param"] else None
    page["links"] = list(dict.fromkeys(page["links"]))
    if page["header"] == "DATUM / UHRZEIT":
        for it in page["items"]:
            if it["param"] and it["param"][:2] in _CLOCK:
                if it["param"][:2] == "13":  # the row text itself is the current mode, e.g. "Normalzeit"
                    it["text"] = it["label"]
                it["label"] = _CLOCK[it["param"][:2]]
    seen: dict[str, int] = {}
    for it in page["items"]:
        key = it["key"] or re.sub(r"\W+", "_", f"{it['section'] or ''} {it['label']}".lower()).strip("_")
        seen[key] = seen.get(key, 0) + 1
        it["key"] = key if seen[key] == 1 else f"{key}_{seen[key]}"
    return page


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

    async def _page(self, node, pid: str) -> dict | None:
        """parse_page of one page; the BL-NET sometimes stalls on a single page: retry once, then skip it."""
        for attempt in (1, 2):
            try:
                return parse_page(await self._get(f"/{pid}.htm"))
            except (asyncio.TimeoutError, aiohttp.ClientError) as err:
                _LOGGER.warning("Node %s page %s failed (attempt %s): %r", node, pid, attempt, err)
        return None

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

    async def _nodes(self) -> list[int]:
        return [int(n) for n in re.findall(r'name="blaB"[^>]*value="(\d+)"', await self._get("/can.htm"))]

    async def _read_all(self) -> dict[int, dict]:
        data = {}
        for node in await self._nodes():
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

    async def discover(self) -> dict:
        """Crawl the menu tree of every node: {"nodes": {node: {"type", "pages": {pid: {...}}}}}."""
        async def _crawl() -> dict:
            nodes = {}
            for node in await self._nodes():
                await self._select(node)
                inputs = parse_page(await self._get("/580500.htm"))
                ntype = inputs["title"].split(" / ")[0] or f"Node {node}"
                if not inputs["available"]:  # CAN monitor: only the start page carries values
                    head = parse_page(await self._get("/580000.htm"))["header"]
                    pages = {"580000": {"header": head, "name": head, "group": "monitor", "fast": True}}
                else:
                    pages, todo, done, unused = {}, ["580000"], {"580500": inputs}, set()
                    while todo:
                        pid = todo.pop(0)
                        if pid in pages or pid in BLOCKED:
                            continue
                        page = done.get(pid) or await self._page(node, pid)
                        if page and page["available"]:
                            bez = next((i["text"] for i in page["items"] if i["label"].rstrip(".") == "BEZ"), None)
                            pages[pid] = {"header": page["header"], "name": bez or page["header"],
                                          "group": page_group(pid), "fast": is_fast(pid)}
                            todo += page["links"]
                            if pid.startswith("5823") and any(i["text"] == "unbenutzt" for i in page["items"]):
                                unused.add(pid[4:])  # message slot not configured
                    for pid in pages:  # no need to poll the state of unconfigured messages every minute
                        if pid.startswith("5825") and pid[4:] in unused:
                            pages[pid]["fast"] = False
                nodes[str(node)] = {"type": ntype, "pages": pages}
            return {"nodes": nodes}

        return await self._session_run(_crawl)

    async def fetch_pages(self, pages: list[tuple[str, str]]) -> dict[str, dict[str, dict]]:
        """[(node, page id)] -> {node: {page id: parse_page()}}, one session, one node selection per node."""
        async def _fetch() -> dict:
            out: dict[str, dict] = {}
            for node in dict.fromkeys(n for n, _ in pages):
                await self._select(int(node))
                out[str(node)] = {}
                for n, pid in pages:
                    if n == node and pid not in BLOCKED and (page := await self._page(node, pid)):
                        out[str(node)][pid] = page
            return out

        return await self._session_run(_fetch)

    async def _par(self, param: str) -> tuple[str, dict[str, str]]:
        if not (opts := parse_options(await self._get(f"/par.htm?blp={param}"))):
            raise ValueError(f"no options for parameter {param}")
        return opts

    async def get_options(self, node, param: str) -> tuple[str, dict[str, str]]:
        """(form field, {label: value}) of an editable parameter; cached."""
        async def _get_opts():
            await self._select(int(node))
            return await self._par(param)

        if (int(node), param) not in self.options:
            self.options[int(node), param] = await self._session_run(_get_opts)
        return self.options[int(node), param]

    async def get_options_many(self, items: list[tuple]) -> dict[tuple[int, str], tuple[str, dict[str, str]]]:
        """Options of many (node, param) in ONE login; cached ones are skipped, unreadable ones left out."""
        todo = sorted({(int(n), p) for n, p in items if (int(n), p) not in self.options})

        async def _get_all() -> None:
            selected = None
            for node, param in todo:
                if node != selected:
                    await self._select(node)
                    selected = node
                try:
                    self.options[node, param] = await self._par(param)
                except ValueError:
                    pass

        if todo:
            await self._session_run(_get_all)
        return {(int(n), p): self.options[int(n), p] for n, p in items if (int(n), p) in self.options}

    async def write(self, node, page: str, param: str, label: str) -> dict:
        """Set a parameter to one of its option labels; returns the re-read page (parse_page)."""
        async def _write() -> dict:
            await self._select(int(node))
            field, opts = self.options[int(node), param] = await self._par(param)  # as the web UI does
            if label not in opts:
                raise ValueError(f"{label!r} is not an option of {param}: {sorted(opts)}")
            await self._get(f"/{page}.htm?{field}={opts[label]}")
            return parse_page(await self._get(f"/{page}.htm"))

        return await self._session_run(_write)

    async def set_output(self, node: int, ctrl: str, label: str) -> None:
        await self.write(node, "580600", f"{ctrl}01", label)
