from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlparse
from urllib.request import urlopen

import httpx

from src.procurement_monitor.clients.base import TenderClient
from src.procurement_monitor.config import Settings
from src.procurement_monitor.keywords import MONITORED_CUSTOMERS
from src.procurement_monitor.models import Tender
from src.procurement_monitor.utils.matching import match_monitored_customer


logger = logging.getLogger(__name__)


class ZakupSkClient(TenderClient):
    source_name = "zakup.sk.kz"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.http = httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers=_browser_headers(settings.zakup_sk_base_url),
        )
        self._used_chrome_fallback = False
        self._chrome_session: _ChromeCdpSession | None = None

    @property
    def used_chrome_fallback(self) -> bool:
        return self._used_chrome_fallback

    def search(self, keyword: str) -> list[Tender]:
        payload = self._fetch_payload(keyword)
        return payload["mapped_items"]

    def debug_search(self, keyword: str) -> dict[str, Any]:
        payload = self._fetch_payload(keyword)
        return {
            "source": self.source_name,
            "keyword": keyword,
            "request": payload["request"],
            "used_chrome_fallback": payload["used_chrome_fallback"],
            "raw_items": payload["raw_items"],
            "raw_details": payload["raw_details"],
            "mapped_items": [tender.to_row() for tender in payload["mapped_items"]],
        }

    def close(self) -> None:
        self.http.close()
        if self._chrome_session is not None:
            self._chrome_session.__exit__(None, None, None)
            self._chrome_session = None

    def _fetch_payload(self, keyword: str) -> dict[str, Any]:
        if self._used_chrome_fallback:
            return self._fetch_payload_chrome(keyword)

        try:
            return self._fetch_payload_httpx(keyword)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 418 or not self.settings.zakup_sk_chrome_fallback_enabled:
                raise
            logger.warning("zakup.sk.kz returned HTTP 418 for httpx; using Chrome fallback")
            self._used_chrome_fallback = True
            return self._fetch_payload_chrome(keyword)

    def _fetch_payload_httpx(self, keyword: str) -> dict[str, Any]:
        url = self._search_url()
        raw_items: list[dict[str, Any]] = []
        raw_details: dict[str, dict[str, Any]] = {}

        # Warm the frontend first; the public API rejects some direct clients.
        self.http.get(self.settings.zakup_sk_base_url).raise_for_status()

        for page in range(max(1, self.settings.zakup_sk_page_limit)):
            params = self._request_params(page)
            body = self._request_body(keyword)
            logger.info("Searching zakup.sk.kz public API for keyword: %s page=%s", keyword, page)
            response = self.http.post(url, params=params, json=body)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, list):
                logger.warning("Unexpected zakup.sk.kz response type: %s", type(data).__name__)
                break
            page_items = [item for item in data if isinstance(item, dict)]
            raw_items.extend(page_items)
            if len(page_items) < self.settings.zakup_sk_page_size:
                break

        if self.settings.zakup_sk_detail_enabled:
            raw_details = self._fetch_details_httpx(raw_items)

        return {
            "request": {
                "url": url,
                "params": self._request_params(0),
                "body": self._request_body(keyword),
                "page_limit": self.settings.zakup_sk_page_limit,
            },
            "used_chrome_fallback": False,
            "raw_items": raw_items,
            "raw_details": raw_details,
            "mapped_items": self._map_items(raw_items, raw_details, keyword),
        }

    def _fetch_details_httpx(self, items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        details: dict[str, dict[str, Any]] = {}
        for item in items:
            tender_id = item.get("id")
            if tender_id in (None, ""):
                continue
            try:
                detail_response = self.http.get(self._detail_url(tender_id))
                detail_response.raise_for_status()
                lots_response = self.http.get(self._lots_url(tender_id), params={"size": 10, "page": 0})
                lots_response.raise_for_status()
                details[str(tender_id)] = {
                    "detail": detail_response.json(),
                    "lots": lots_response.json(),
                }
            except Exception:
                logger.warning("Could not enrich zakup.sk.kz tender_id=%s via httpx detail endpoints", tender_id)
        return details

    def _fetch_payload_chrome(self, keyword: str) -> dict[str, Any]:
        chrome = self._get_chrome_session()
        raw_items = chrome.search(self.settings, keyword)
        raw_details: dict[str, dict[str, Any]] = {}
        if self.settings.zakup_sk_detail_enabled:
            for item in raw_items:
                tender_id = item.get("id")
                if tender_id in (None, ""):
                    continue
                try:
                    raw_details[str(tender_id)] = chrome.detail(self.settings, tender_id)
                except Exception:
                    logger.warning("Could not enrich zakup.sk.kz tender_id=%s via Chrome detail endpoints", tender_id)

        return {
            "request": {
                "url": self._search_url(),
                "params": self._request_params(0),
                "body": self._request_body(keyword),
                "page_limit": self.settings.zakup_sk_page_limit,
            },
            "used_chrome_fallback": True,
            "raw_items": raw_items,
            "raw_details": raw_details,
            "mapped_items": self._map_items(raw_items, raw_details, keyword),
        }

    def _get_chrome_session(self) -> "_ChromeCdpSession":
        if self._chrome_session is None:
            self._chrome_session = _ChromeCdpSession(self.settings.zakup_sk_chrome_binary)
            self._chrome_session.__enter__()
        return self._chrome_session

    def _search_url(self) -> str:
        return urljoin(
            self.settings.zakup_sk_base_url.rstrip("/") + "/",
            self.settings.zakup_sk_search_path.lstrip("/"),
        )

    def _detail_url(self, tender_id: Any) -> str:
        return f"{self.settings.zakup_sk_base_url.rstrip('/')}/eprocsearch/api/external/4dv3rts/{tender_id}"

    def _lots_url(self, tender_id: Any) -> str:
        return f"{self.settings.zakup_sk_base_url.rstrip('/')}/eprocsearch/api/external/4dv3rts/lots/{tender_id}"

    def _request_params(self, page: int) -> dict[str, str | int]:
        return {
            "size": self.settings.zakup_sk_page_size,
            "page": page,
            "sort": "lastModifiedDate,desc",
        }

    def _request_body(self, keyword: str) -> dict[str, Any]:
        return {
            "tenderSubjectTypes": [],
            "query": keyword,
            "advertStatus": "PUBLISHED",
            "lotStatus": "PUBLISHED",
        }

    def _map_items(
        self,
        items: list[dict[str, Any]],
        raw_details: dict[str, dict[str, Any]],
        keyword: str,
    ) -> list[Tender]:
        tenders: list[Tender] = []
        for item in items:
            tender_id = item.get("id")
            detail_payload = raw_details.get(str(tender_id), {})
            detail = detail_payload.get("detail") if isinstance(detail_payload.get("detail"), dict) else {}
            lots = detail_payload.get("lots") if isinstance(detail_payload.get("lots"), list) else []
            first_lot = next((lot for lot in lots if isinstance(lot, dict)), {})

            tender_title = str(_first_present(item, ["nameRu", "nameKk", "nameEn"]) or "")
            customer = _company_name(detail.get("customer")) or _company_name(first_lot.get("customer"))
            customer_bin = _company_bin(detail.get("customer")) or _company_bin(first_lot.get("customer"))
            description_text = " ".join(
                str(value or "")
                for value in [
                    _first_present(item, ["descriptionRu", "descriptionKk", "descriptionEn"]),
                    _first_present(detail, ["descriptionRu", "descriptionKk", "descriptionEn"]),
                    _first_present(first_lot, ["truHistoryRu", "nameRu", "descriptionRu"]),
                ]
            )
            customer_match = _first_monitored_customer_match(
                customer_name=customer,
                customer_bin=customer_bin,
                fallback_text=" ".join([tender_title, description_text]),
            )
            searchable_text = " ".join([tender_title, description_text])
            if keyword.casefold() not in searchable_text.casefold() and customer_match is None:
                continue
            tenders.append(
                Tender(
                    source=self.source_name,
                    tender_title=tender_title,
                    tender_url=_detail_page_url(self.settings.zakup_sk_base_url, tender_id),
                    purchase_number=str(_first_present(item, ["number", "id"]) or "") or None,
                    customer=customer,
                    customer_bin=customer_bin,
                    region=_region(detail, first_lot),
                    amount=_first_present(item, ["sumTruNoNds", "amount"]),
                    application_start_date=_first_present(item, ["acceptanceBeginDateTime"]),
                    application_deadline=_first_present(item, ["acceptanceEndDateTime"]),
                    matched_keyword=keyword,
                    matched_customer_keyword=customer_match.reason if customer_match else None,
                )
            )
        return tenders


class _ChromeCdpSession:
    def __init__(self, chrome_binary: str) -> None:
        self.chrome_binary = chrome_binary
        self.port = _free_port()
        self.profile_dir = Path(tempfile.mkdtemp(prefix="zakup-sk-chrome-"))
        self.process: subprocess.Popen[str] | None = None
        self.ws: _WebSocket | None = None
        self.next_id = 0
        self.pending_requests: dict[str, dict[str, Any]] = {}

    def __enter__(self) -> "_ChromeCdpSession":
        if not shutil.which(self.chrome_binary):
            raise RuntimeError(f"Chrome fallback binary not found: {self.chrome_binary}")

        self.process = subprocess.Popen(
            [
                self.chrome_binary,
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                f"--remote-debugging-port={self.port}",
                f"--user-data-dir={self.profile_dir}",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        ws_url = self._wait_for_page_ws_url()
        self.ws = _WebSocket.connect(ws_url)
        self.send("Network.enable")
        self.send("Network.setCacheDisabled", {"cacheDisabled": True})
        self.send("Runtime.enable")
        self.send("Page.enable")
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.ws:
            self.ws.close()
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        shutil.rmtree(self.profile_dir, ignore_errors=True)

    def search(self, settings: Settings, keyword: str) -> list[dict[str, Any]]:
        self.pending_requests.clear()
        self.send("Page.navigate", {"url": f"{settings.zakup_sk_base_url.rstrip('/')}/#/ext?x={int(time.time() * 1000)}"})
        self.wait_for_js(
            "!!document.querySelector('input[name=keywordName]') "
            "&& [...document.querySelectorAll('button')].some(b=>b.textContent.includes('Найти'))",
            timeout=60.0,
        )
        expression = (
            "(()=>{"
            "const input=document.querySelector('input[name=keywordName]');"
            "const btn=[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Найти'));"
            "if(!input || !btn) return false;"
            f"input.value={json.dumps(keyword, ensure_ascii=False)};"
            "input.dispatchEvent(new Event('input',{bubbles:true}));"
            "input.dispatchEvent(new Event('change',{bubbles:true}));"
            "btn.click();"
            "return true;"
            "})()"
        )
        self.send("Runtime.evaluate", {"expression": expression, "returnByValue": True})
        body = self.wait_for_response_body(
            lambda url, request: "/eprocsearch/api/external/4dv3rts/filter" in url
            and keyword in str(request.get("postData", "")),
            timeout=30.0,
        )
        data = _json_or_empty(body, [])
        if not isinstance(data, list):
            logger.warning("Unexpected zakup.sk.kz Chrome search response type: %s", type(data).__name__)
            return []
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    def detail(self, settings: Settings, tender_id: Any) -> dict[str, Any]:
        self.pending_requests.clear()
        url_id = quote(str(tender_id), safe="")
        self.send(
            "Page.navigate",
            {
                "url": (
                    f"{settings.zakup_sk_base_url.rstrip('/')}/#/ext(popup:item/{url_id}/advert)"
                    "?tabs=advert"
                )
            },
        )
        detail_body = self.wait_for_response_body(
            lambda url, _request: url.endswith(f"/eprocsearch/api/external/4dv3rts/{tender_id}"),
            timeout=30.0,
        )
        lots_body = self.wait_for_response_body(
            lambda url, _request: f"/eprocsearch/api/external/4dv3rts/lots/{tender_id}" in url,
            timeout=30.0,
        )
        return {
            "detail": _json_or_empty(detail_body, {}),
            "lots": _json_or_empty(lots_body, []),
        }

    def send(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.ws is None:
            raise RuntimeError("Chrome DevTools session is not open")
        self.next_id += 1
        message_id = self.next_id
        self.ws.send_json({"id": message_id, "method": method, "params": params or {}})
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            message = self.ws.recv_json(timeout=1.0)
            if message is None:
                continue
            self._handle_event(message)
            if message.get("id") == message_id:
                return message
        raise TimeoutError(f"Timed out waiting for CDP response: {method}")

    def wait(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            message = self.ws.recv_json(timeout=min(0.5, max(0.0, deadline - time.monotonic()))) if self.ws else None
            if message:
                self._handle_event(message)

    def wait_for_js(self, expression: str, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = self.send(
                "Runtime.evaluate",
                {"expression": expression, "returnByValue": True},
            )
            value = result.get("result", {}).get("result", {}).get("value")
            if value is True:
                return
            self.wait(0.5)
        raise TimeoutError(f"Timed out waiting for browser condition: {expression}")

    def wait_for_response_body(self, predicate, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            message = self.ws.recv_json(timeout=0.5) if self.ws else None
            if not message:
                continue
            self._handle_event(message)
            if message.get("method") != "Network.responseReceived":
                continue
            params = message.get("params", {})
            response = params.get("response", {})
            url = str(response.get("url") or "")
            request_id = str(params.get("requestId") or "")
            request = self.pending_requests.get(request_id, {})
            if predicate(url, request):
                body_response = self.send("Network.getResponseBody", {"requestId": request_id})
                result = body_response.get("result", {})
                return str(result.get("body") or "")
        raise TimeoutError("Timed out waiting for zakup.sk.kz Chrome response")

    def _handle_event(self, message: dict[str, Any]) -> None:
        if message.get("method") == "Network.requestWillBeSent":
            params = message.get("params", {})
            request_id = str(params.get("requestId") or "")
            request = params.get("request")
            if request_id and isinstance(request, dict):
                self.pending_requests[request_id] = request

    def _wait_for_page_ws_url(self) -> str:
        deadline = time.monotonic() + 15.0
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            try:
                with urlopen(f"http://127.0.0.1:{self.port}/json", timeout=1.0) as response:
                    tabs = json.loads(response.read().decode("utf-8"))
                page = next((tab for tab in tabs if tab.get("type") == "page"), None)
                if page and page.get("webSocketDebuggerUrl"):
                    return str(page["webSocketDebuggerUrl"])
            except Exception as exc:
                last_error = exc
                time.sleep(0.25)
        raise RuntimeError(f"Chrome DevTools did not start: {last_error}")


class _WebSocket:
    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock

    @classmethod
    def connect(cls, ws_url: str) -> "_WebSocket":
        parsed = urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        sock = socket.create_connection((host, port), timeout=5.0)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        sock.sendall(request.encode("ascii"))
        response = sock.recv(4096)
        if b" 101 " not in response.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"WebSocket handshake failed: {response[:200]!r}")
        return cls(sock)

    def send_json(self, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        header = bytearray([0x81])
        length = len(data)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        mask = os.urandom(4)
        header.extend(mask)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def recv_json(self, timeout: float) -> dict[str, Any] | None:
        self.sock.settimeout(timeout)
        try:
            data = self._recv_frame()
        except socket.timeout:
            return None
        if not data:
            return None
        return json.loads(data.decode("utf-8"))

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _recv_frame(self) -> bytes:
        first = self._recv_exact(2)
        opcode = first[0] & 0x0F
        length = first[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._recv_exact(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._recv_exact(8))[0]
        masked = bool(first[1] & 0x80)
        mask = self._recv_exact(4) if masked else b""
        payload = self._recv_exact(length)
        if masked:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        if opcode == 0x8:
            return b""
        return payload

    def _recv_exact(self, length: int) -> bytes:
        chunks = bytearray()
        while len(chunks) < length:
            chunk = self.sock.recv(length - len(chunks))
            if not chunk:
                raise RuntimeError("WebSocket connection closed")
            chunks.extend(chunk)
        return bytes(chunks)


def _browser_headers(base_url: str) -> dict[str, str]:
    return {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Content-Type": "application/json",
        "Origin": base_url.rstrip("/"),
        "Referer": f"{base_url.rstrip('/')}/",
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
        ),
        "sec-ch-ua": '"Google Chrome";v="137", "Chromium";v="137", "Not/A)Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Linux"',
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    }


def _json_or_empty(value: str, fallback: Any) -> Any:
    if not value.strip():
        return fallback
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return fallback


def _first_present(item: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return None


def _company_name(company: Any) -> str | None:
    if not isinstance(company, dict):
        return None
    value = _first_present(company, ["nameRu", "nameKk", "nameEn"])
    return str(value) if value not in (None, "") else None


def _company_bin(company: Any) -> str | None:
    if not isinstance(company, dict):
        return None
    value = _first_present(company, ["bin", "iin", "identifier", "code"])
    return str(value) if value not in (None, "") else None


def _first_monitored_customer_match(
    *,
    customer_name: str | None = None,
    customer_bin: str | None = None,
    fallback_text: str | None = None,
):
    for customer in MONITORED_CUSTOMERS:
        match = match_monitored_customer(
            customer,
            customer_name=customer_name,
            customer_bin=customer_bin,
            fallback_text=fallback_text,
        )
        if match:
            return match
    return None


def _region(detail: dict[str, Any], first_lot: dict[str, Any]) -> str | None:
    for source in [
        _nested(detail, ["customer", "legalAddress"]),
        first_lot.get("deliveryKato"),
        first_lot.get("kato"),
        _nested(first_lot, ["customer", "legalAddress"]),
    ]:
        if isinstance(source, dict):
            value = _first_present(source, ["fullRu", "katoFullNameRu", "ru", "katoNameRu"])
            if value not in (None, ""):
                return str(value)
    return None


def _nested(item: dict[str, Any], keys: list[str]) -> Any:
    value: Any = item
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _detail_page_url(base_url: str, tender_id: Any) -> str:
    if tender_id in (None, ""):
        return f"{base_url.rstrip('/')}/#/ext"
    return f"{base_url.rstrip('/')}/#/ext(popup:item/{tender_id}/advert)?tabs=advert"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
