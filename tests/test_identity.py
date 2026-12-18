import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from server import build_app


def test_hello(client):
    with client("hello") as rpc:
        result = json.loads(rpc.call("hello"))
        assert result["sub"] == "alice@example.org"
        assert result["unit"] == "art"
        assert result["permissions"] == ["read", "write"]
        assert result["grants"] == rpc.claims["grants"]


@pytest.mark.parametrize("change", [
    {"omit": "exp"}, {"omit": "iat"}, {"omit": "iss"}, {"omit": "aud"}, {"omit": "jti"},
    {"typ": "JWT"}, {"iss": "other"}, {"aud": "art-docs"}, {"aud": ["art-hello"]},
    {"unit": "elsewhere"}, {"jti": ""}, {"iat": None}, {"exp": None},
    {"alg": "HS256", "key": b"x" * 64}, {"kid": "unknown"},
    {"grants": [{"tags": ["ui"], "write": "false"}]},
])
def test_invalid_identity(client, change):
    with client("hello") as rpc:
        assert rpc.post(token=rpc.sign(**change)).status_code == 401


def test_bad_signature_and_missing_identity(client):
    with client("hello") as rpc:
        token = rpc.sign(key=Ed25519PrivateKey.generate())
        assert rpc.post(token=token).status_code == 401
        assert rpc.http.post("/mcp", json={}).status_code == 401


def test_lifetime(client):
    now = int(time.time())
    with client("hello") as rpc:
        assert rpc.post(token=rpc.sign(iat=now - 30, exp=now - 1)).status_code == 401
        assert rpc.post(token=rpc.sign(iat=now, exp=now + 61)).status_code == 401
        assert rpc.post(token=rpc.sign(iat=now, exp=now + 60)).status_code == 200


def test_rotation(client):
    with client("hello") as rpc:
        assert rpc.post().status_code == 200
        assert rpc.post().status_code == 200
        assert rpc.fetches == 1
        rpc.key = Ed25519PrivateKey.generate()
        rpc.kid = "key2"
        assert rpc.post().status_code == 200
        assert rpc.fetches == 2


def test_replay(client):
    with client("replay") as rpc:
        token = rpc.sign()
        assert rpc.post(token=token).status_code == 200
        assert rpc.post(token=token).status_code == 401
        assert rpc.post().status_code == 200


def test_credential(client):
    with client("secure") as rpc:
        for auth in (None, "Bearer wrong", "Basic example-token"):
            assert rpc.post(auth=auth).status_code == 401
        assert rpc.post(auth="Bearer example-token").status_code == 200


def test_missing_configuration(monkeypatch):
    monkeypatch.delenv("LLMWIKI_UPSTREAM_ART_SECURE_TOKEN", raising=False)
    with pytest.raises(KeyError, match="LLMWIKI_UPSTREAM_ART_SECURE_TOKEN"):
        build_app("secure")


@pytest.mark.parametrize("case", ["probe", "docs", "writer"])
def test_probe_and_stable_catalog(client, case):
    with client(case) as rpc:
        tools = rpc.post().json()["result"]["tools"]
        rpc.claims.update(sub="admin@example.org", permissions=["gateway:probe"],
                          tags=[], write_tags=[], grants=[])
        response = rpc.post("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                           "clientInfo": {"name": "test", "version": "1"}})
        assert "serverInfo" in response.json()["result"]
        assert rpc.post().json()["result"]["tools"] == tools
        arguments = {"hello": {}, "search": {}, "read": {"doc_id": "ui"},
                     "write": {"doc_id": "ui", "text": "changed"}}
        assert tools
        for tool in tools:
            name = tool["name"]
            message = rpc.call(name, error=True, **arguments[name])
            assert message == f"Error executing tool {name}: Probe cannot call tools"
