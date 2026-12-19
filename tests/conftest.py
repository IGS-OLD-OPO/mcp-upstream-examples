import time
from contextlib import contextmanager
from uuid import uuid4

import httpx2 as httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.testclient import TestClient

from server import build_app


class Gateway:
    def __init__(self, case):
        self.key = Ed25519PrivateKey.generate()
        self.kid = "key1"
        self.claims = dict(iss="llmwiki-gateway", aud="art-" + case, unit="art",
                           sub="alice@example.org", permissions=["read", "write"],
                           tags=["fx", "layout", "ui"], write_tags=["layout", "ui"],
                           grants=[{"tags": ["fx"], "write": False},
                                   {"tags": ["layout", "ui"], "write": True}])
        self.fetches = 0

    def jwks(self, request):
        assert str(request.url) == "https://wiki.example.org/llmwiki/gw/.well-known/jwks.json"
        self.fetches += 1
        key = jwt.algorithms.OKPAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        return httpx.Response(200, json={"keys": [dict(key, kid=self.kid, alg="EdDSA", use="sig")]})

    def sign(self, *, kid=None, typ="llmwiki-gateway+jwt", key=None, alg="EdDSA", omit=None, **changes):
        now = int(time.time())
        claims = dict(self.claims, iat=now, exp=now + 60, jti=uuid4().hex)
        claims.update(changes)
        if omit:
            claims.pop(omit)
        return jwt.encode(claims, key or self.key, algorithm=alg,
                          headers={"kid": kid or self.kid, "typ": typ})

    def post(self, method="tools/list", params=None, *, token=None, auth=None):
        headers = {"accept": "application/json, text/event-stream",
                   "x-llmwiki-identity": self.sign() if token is None else token}
        if auth is not None:
            headers["authorization"] = auth
        return self.http.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})

    def call(self, name, *, error=False, **arguments):
        response = self.post("tools/call", {"name": name, "arguments": arguments})
        assert response.status_code == 200, response.text
        result = response.json()["result"]
        assert result.get("isError", False) is error, result
        return result["content"][0]["text"]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GATEWAY_ORIGIN", "https://wiki.example.org")
    monkeypatch.setenv("WIKI_UNIT", "art")
    monkeypatch.setenv("UPSTREAM_HOST", "up.example.org")
    monkeypatch.setenv("LLMWIKI_UPSTREAM_ART_SECURE_TOKEN", "example-token")

    @contextmanager
    def open_client(case):
        gateway = Gateway(case)
        app = build_app(case, transport=httpx.MockTransport(gateway.jwks))
        with TestClient(app, base_url="https://up.example.org") as gateway.http:
            yield gateway

    return open_client
