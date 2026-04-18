from __future__ import annotations

import json
import os
import pathlib
from decimal import Decimal, InvalidOperation
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .db import (
    DbError,
    db_diagnostics,
    get_customer,
    list_customers,
    mark_customer_reimbursed,
    set_customer_reimbursed,
    update_customer_amount_owed,
)
from .zendesk import ZendeskError, ZendeskConfig, close_ticket, search_open_tickets_by_email


PUBLIC_DIR = pathlib.Path(__file__).resolve().parent.parent / "public"


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length") or "0")
    if length <= 0:
        return {}
    raw = handler.rfile.read(length).decode("utf-8")
    if not raw.strip():
        return {}
    return json.loads(raw)


def _json(handler: BaseHTTPRequestHandler, status: int, payload: object) -> None:
    data = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _error(handler: BaseHTTPRequestHandler, status: int, message: str) -> None:
    _json(handler, status, {"error": message})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:  # noqa: N802
        if os.environ.get("QUIET_LOGS") == "1":
            return
        super().log_message(fmt, *args)

    def do_GET(self) -> None:  # noqa: N802
        try:
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/"):
                self._handle_api_get(parsed)
                return
            self._handle_static(parsed.path)
        except Exception as e:  # keep UI responsive for ops users
            _error(self, HTTPStatus.INTERNAL_SERVER_ERROR, str(e))

    def do_POST(self) -> None:  # noqa: N802
        try:
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/api/"):
                _error(self, HTTPStatus.NOT_FOUND, "not found")
                return
            self._handle_api_post(parsed)
        except Exception as e:
            _error(self, HTTPStatus.INTERNAL_SERVER_ERROR, str(e))

    def _handle_static(self, path: str) -> None:
        if path in ("", "/"):
            path = "/index.html"
        if ".." in path or path.startswith("/."):
            self.send_response(HTTPStatus.NOT_FOUND)
            self.end_headers()
            return

        target = (PUBLIC_DIR / path.lstrip("/")).resolve()
        if not str(target).startswith(str(PUBLIC_DIR.resolve())):
            self.send_response(HTTPStatus.NOT_FOUND)
            self.end_headers()
            return
        if not target.exists() or not target.is_file():
            self.send_response(HTTPStatus.NOT_FOUND)
            self.end_headers()
            return

        content = target.read_bytes()
        content_type = "text/plain; charset=utf-8"
        if target.suffix == ".html":
            content_type = "text/html; charset=utf-8"
        elif target.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif target.suffix == ".js":
            content_type = "application/javascript; charset=utf-8"

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _handle_api_get(self, parsed) -> None:
        qs = parse_qs(parsed.query)

        if parsed.path == "/api/health":
            zendesk_configured = bool(ZendeskConfig.from_env())
            db = None
            db_error = None
            try:
                db = db_diagnostics()
            except DbError as e:
                db_error = str(e)
            _json(
                self,
                HTTPStatus.OK,
                {
                    "ok": db_error is None,
                    "db": db,
                    "db_error": db_error,
                    "zendesk_configured": zendesk_configured,
                },
            )
            return

        if parsed.path == "/api/customers":
            search = (qs.get("search", [""])[0] or "").strip()
            try:
                customers = list_customers(search, limit=200)
            except DbError as e:
                _error(self, HTTPStatus.BAD_REQUEST, str(e))
                return
            _json(self, HTTPStatus.OK, {"customers": customers})
            return

        if parsed.path.startswith("/api/customers/"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "customers":
                try:
                    customer_id = int(parts[2])
                except ValueError:
                    _error(self, HTTPStatus.BAD_REQUEST, "invalid customer id")
                    return
                try:
                    customer = get_customer(customer_id)
                except DbError as e:
                    _error(self, HTTPStatus.BAD_REQUEST, str(e))
                    return
                if not customer:
                    _error(self, HTTPStatus.NOT_FOUND, "customer not found")
                    return
                _json(self, HTTPStatus.OK, {"customer": customer})
                return

        if parsed.path == "/api/tickets":
            email = (qs.get("email", [""])[0] or "").strip()
            if not email:
                _error(self, HTTPStatus.BAD_REQUEST, "email is required")
                return
            config = ZendeskConfig.from_env()
            if not config:
                _error(self, HTTPStatus.BAD_REQUEST, "Zendesk is not configured")
                return
            try:
                tickets = search_open_tickets_by_email(config, email)
            except ZendeskError as e:
                _error(self, HTTPStatus.BAD_REQUEST, str(e))
                return
            _json(self, HTTPStatus.OK, {"tickets": tickets})
            return

        _error(self, HTTPStatus.NOT_FOUND, "not found")

    def _handle_api_post(self, parsed) -> None:
        if parsed.path.startswith("/api/customers/") and parsed.path.endswith("/reimbursed"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) != 4:
                _error(self, HTTPStatus.NOT_FOUND, "not found")
                return
            try:
                customer_id = int(parts[2])
            except ValueError:
                _error(self, HTTPStatus.BAD_REQUEST, "invalid customer id")
                return

            try:
                customer = mark_customer_reimbursed(customer_id)
            except DbError as e:
                _error(self, HTTPStatus.BAD_REQUEST, str(e))
                return
            if not customer:
                _error(self, HTTPStatus.NOT_FOUND, "customer not found")
                return
            _json(self, HTTPStatus.OK, {"customer": customer})
            return

        if parsed.path.startswith("/api/customers/") and parsed.path.endswith("/reimbursed/set"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) != 5:
                _error(self, HTTPStatus.NOT_FOUND, "not found")
                return
            try:
                customer_id = int(parts[2])
            except ValueError:
                _error(self, HTTPStatus.BAD_REQUEST, "invalid customer id")
                return

            try:
                body = _read_json_body(self)
            except json.JSONDecodeError:
                _error(self, HTTPStatus.BAD_REQUEST, "invalid JSON body")
                return

            reimbursed = body.get("reimbursed")
            if not isinstance(reimbursed, bool):
                _error(self, HTTPStatus.BAD_REQUEST, "reimbursed must be boolean")
                return

            try:
                customer = set_customer_reimbursed(customer_id, reimbursed)
            except DbError as e:
                _error(self, HTTPStatus.BAD_REQUEST, str(e))
                return
            if not customer:
                _error(self, HTTPStatus.NOT_FOUND, "customer not found")
                return
            _json(self, HTTPStatus.OK, {"customer": customer})
            return

        if parsed.path.startswith("/api/customers/") and parsed.path.endswith("/amount_owed"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) != 4:
                _error(self, HTTPStatus.NOT_FOUND, "not found")
                return
            try:
                customer_id = int(parts[2])
            except ValueError:
                _error(self, HTTPStatus.BAD_REQUEST, "invalid customer id")
                return

            try:
                body = _read_json_body(self)
            except json.JSONDecodeError:
                _error(self, HTTPStatus.BAD_REQUEST, "invalid JSON body")
                return
            amount = body.get("amount_owed")
            if amount is None:
                _error(self, HTTPStatus.BAD_REQUEST, "amount_owed is required")
                return
            try:
                amount_str = str(amount).strip()
                cleaned = amount_str.replace("$", "").replace(",", "").strip()
                dec = Decimal(cleaned)
                if not dec.is_finite():
                    raise InvalidOperation("not finite")
                amount_str = format(dec, "f")
            except (InvalidOperation, ValueError):
                _error(self, HTTPStatus.BAD_REQUEST, "amount_owed must be numeric")
                return

            try:
                customer = update_customer_amount_owed(customer_id, amount_str)
            except DbError as e:
                _error(self, HTTPStatus.BAD_REQUEST, str(e))
                return
            if not customer:
                _error(self, HTTPStatus.NOT_FOUND, "customer not found")
                return
            _json(self, HTTPStatus.OK, {"customer": customer})
            return

        if parsed.path.startswith("/api/tickets/") and parsed.path.endswith("/close"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) != 4:
                _error(self, HTTPStatus.NOT_FOUND, "not found")
                return
            try:
                ticket_id = int(parts[2])
            except ValueError:
                _error(self, HTTPStatus.BAD_REQUEST, "invalid ticket id")
                return

            config = ZendeskConfig.from_env()
            if not config:
                _error(self, HTTPStatus.BAD_REQUEST, "Zendesk is not configured")
                return
            try:
                ticket = close_ticket(config, ticket_id)
            except ZendeskError as e:
                _error(self, HTTPStatus.BAD_REQUEST, str(e))
                return
            _json(self, HTTPStatus.OK, {"ticket": ticket})
            return

        _error(self, HTTPStatus.NOT_FOUND, "not found")


def run() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    zd = ZendeskConfig.from_env()
    friendly_host = "127.0.0.1" if host == "0.0.0.0" else host
    print(f"Sandpiper Support Ops Tool running on http://{friendly_host}:{port}")
    print(f"- DATABASE_URL set: {'yes' if os.environ.get('DATABASE_URL') else 'no'}")
    print(f"- Zendesk configured: {'yes' if zd else 'no'}")
    server.serve_forever()
