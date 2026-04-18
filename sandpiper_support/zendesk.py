from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


class ZendeskError(RuntimeError):
    pass


@dataclass(frozen=True)
class ZendeskConfig:
    subdomain: str
    email: str
    api_token: str

    @staticmethod
    def from_env() -> "ZendeskConfig | None":
        subdomain = (os.environ.get("ZENDESK_SUBDOMAIN") or "").strip()
        email = (os.environ.get("ZENDESK_EMAIL") or "").strip()
        api_token = (os.environ.get("ZENDESK_API_TOKEN") or "").strip()
        if not (subdomain and email and api_token):
            return None
        return ZendeskConfig(subdomain=subdomain, email=email, api_token=api_token)


def _request(
    config: ZendeskConfig,
    *,
    method: str,
    path: str,
    query: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
) -> Any:
    base = f"https://{config.subdomain}.zendesk.com"
    url = urllib.parse.urljoin(base, path)
    if query:
        url = f"{url}?{urllib.parse.urlencode(query)}"

    token = base64.b64encode(f"{config.email}/token:{config.api_token}".encode("utf-8")).decode("ascii")
    headers = {
        "Authorization": f"Basic {token}",
        "Accept": "application/json",
    }

    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, method=method, headers=headers, data=data)

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8") if hasattr(e, "read") else ""
        raise ZendeskError(f"Zendesk HTTP {e.code}: {raw or e.reason}")
    except urllib.error.URLError as e:
        raise ZendeskError(f"Zendesk connection error: {e.reason}") from e


def search_open_tickets_by_email(config: ZendeskConfig, email: str) -> list[dict[str, Any]]:
    query = f'type:ticket status<solved requester:"{email}"'
    data = _request(config, method="GET", path="/api/v2/search.json", query={"query": query})
    results = data.get("results") or []
    tickets: list[dict[str, Any]] = []
    for r in results:
        if r.get("result_type") != "ticket":
            continue
        tickets.append(
            {
                "id": r.get("id"),
                "subject": r.get("subject") or "",
                "description": r.get("description") or "",
                "status": r.get("status") or "",
                "created_at": r.get("created_at") or "",
                "url": r.get("url") or "",
            }
        )
    return tickets


def close_ticket(config: ZendeskConfig, ticket_id: int) -> dict[str, Any]:
    payload = {"ticket": {"status": "solved"}}
    data = _request(config, method="PUT", path=f"/api/v2/tickets/{ticket_id}.json", body=payload)
    ticket = (data or {}).get("ticket") or {}
    return {
        "id": ticket.get("id", ticket_id),
        "subject": ticket.get("subject") or "",
        "description": ticket.get("description") or "",
        "status": ticket.get("status") or "solved",
        "updated_at": ticket.get("updated_at") or "",
        "url": ticket.get("url") or "",
    }
