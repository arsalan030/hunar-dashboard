"""Read-only Odoo JSON-RPC client.

The dashboard must never change anything in production. This client enforces
that in code: only the methods in READ_METHODS can be sent to Odoo, and every
other call raises before any network traffic happens.
"""
from __future__ import annotations

import itertools
from typing import Any

import httpx

READ_METHODS = frozenset({
    "search_read",
    "read_group",
    "read",
    "search",
    "search_count",
    "fields_get",
    "name_search",
})


class WriteBlockedError(PermissionError):
    """Raised when code tries to call a non-read method on Odoo."""


class OdooError(RuntimeError):
    pass


class OdooReadOnlyClient:
    def __init__(self, url: str, db: str, login: str, api_key: str,
                 timeout: float = 60.0, transport: httpx.BaseTransport | None = None):
        if not (url and db and login and api_key):
            raise ValueError("ODOO_URL, ODOO_DB, ODOO_LOGIN and ODOO_API_KEY are required in live mode")
        self.url = url.rstrip("/")
        self.db = db
        self.login = login
        self._api_key = api_key
        self._http = httpx.Client(timeout=timeout, transport=transport)
        self._ids = itertools.count(1)
        self._uid: int | None = None
        self._company_ids: list[int] | None = None

    # -- transport -----------------------------------------------------------------
    def _rpc(self, service: str, method: str, args: list) -> Any:
        payload = {
            "jsonrpc": "2.0",
            "method": "call",
            "params": {"service": service, "method": method, "args": args},
            "id": next(self._ids),
        }
        resp = self._http.post(f"{self.url}/jsonrpc", json=payload)
        resp.raise_for_status()
        body = resp.json()
        if body.get("error"):
            err = body["error"]
            msg = (err.get("data") or {}).get("message") or err.get("message")
            raise OdooError(msg)
        return body.get("result")

    @property
    def uid(self) -> int:
        if self._uid is None:
            uid = self._rpc("common", "authenticate", [self.db, self.login, self._api_key, {}])
            if not uid:
                raise OdooError("Odoo authentication failed: check ODOO_DB, ODOO_LOGIN and ODOO_API_KEY")
            self._uid = uid
        return self._uid

    def _call(self, model: str, method: str, args: list, kwargs: dict | None = None) -> Any:
        if method not in READ_METHODS:
            raise WriteBlockedError(f"Blocked: '{method}' is not a read-only method")
        kwargs = dict(kwargs or {})
        ctx = dict(kwargs.pop("context", {}) or {})
        if self._company_ids is not None:
            ctx.setdefault("allowed_company_ids", self._company_ids)
        kwargs["context"] = ctx
        return self._rpc("object", "execute_kw",
                         [self.db, self.uid, self._api_key, model, method, args, kwargs])

    # -- public read helpers ---------------------------------------------------------
    def execute(self, model: str, method: str, *args, **kwargs) -> Any:
        """Generic entry point. Still read-only: non-read methods are rejected."""
        return self._call(model, method, list(args), kwargs)

    def enable_all_companies(self) -> list[int]:
        """Read the API user's allowed companies so multi-company rules include all institutes."""
        if self._company_ids is None:
            users = self._call("res.users", "read", [[self.uid]], {"fields": ["company_ids"]})
            self._company_ids = users[0]["company_ids"] if users else []
        return self._company_ids

    def search_read(self, model: str, domain: list, fields: list[str], **kw) -> list[dict]:
        return self._call(model, "search_read", [domain], {"fields": fields, **kw})

    def read_group(self, model: str, domain: list, fields: list[str], groupby: list[str],
                   lazy: bool = False, **kw) -> list[dict]:
        return self._call(model, "read_group", [domain, fields, groupby], {"lazy": lazy, **kw})

    def search_count(self, model: str, domain: list, **kw) -> int:
        return self._call(model, "search_count", [domain], kw)

    def fields_get(self, model: str, attributes: list[str] | None = None) -> dict:
        return self._call(model, "fields_get", [], {"attributes": attributes or ["type", "string"]})
