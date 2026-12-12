import json

import httpx
import pytest

from app.odoo_client import READ_METHODS, OdooReadOnlyClient, WriteBlockedError


def make_client(calls):
    def handler(request: httpx.Request):
        body = json.loads(request.content)
        args = body["params"]["args"]
        calls.append(body["params"])
        if body["params"]["method"] == "authenticate":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": 7})
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": []})
    return OdooReadOnlyClient("https://example.odoo.com", "db", "api@thf", "key",
                              transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("method", ["create", "write", "unlink", "action_post", "button_confirm",
                                    "copy", "message_post", "toggle_active"])
def test_write_methods_are_blocked_before_any_network_call(method):
    calls = []
    client = make_client(calls)
    with pytest.raises(WriteBlockedError):
        client.execute("res.partner", method, [1], {"name": "x"})
    assert calls == []  # nothing was sent, not even authentication


def test_only_read_methods_are_allowed():
    assert READ_METHODS == {"search_read", "read_group", "read", "search", "search_count",
                            "fields_get", "name_search"}


def test_read_call_goes_through_execute_kw():
    calls = []
    client = make_client(calls)
    client.search_read("res.company", [], ["name"])
    assert calls[0]["method"] == "authenticate"
    assert calls[1]["method"] == "execute_kw"
    assert calls[1]["args"][3:5] == ["res.company", "search_read"]
