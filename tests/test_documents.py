import json

import pytest


def test_same_team_only(client):
    with client("docs") as rpc:
        assert json.loads(rpc.call("search")) == ["ui", "menu", "fx"]
        assert rpc.call("read", doc_id="menu") == "Menu layout"
        assert rpc.call("read", doc_id="ui") == "UI palette"
        for doc_id in ("cross", "untagged", "unknown"):
            assert rpc.call("read", error=True, doc_id=doc_id).endswith("Read denied")


def test_revoked_next_call(client):
    with client("docs") as rpc:
        assert json.loads(rpc.call("search", query="palette")) == ["ui"]
        rpc.claims.update(tags=[], write_tags=[], permissions=[], grants=[])
        assert json.loads(rpc.call("search")) == []


@pytest.mark.parametrize("doc_id", ["cross", "untagged", "fx", "unknown"])
def test_denied_write(client, doc_id):
    with client("writer") as rpc:
        assert rpc.call("write", error=True, doc_id=doc_id, text="changed").endswith("Write denied")


def test_grant_must_itself_allow_write(client):
    with client("writer") as rpc:
        rpc.claims.update(grants=[{"tags": ["ui", "layout"], "write": False},
                                 {"tags": ["ui"], "write": True},
                                 {"tags": ["layout"], "write": True}],
                          tags=["layout", "ui"], write_tags=["layout", "ui"])
        assert rpc.call("write", error=True, doc_id="menu", text="changed").endswith("Write denied")
        assert rpc.call("read", doc_id="menu") == "Menu layout"


def test_write_then_read(client):
    with client("writer") as rpc:
        assert rpc.call("write", doc_id="menu", text="changed") == "Saved"
        assert rpc.call("read", doc_id="menu") == "changed"
